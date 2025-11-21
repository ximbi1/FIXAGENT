from __future__ import annotations

import os
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml


@dataclass(slots=True)
class AgentSettings:
    """Parámetros que controlan el ciclo de vida del agente."""

    model: str = "gpt-4o-mini"
    max_steps: int = 12
    timeout: int = 90
    truncate: int = 6000
    workdir: Path = field(default_factory=Path.cwd)
    base_url: str = "http://127.0.0.1:8080"
    api_timeout: int = 600
    auto_start: bool = False
    server_start_timeout: int = 30
    post_start_delay: int = 0
    llama_binary: Optional[Path] = None
    llama_args: List[str] = field(default_factory=list)


def _load_yaml(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def _expand_path(value: Optional[str], *, base: Path) -> Optional[Path]:
    if not value:
        return None
    return (base / value).expanduser().resolve()


def load_settings(*, config_path: Optional[Path] = None, overrides: Optional[Dict[str, Any]] = None) -> AgentSettings:
    """Combina archivo YAML, variables de entorno y overrides del CLI."""

    overrides = overrides or {}
    cwd = Path.cwd()

    potential_configs = [config_path] if config_path else []
    potential_configs.append(cwd / "fixagent.yml")
    config_home = os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")
    potential_configs.append(Path(config_home) / "fixagent" / "config.yml")

    merged: Dict[str, Any] = {}
    for path in potential_configs:
        if path is None:
            continue
        merged.update(_load_yaml(path))

    env_map: Dict[str, Any] = {
        "model": os.environ.get("FIXAGENT_MODEL"),
        "max_steps": os.environ.get("FIXAGENT_MAX_STEPS"),
        "timeout": os.environ.get("FIXAGENT_TIMEOUT"),
        "truncate": os.environ.get("FIXAGENT_TRUNCATE"),
        "workdir": os.environ.get("FIXAGENT_WORKDIR"),
        "base_url": os.environ.get("FIXAGENT_BASE_URL"),
        "api_timeout": os.environ.get("FIXAGENT_API_TIMEOUT"),
        "auto_start": os.environ.get("FIXAGENT_AUTO_START"),
        "server_start_timeout": os.environ.get("FIXAGENT_SERVER_START_TIMEOUT"),
        "post_start_delay": os.environ.get("FIXAGENT_POST_START_DELAY"),
        "llama_binary": os.environ.get("FIXAGENT_LLAMA_BINARY"),
        "llama_args": os.environ.get("FIXAGENT_LLAMA_ARGS"),
    }

    for key, value in env_map.items():
        if value is None:
            continue
        merged[key] = value

    merged.update({k: v for k, v in overrides.items() if v is not None})

    settings = AgentSettings()
    settings.model = str(merged.get("model", settings.model))
    settings.max_steps = int(merged.get("max_steps", settings.max_steps))
    settings.timeout = int(merged.get("timeout", settings.timeout))
    settings.truncate = int(merged.get("truncate", settings.truncate))
    workdir_override = merged.get("workdir")
    settings.workdir = _expand_path(str(workdir_override), base=cwd) if workdir_override else cwd
    settings.base_url = str(merged.get("base_url", settings.base_url)).rstrip("/")
    settings.api_timeout = int(merged.get("api_timeout", settings.api_timeout))
    settings.auto_start = _coerce_bool(merged.get("auto_start"), default=settings.auto_start)
    settings.server_start_timeout = int(
        merged.get("server_start_timeout", settings.server_start_timeout)
    )
    settings.post_start_delay = int(merged.get("post_start_delay", settings.post_start_delay))
    llama_binary = merged.get("llama_binary")
    settings.llama_binary = (
        _expand_path(str(llama_binary), base=cwd) if llama_binary else None
    )
    llama_args = merged.get("llama_args")
    if llama_args is not None:
        settings.llama_args = _coerce_args(llama_args)

    return settings


def _coerce_bool(value: Any, *, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _coerce_args(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return shlex.split(value)
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    return [str(value)]
