"""What the CDK app takes from outside this public repo, checked before anything is built.

- ``THERMOCLINE_ALERT_EMAIL`` and ``THERMOCLINE_HOSTED_ZONE_ID``: from the environment, else the
  repo's gitignored ``.env`` (the environment wins). Neither is ever written into the repo.
- ``thermocline:amiId`` and ``thermocline:costCenter``: cdk.json context.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

AMI_LOOKUP = (
    "aws ssm get-parameter --name "
    "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64 "
    "--query Parameter.Value --output text"
)


class SettingsError(Exception):
    """A setting is missing or malformed; the message names it and says where it comes from."""


@dataclass(frozen=True)
class Settings:
    alert_email: str
    hosted_zone_id: str
    ami_id: str
    cost_center: str


def _dotenv(path: Path) -> dict[str, str]:
    """KEY=VALUE lines, as the app's own reader takes them (``thermocline._load_dotenv``)."""
    if not path.is_file():
        return {}
    values = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def _check(name: str, value: object, pattern: str, where: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        shown = repr(value) if value else "missing"
        raise SettingsError(f"{name} is {shown}; {where}")
    return value


def read(environ: Mapping[str, str], dotenv: Path, context: Mapping[str, object]) -> Settings:
    from_file = _dotenv(dotenv)

    def env(name: str) -> str | None:
        return environ.get(name) or from_file.get(name)

    return Settings(
        alert_email=_check(
            "THERMOCLINE_ALERT_EMAIL",
            env("THERMOCLINE_ALERT_EMAIL"),
            r"[^@\s]+@[^@\s]+\.[^@\s]+",
            "set it in the environment or the repo's .env (the budget and anomaly alerts go there)",
        ),
        hosted_zone_id=_check(
            "THERMOCLINE_HOSTED_ZONE_ID",
            env("THERMOCLINE_HOSTED_ZONE_ID"),
            r"Z[A-Z0-9]{1,31}",
            "set it in the environment or the repo's .env: the ID of thermocline.blue's hosted "
            "zone (Route 53 → Hosted zones), without /hostedzone/",
        ),
        ami_id=_check(
            "thermocline:amiId",
            context.get("thermocline:amiId"),
            r"ami-[0-9a-f]{8,17}",
            f"pin it in infra/cdk.json's context; the current Amazon Linux 2023 arm64 AMI, read "
            f"as the cdk-thermo-lookup role (the operator role can't read AWS's parameters): "
            f"{AMI_LOOKUP}",
        ),
        cost_center=_check(
            "thermocline:costCenter",
            context.get("thermocline:costCenter"),
            r"[A-Za-z0-9 _.:/=+\-@]{1,256}",
            "set it in infra/cdk.json's context: the CostCenter tag on every resource",
        ),
    )
