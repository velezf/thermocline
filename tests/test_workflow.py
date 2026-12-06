"""The CI workflow's gates around a deploy (ADR 0054), read from .github/workflows/ci.yml.

A deploy runs only for a push to main, only after every check passed, only in the protected
``production`` environment (Frank approves it in GitHub), and deploys the very image the checks
built and smoke-tested, by digest. Tokens get the least each job needs.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github/workflows/ci.yml"
UPTIME = ROOT / ".github/workflows/uptime.yml"
DEPENDABOT = ROOT / ".github/dependabot.yml"
DOMAIN = "thermocline.blue"  # infra/thermocline_infra/names.py DOMAIN (checked below)
ON_MAIN_PUSH = "github.event_name == 'push' && github.ref == 'refs/heads/main'"


@pytest.fixture(scope="module")
def ci() -> dict:
    return yaml.safe_load(CI.read_text())


def steps_text(job: dict) -> str:
    return "\n".join(yaml.safe_dump(step) for step in job["steps"])


def test_the_workflow_token_is_read_only_by_default(ci):
    assert ci["permissions"] == {"contents": "read"}


def test_runs_on_main_are_never_cancelled_by_a_newer_push(ci):
    """Cancelling on main could stop a deploy half way."""
    assert ci["concurrency"]["cancel-in-progress"] == "${{ github.ref != 'refs/heads/main' }}"


def test_a_run_on_main_never_waits_behind_another(ci):
    """Each run on main is its own concurrency group. With one group for the whole branch, a
    run whose deploy was waiting for approval held back the checks of the next push
    (2026-12-05). Other branches keep one group each: a newer push replaces the older run."""
    group = ci["concurrency"]["group"]
    assert group == "ci-${{ github.ref == 'refs/heads/main' && github.run_id || github.ref }}"


def test_the_image_job_pushes_only_on_main_and_only_after_the_smoke_test(ci):
    job = ci["jobs"]["image"]
    assert job["permissions"] == {"contents": "read", "packages": "write"}
    names = [step.get("name", step.get("run", step.get("uses"))) for step in job["steps"]]
    push = next(s for s in job["steps"] if s.get("id") == "push")
    assert push["if"] == ON_MAIN_PUSH
    smoke = next(i for i, s in enumerate(job["steps"]) if "smoke-image.sh" in s.get("run", ""))
    assert smoke < names.index(push["name"]), "push the image the smoke test passed"
    assert "docker push ghcr.io/velezf/thermocline:" in push["run"]
    assert job["outputs"]["digest"] == "${{ steps.push.outputs.digest }}"


def test_the_cdk_app_s_tests_run_in_ci(ci):
    job = ci["jobs"]["infra"]
    assert job["defaults"]["run"]["working-directory"] == "infra"
    runs = [step.get("run", "") for step in job["steps"]]
    assert "uv sync --locked" in runs
    assert "uv run pytest" in runs


def test_deploy_waits_for_every_check_and_frank_s_approval(ci):
    job = ci["jobs"]["deploy"]
    assert set(job["needs"]) == {"python", "js", "infra", "image"}
    assert job["if"] == ON_MAIN_PUSH
    # The environment's required reviewer is the approval (docs/aws-setup.md).
    assert job["environment"]["name"] == "production"
    assert job["environment"]["url"] == "https://thermocline.blue"
    assert job["concurrency"] == {"group": "deploy-production", "cancel-in-progress": False}


def test_only_the_deploy_job_may_ask_github_for_an_aws_token(ci):
    for name, job in ci["jobs"].items():
        perms = job.get("permissions", {})
        if name == "deploy":
            assert perms == {"contents": "read", "id-token": "write"}
        else:
            assert "id-token" not in perms, name


def test_deploy_sends_the_pushed_digest_through_the_deploy_role(ci):
    job = ci["jobs"]["deploy"]
    creds = next(s for s in job["steps"] if "configure-aws-credentials" in s.get("uses", ""))
    # The role's ARN holds the account number, so it lives in the environment's secrets.
    assert creds["with"]["role-to-assume"] == "${{ secrets.AWS_DEPLOY_ROLE_ARN }}"
    assert creds["with"]["aws-region"] == "us-east-1"
    run = next(s for s in job["steps"] if "scripts/deploy.sh" in s.get("run", ""))
    # Passed through the environment, never pasted into the script by the expression engine.
    assert run["env"]["DIGEST"] == "${{ needs.image.outputs.digest }}"
    assert run["run"].strip() == 'scripts/deploy.sh "$DIGEST"'
    assert "https://thermocline.blue/healthz" in steps_text(job)


def test_every_action_is_pinned_to_a_full_commit(ci):
    for name, job in ci["jobs"].items():
        for step in job["steps"]:
            if "uses" in step:
                assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", step["uses"]), (
                    name,
                    step["uses"],
                )


def test_the_aws_sign_in_masks_the_account_number(ci):
    """The repo and its logs are public. A re-run with debug logging printed the account
    number (2026-12-05): the sign-in step sets it as an output, which debug logging shows
    unless the action registers it as a secret."""
    job = ci["jobs"]["deploy"]
    creds = next(s for s in job["steps"] if "configure-aws-credentials" in s.get("uses", ""))
    assert creds["with"]["mask-aws-account-id"] is True


# --- The uptime check ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def uptime() -> dict:
    return yaml.safe_load(UPTIME.read_text())


def triggers(workflow: dict) -> dict:
    """YAML reads the key ``on`` as the boolean true."""
    return workflow.get("on") or workflow[True]


def test_the_domain_here_is_the_one_the_stacks_serve():
    names = (ROOT / "infra/thermocline_infra/names.py").read_text()
    assert f'DOMAIN = "{DOMAIN}"' in names


def test_the_site_is_checked_on_a_schedule_and_on_demand(uptime):
    """A failed scheduled run is what tells Frank the site is down: GitHub mails him."""
    on = triggers(uptime)
    (schedule,) = on["schedule"]
    _minute, hour, *rest = schedule["cron"].split()
    assert hour == "*" and rest == ["*", "*", "*"], "at least once an hour, every day"
    assert "workflow_dispatch" in on


def test_the_uptime_check_gets_no_token_permissions_and_runs_no_actions(uptime):
    assert uptime["permissions"] == {}
    (job,) = uptime["jobs"].values()
    assert "environment" not in job and "permissions" not in job
    assert all("uses" not in step for step in job["steps"]), "nothing to pin, nothing to trust"
    assert job["timeout-minutes"] <= 10


def test_the_uptime_check_asks_healthz_and_looks_at_the_certificate(uptime):
    (job,) = uptime["jobs"].values()
    text = steps_text(job)
    assert f"https://{DOMAIN}/healthz" in text
    assert "curl -fsS" in text, "a 5xx or a bad certificate fails the check"
    # Caddy renews with a month to go; two weeks left means renewals are failing.
    assert "-checkend 1209600" in text


# --- Dependabot ----------------------------------------------------------------------------


def test_dependabot_watches_the_actions_the_images_and_both_python_projects():
    config = yaml.safe_load(DEPENDABOT.read_text())
    assert config["version"] == 2
    watched = {(u["package-ecosystem"], u["directory"]) for u in config["updates"]}
    assert watched == {("github-actions", "/"), ("docker", "/"), ("uv", "/"), ("uv", "/infra")}
    for update in config["updates"]:
        assert update["schedule"]["interval"] in ("weekly", "monthly"), update
