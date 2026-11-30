"""Load the candidate profile and runtime settings."""

import json
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from importlib.resources import files
from pathlib import Path
from typing import TypeVar, get_type_hints

from jobradar.models import RemoteEligibility


class ConfigurationError(ValueError):
    """A configuration error whose message is safe to display."""


@dataclass(frozen=True, slots=True)
class Profile:
    experience_years: int
    preferred_experience: tuple[int, ...]
    extended_experience: tuple[int, ...]
    cities: tuple[str, ...]
    country: str
    remote_eligibility: tuple[str, ...]
    target_roles: tuple[str, ...]
    excluded_roles: tuple[str, ...]
    preferred_company_types: tuple[str, ...]
    excluded_company_types: tuple[str, ...]
    primary_skills: tuple[str, ...]
    additional_skills: tuple[str, ...]
    adjacent_knowledge: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ScoringWeights:
    skills: int
    role: int
    experience: int
    location: int
    domain: int


@dataclass(frozen=True, slots=True)
class Polling:
    job_minutes: int
    company_minutes: int
    remote_minutes: int
    closure_minutes: int
    concurrency: int
    request_timeout_seconds: int
    per_domain_interval_seconds: int
    closure_successful_misses: int
    log_retention_days: int
    company_budget: int
    scan_budget: int
    regular_company_minutes: int
    inactive_company_minutes: int
    request_budget: int
    execution_deadline_seconds: int
    response_mib: int
    ats_response_mib: int
    greenhouse_detail_budget: int
    bootstrap_company_budget: int
    resolution_request_reserve: int


@dataclass(frozen=True, slots=True)
class Notifications:
    enabled: bool
    top_jobs: int


@dataclass(frozen=True, slots=True)
class FreshnessSettings:
    job_lookback_hours: int
    fresh_job_hours: int
    include_unknown_posted_date: bool


@dataclass(frozen=True, slots=True)
class Settings:
    profile: Profile
    scoring: ScoringWeights
    polling: Polling
    notifications: Notifications
    freshness: FreshnessSettings


Section = TypeVar("Section", Profile, ScoringWeights, Polling, Notifications, FreshnessSettings)
SECTIONS = {
    "profile": Profile,
    "scoring": ScoringWeights,
    "polling": Polling,
    "notifications": Notifications,
    "freshness": FreshnessSettings,
}


def _load_section(model: type[Section], name: str, values: dict) -> Section:
    types = get_type_hints(model)
    if values.keys() != types.keys():
        raise ConfigurationError(f"Missing or unsupported keys in [{name}].")
    normalized = {}
    for key, expected in types.items():
        value = values[key]
        if expected in (tuple[str, ...], tuple[int, ...]):
            element_type = expected.__args__[0]
            valid = isinstance(value, list) and all(
                type(item) is element_type and (element_type is int or bool(item.strip()))
                for item in value
            )
            if valid:
                value = tuple(value)
        else:
            valid = type(value) is expected and (expected is not str or bool(value.strip()))
        if not valid:
            raise ConfigurationError(f"Invalid value type for {name}.{key}.")
        normalized[key] = value
    return model(**normalized)


def load_settings(path: Path | None = None, overrides: dict | None = None) -> Settings:
    defaults = files(__package__).joinpath("defaults.toml").read_text(encoding="utf-8")
    values = tomllib.loads(defaults)
    layers = [overrides or {}]
    if path is not None:
        try:
            with path.open("rb") as file:
                layers.append(tomllib.load(file))
        except (OSError, ValueError):
            raise ConfigurationError("Unable to read the configuration override as TOML.") from None
    for layer in layers:
        for name, section in layer.items():
            if name not in SECTIONS or not isinstance(section, dict):
                raise ConfigurationError("Unsupported configuration section.")
            values[name].update(section)

    settings = Settings(**{
        name: _load_section(model, name, values[name]) for name, model in SECTIONS.items()
    })
    if set(settings.profile.remote_eligibility) - set(RemoteEligibility):
        raise ConfigurationError("Unsupported profile.remote_eligibility value.")
    preferred = settings.profile.preferred_experience
    extended = settings.profile.extended_experience
    if not (
        len(preferred) == len(extended) == 2
        and 0 <= extended[0] <= preferred[0] <= preferred[1] <= extended[1]
        and settings.profile.experience_years >= 0
    ):
        raise ConfigurationError("Experience values must be nonnegative and preferred range must fit within extended range.")
    weights = [getattr(settings.scoring, item.name) for item in fields(settings.scoring)]
    if min(weights) < 0 or sum(weights) != 100:
        raise ConfigurationError("Scoring weights must be nonnegative and sum to 100.")
    if any(getattr(settings.polling, item.name) <= 0 for item in fields(settings.polling)):
        raise ConfigurationError("Polling values must be positive.")
    if not 1 <= settings.polling.response_mib <= settings.polling.ats_response_mib <= 24:
        raise ConfigurationError("Response limits must be ordered and between 1 and 24 MiB.")
    if settings.polling.closure_successful_misses < 2:
        raise ConfigurationError("Closure requires at least two successful scans with the job absent.")
    if settings.notifications.top_jobs < 0:
        raise ConfigurationError("notifications.top_jobs must be nonnegative.")
    if not 0 < settings.freshness.fresh_job_hours <= settings.freshness.job_lookback_hours:
        raise ConfigurationError("Freshness hours must be positive and fit within the lookback.")
    return settings


@dataclass(frozen=True, slots=True)
class Credentials:
    sheet_id: str = field(repr=False)
    service_account_json: str = field(repr=False)
    bot_token: str = field(repr=False)
    chat_id: str = field(repr=False)

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> "Credentials":
        return cls(*(environment.get(name, "").strip() for name in CREDENTIAL_NAMES))

    def issues(self, *, notifications_enabled: bool = True, sheets_enabled: bool = True) -> list[str]:
        issues = []
        for name, item in zip(CREDENTIAL_NAMES, fields(self), strict=True):
            if not notifications_enabled and name.startswith("TELEGRAM_"):
                continue
            if not sheets_enabled and name.startswith("GOOGLE_"):
                continue
            value = getattr(self, item.name)
            if not value or value.startswith("your_"):
                issues.append(f"Missing environment variable {name}.")
        if sheets_enabled and self.sheet_id and not self.sheet_id.startswith("your_"):
            if not re.fullmatch(r"[A-Za-z0-9_-]+", self.sheet_id):
                issues.append("GOOGLE_SHEET_ID has an invalid format.")
        if notifications_enabled and self.bot_token and not self.bot_token.startswith("your_"):
            if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", self.bot_token):
                issues.append("TELEGRAM_BOT_TOKEN has an invalid format.")
        if sheets_enabled and self.service_account_json and not self.service_account_json.startswith("your_"):
            try:
                account = json.loads(self.service_account_json)
            except ValueError:
                account = None
            if not (
                isinstance(account, dict)
                and account.get("type") == "service_account"
                and all(
                    isinstance(account.get(key), str) and account[key].strip()
                    for key in ("client_email", "private_key")
                )
            ):
                issues.append("GOOGLE_SERVICE_ACCOUNT_JSON must contain a Google service account credential.")
        return issues


CREDENTIAL_NAMES = (
    "GOOGLE_SHEET_ID",
    "GOOGLE_SERVICE_ACCOUNT_JSON",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
)
