"""RED checkpoint: settings read as given, unchecked."""

from __future__ import annotations

from dataclasses import dataclass


class SettingsError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    alert_email: str
    hosted_zone_id: str
    ami_id: str
    cost_center: str


def read(environ, dotenv, context) -> Settings:
    return Settings(
        alert_email=environ.get("THERMOCLINE_ALERT_EMAIL", ""),
        hosted_zone_id=environ.get("THERMOCLINE_HOSTED_ZONE_ID", ""),
        ami_id=context.get("thermocline:amiId", ""),
        cost_center=context.get("thermocline:costCenter", ""),
    )
