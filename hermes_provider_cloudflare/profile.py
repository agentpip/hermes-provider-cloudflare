"""Hermes ProviderProfile implementation for Cloudflare Workers AI."""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any

from providers.base import ProviderProfile

from .catalog import catalog_url_from_inference_url, fetch_model_ids
from .config import build_catalog_url, build_inference_base_url

FALLBACK_MODELS = (
    "@cf/moonshotai/kimi-k2.6",
    "@cf/google/gemma-4-26b-a4b-it",
    "@cf/meta/llama-4-scout-17b-16e-instruct",
    "@cf/moonshotai/kimi-k2.5",
    "@cf/nvidia/nemotron-3-120b-a12b",
    "@cf/openai/gpt-oss-120b",
    "@cf/openai/gpt-oss-20b",
    "@cf/zai-org/glm-4.7-flash",
)


def hermes_user_agent() -> str:
    """Return the Hermes versioned User-Agent with a stable fallback."""
    try:
        from hermes_cli import __version__

        return f"hermes-cli/{__version__}"
    except Exception:
        return "hermes-cli"


class CloudflareProfile(ProviderProfile):
    """Cloudflare Workers AI native catalog and OpenAI-compatible inference."""

    def __init__(self, *, catalog_url: str = "", **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.catalog_url = catalog_url

    def build_api_kwargs_extras(
        self,
        *,
        reasoning_config: dict | None = None,
        supports_reasoning: bool = False,
        session_id: str | None = None,
        **context: Any,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        extra_body: dict[str, Any] = {}
        if supports_reasoning:
            if reasoning_config is None:
                extra_body["reasoning"] = {"enabled": True, "effort": "medium"}
            else:
                extra_body["reasoning"] = dict(reasoning_config)
                effort = str(reasoning_config.get("effort") or "").strip().casefold()
                if effort == "none" or reasoning_config.get("enabled") is False:
                    extra_body["think"] = False

        top_level: dict[str, Any] = {}
        if session_id:
            top_level["extra_headers"] = {"x-session-affinity": str(session_id)}
        return extra_body, top_level

    def fetch_models(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout: float = 8.0,
    ) -> list[str] | None:
        """Fetch the native catalog rather than probing an OpenAI /models route."""
        catalog_url = self.catalog_url or catalog_url_from_inference_url(base_url or "")
        if not api_key or not catalog_url:
            return None
        return fetch_model_ids(
            catalog_url,
            api_key,
            timeout=timeout,
            user_agent=self.default_headers.get("User-Agent", "hermes-cli"),
        )


def _load_dotenv_values() -> dict:
    """Read simple KEY=VALUE pairs from ``$HERMES_HOME/.env`` (default ~/.hermes).

    Hermes resolves provider credentials from this file but does not export them
    into ``os.environ``. A provider that needs configuration beyond the API
    token -- here the account id used to build the inference and catalog URLs --
    therefore cannot see it via ``os.environ`` alone.
    """
    home = os.environ.get("HERMES_HOME") or os.path.join(os.path.expanduser("~"), ".hermes")
    values: dict = {}
    try:
        with open(os.path.join(home, ".env"), encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or "=" not in stripped:
                    continue
                key, val = stripped.split("=", 1)
                val = val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                    val = val[1:-1]
                values[key.strip()] = val
    except OSError:
        pass
    return values


def _resolve_env(env):
    """Environment build_profile() reads from.

    An explicit ``env`` (including an empty dict) is used verbatim so callers
    stay in full control. Only the ambient case (``env is None``) augments
    ``os.environ`` with ``$HERMES_HOME/.env`` -- Hermes keeps provider config
    like ``CLOUDFLARE_ACCOUNT_ID`` there and does not export it to ``os.environ``,
    so without this the account id is missing and no endpoint can be built.
    ``os.environ`` still wins over ``.env``.
    """
    if env is not None:
        return env
    dotenv = _load_dotenv_values()
    if not dotenv:
        return os.environ
    merged = dict(dotenv)
    merged.update(os.environ)
    return merged


def build_profile(env: Mapping[str, str] | None = None) -> CloudflareProfile:
    """Build a profile from a concrete environment snapshot."""
    values = _resolve_env(env)
    base_url = build_inference_base_url(values)
    env_vars = ("CLOUDFLARE_WORKERS_AI_API_TOKEN",) if base_url else ()
    return CloudflareProfile(
        name="cloudflare",
        aliases=("cloudflare-workers-ai", "workers-ai", "workersai", "cf", "cf-ai"),
        display_name="Cloudflare Workers AI",
        description="Cloudflare Workers AI with native model discovery",
        signup_url="https://developers.cloudflare.com/workers-ai/",
        api_mode="chat_completions",
        env_vars=env_vars,
        base_url=base_url,
        catalog_url=build_catalog_url(values),
        auth_type="api_key",
        supports_health_check=False,
        supports_vision=True,
        fallback_models=FALLBACK_MODELS,
        default_headers={"User-Agent": hermes_user_agent()},
    )
