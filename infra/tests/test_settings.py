"""What the CDK app reads from outside the repo, and what it refuses (ADR 0054).

The alert email and the hosted zone ID never go into this public repo: they come from the
environment or the repo's gitignored ``.env``. The AMI and the cost center are cdk.json context.
"""

from __future__ import annotations

import pytest

from thermocline_infra.settings import SettingsError, read

CONTEXT = {"thermocline:amiId": "ami-0123456789abcdef0", "thermocline:costCenter": "DIVE"}
ENV = {
    "THERMOCLINE_ALERT_EMAIL": "alerts@example.com",
    "THERMOCLINE_HOSTED_ZONE_ID": "Z0123456789ABCDEFGHIJ",
}


def test_reads_the_environment_and_the_context(tmp_path):
    s = read(ENV, tmp_path / ".env", CONTEXT)
    assert (s.alert_email, s.hosted_zone_id) == ("alerts@example.com", "Z0123456789ABCDEFGHIJ")
    assert (s.ami_id, s.cost_center) == ("ami-0123456789abcdef0", "DIVE")


def test_falls_back_to_the_repo_dotenv(tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        "# local\nAISSTREAM_API_KEY=secret\n"
        "THERMOCLINE_ALERT_EMAIL=from-file@example.com\n"
        "THERMOCLINE_HOSTED_ZONE_ID = ZFROMFILE123\n"
    )
    s = read({}, dotenv, CONTEXT)
    assert (s.alert_email, s.hosted_zone_id) == ("from-file@example.com", "ZFROMFILE123")


def test_the_environment_wins_over_dotenv(tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text("THERMOCLINE_ALERT_EMAIL=from-file@example.com\n")
    s = read(ENV, dotenv, CONTEXT)
    assert s.alert_email == "alerts@example.com"


@pytest.mark.parametrize(
    ("env", "context", "named"),
    [
        ({**ENV, "THERMOCLINE_ALERT_EMAIL": ""}, CONTEXT, "THERMOCLINE_ALERT_EMAIL"),
        ({**ENV, "THERMOCLINE_ALERT_EMAIL": "not-an-address"}, CONTEXT, "THERMOCLINE_ALERT_EMAIL"),
        ({"THERMOCLINE_ALERT_EMAIL": "a@example.com"}, CONTEXT, "THERMOCLINE_HOSTED_ZONE_ID"),
        (
            {**ENV, "THERMOCLINE_HOSTED_ZONE_ID": "/hostedzone/Z0123"},
            CONTEXT,
            "THERMOCLINE_HOSTED_ZONE_ID",
        ),
        (ENV, {**CONTEXT, "thermocline:amiId": "ami-PINME"}, "thermocline:amiId"),
        (ENV, {"thermocline:costCenter": "DIVE"}, "thermocline:amiId"),
        (ENV, {**CONTEXT, "thermocline:costCenter": ""}, "thermocline:costCenter"),
    ],
)
def test_a_missing_or_malformed_setting_stops_the_synth_and_names_it(tmp_path, env, context, named):
    with pytest.raises(SettingsError, match=named):
        read(env, tmp_path / ".env", context)
