"""The recorded policy-simulator run still describes these policies and these stacks (ADR 0054).

``iam/simulation.json`` is what AWS's policy simulator answered the last time
``python -m thermocline_infra.iam_simulation run`` ran (it needs AWS credentials, so it does not
run here). These tests fail when a policy file, the stacks or the cases have changed since,
which means: run it again, and paste any changed policy into IAM.
"""

from __future__ import annotations

import fnmatch
import json

import pytest

from thermocline_infra import iam_simulation as sim

KINDS_OF_REASON = ("unused: ", "on-change: ", "by-design: ", "unverified: ")


@pytest.fixture(scope="module")
def recorded() -> dict:
    assert sim.RESULTS_FILE.is_file(), (
        "no recorded run: python -m thermocline_infra.iam_simulation run"
    )
    return json.loads(sim.RESULTS_FILE.read_text())


@pytest.fixture(scope="module")
def cases(synthesized) -> list[sim.Case]:
    return sim.cases()


def test_the_simulator_gave_the_expected_answer_to_every_check(recorded):
    wrong = [f"{row['case']}: {row['action']} is {row['aws']}" for row in recorded["wrong"]]
    assert wrong == []
    assert recorded["summary"]["wrong"] == 0
    assert recorded["summary"]["allowed_as_expected"] > 300
    assert recorded["summary"]["denied_as_expected"] > 30


def test_the_recorded_run_is_of_the_policies_as_they_are_now(recorded):
    """An edit to infra/iam/*.json is not checked until the simulation runs again."""
    assert recorded["policies"] == sim.policy_digests()


def test_the_recorded_run_asked_what_the_stacks_need_now(recorded, cases):
    """A new resource, property or case changes the questions: run the simulation again."""
    assert recorded["cases_digest"] == sim.digest(cases)


def test_every_action_a_handler_lists_is_simulated_or_explained(cases):
    handlers = json.loads(sim.HANDLERS_FILE.read_text())["types"]
    simulated: dict[str, set[str]] = {}
    for case in cases:
        if case.policies == ("cfn-exec.json",) and case.expect == "allowed":
            kind = "AWS::" + case.name.split("(")[1].split(")")[0]
            simulated.setdefault(kind, set()).update(case.actions)
    templates = sim.synthesize()
    kinds = {
        res["Type"] for template in templates.values() for res in template["Resources"].values()
    }
    assert kinds <= set(handlers), (
        f"record again: no handler list for {sorted(kinds - set(handlers))}"
    )
    for kind in sorted(kinds):
        for handler in sim.SIMULATED_HANDLERS:
            for action in handlers[kind].get(handler, []):
                assert action in simulated.get(kind, set()) or sim.not_used(kind, action), (
                    f"{kind} {handler}: {action} is neither simulated nor explained"
                )


def test_every_explanation_names_an_action_a_handler_lists_and_says_why():
    handlers = json.loads(sim.HANDLERS_FILE.read_text())["types"]
    for kind, patterns in sim.NOT_USED.items():
        listed = {a for actions in handlers[kind].values() for a in actions}
        for pattern, reason in patterns.items():
            assert fnmatch.filter(listed, pattern), f"{kind}: nothing matches {pattern}"
            assert reason.startswith(KINDS_OF_REASON), f"{kind} {pattern}: {reason}"


def test_every_actor_has_things_it_must_be_refused(cases):
    """A policy that allowed everything would pass the 'allowed' checks; these would not."""
    refused = [case.name for case in cases if case.expect == "denied"]
    for actor in ("cfn-exec:", "instance role:", "deploy role:", "operator:"):
        assert sum(name.startswith(actor) for name in refused) >= 3, actor


def test_example_arns_fill_every_placeholder():
    arn = sim.example_arn("arn:${Partition}:ec2:${Region}:${Account}:instance/${InstanceId}")
    assert arn == f"arn:aws:ec2:us-east-1:{sim.ACCOUNT}:instance/example"
    assert (
        sim.example_arn("arn:${Partition}:route53:::change/${Id}")
        == "arn:aws:route53:::change/example"
    )


def test_a_created_role_s_statements_are_read_with_real_arns(cases):
    """The instance role's S3 statement names the bucket the stack creates, not a token."""
    (uploads,) = [c for c in cases if c.name == "instance role: uploads and restores backups"]
    statements = json.loads(uploads.policies[0])["Statement"]
    resources = [
        r
        for s in statements
        for r in ([s["Resource"]] if isinstance(s["Resource"], str) else s["Resource"])
    ]
    assert any(
        r.startswith("arn:aws:s3:::thermocline-app-backups") and r.endswith("/*") for r in resources
    )
    assert "Fn::" not in uploads.policies[0] and "Ref" not in uploads.policies[0]
    assert uploads.boundary == "boundary.json"
