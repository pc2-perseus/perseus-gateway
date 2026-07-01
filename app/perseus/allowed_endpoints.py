import json
import logging
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from app.core.settings import settings
from app.core.utils import resolve_config_path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass
class AllowedEndpointRule:
    pattern: str
    methods: tuple[str, ...]
    require_login: bool = True

    def matches(self, path: str, method: str) -> bool:
        normalized_path = path.lstrip("/")

        # use fnmatchcase to use wildcard matching
        if not fnmatchcase(normalized_path, self.pattern):
            return False

        normalized_method = method.upper()

        # methods can be a wildcard or a list of methods
        return "*" in self.methods or normalized_method in self.methods

    def to_public_dict(self) -> dict[str, str | list[str] | bool]:
        display_pattern = self.pattern
        if not display_pattern:
            display_pattern = "/"
        elif not display_pattern.startswith("/"):
            display_pattern = f"/{display_pattern}"

        payload: dict[str, str | list[str] | bool] = {
            "pattern": display_pattern,
            "methods": list(self.methods),
            "require_login": self.require_login,
        }
        return payload


_ALLOWED_ENDPOINTS: list[AllowedEndpointRule] | None = None


def _normalize_methods(raw_methods: list[object]) -> tuple[str, ...]:
    normalized: list[str] = []
    for method in raw_methods:
        if not isinstance(method, str):
            continue
        cleaned = method.strip().upper()
        if not cleaned:
            continue
        if cleaned in {"ALL", "ANY"}:
            cleaned = "*"
        if cleaned not in normalized:
            normalized.append(cleaned)
    if not normalized:
        raise ValueError("Methods list must not be empty.")
    return tuple(normalized)


def _load_allowed_endpoints() -> list[AllowedEndpointRule]:
    config_path = resolve_config_path(settings.allowed_endpoints_config_path)
    try:
        with config_path.open("r", encoding="utf-8") as config_file:
            doc = json.load(config_file)
    except FileNotFoundError:
        logging.warning(
            "Allowed endpoints configuration file not found: %s", config_path
        )
        return []
    except json.JSONDecodeError as exc:
        logging.error(
            "Failed to parse allowed endpoints config %s: %s", config_path, exc
        )
        return []

    raw_rules = doc.get("endpoints", [])
    if not isinstance(raw_rules, list):
        logging.error("Invalid allowed endpoints config: 'endpoints' must be a list.")
        return []

    rules: list[AllowedEndpointRule] = []
    for index, entry in enumerate(raw_rules, start=1):
        if not isinstance(entry, dict):
            logging.warning(
                "Skipping allowed endpoint entry #%d because it is not a dictionary.",
                index,
            )
            continue

        raw_path = entry.get("path")
        raw_methods = entry.get("methods")
        raw_require_login = entry.get("require_login", True)

        if not isinstance(raw_path, str) or not raw_path.strip():
            logging.warning(
                "Skipping allowed endpoint entry #%d because it has no path.", index
            )
            continue
        if not isinstance(raw_methods, list):
            logging.warning(
                "Skipping allowed endpoint entry #%d because it has no methods list.",
                index,
            )
            continue

        normalized_pattern = raw_path.strip().lstrip("/")
        try:
            normalized_methods = _normalize_methods(raw_methods)
        except ValueError:
            logging.warning(
                "Skipping allowed endpoint entry #%d because it defines no methods.",
                index,
            )
            continue

        # Ensure require_login is a boolean; default to True if not provided or invalid
        if not isinstance(raw_require_login, bool):
            logging.warning(
                "Endpoint entry #%d has invalid require_login value, defaulting to True.",
                index,
            )
            require_login = True
        else:
            require_login = raw_require_login

        rules.append(
            AllowedEndpointRule(
                pattern=normalized_pattern,
                methods=normalized_methods,
                require_login=require_login,
            )
        )

    return rules


def _get_allowed_endpoints() -> list[AllowedEndpointRule]:
    global _ALLOWED_ENDPOINTS
    if _ALLOWED_ENDPOINTS is None:
        _ALLOWED_ENDPOINTS = _load_allowed_endpoints()
    return _ALLOWED_ENDPOINTS


def get_allowed_endpoints() -> list[dict[str, Any]]:
    return [rule.to_public_dict() for rule in _get_allowed_endpoints()]


def is_endpoint_allowed(endpoint: str, method: str) -> bool:
    normalized_endpoint = endpoint.lstrip("/")
    normalized_method = method.upper()
    return any(
        rule.matches(normalized_endpoint, normalized_method)
        for rule in _get_allowed_endpoints()
    )


def endpoint_requires_login(endpoint: str, method: str) -> bool:
    """
    Check if an endpoint requires login.
    Returns True if the endpoint requires login, False otherwise.
    If endpoint is not allowed, returns True (safe default).
    """
    normalized_endpoint = endpoint.lstrip("/")
    normalized_method = method.upper()
    for rule in _get_allowed_endpoints():
        if rule.matches(normalized_endpoint, normalized_method):
            return rule.require_login
    # If no rule matches, return True (require login by default for safety)
    return True
