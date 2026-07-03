"""Configuration for the harness runner.

All values are overridable via environment variables so the same code runs
against a local llama-server proxy or a remote provider without edits.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name, default)).expanduser().resolve()


@dataclass
class Config:
    """Runner configuration, populated from the environment.

    Attributes:
        target_repo: Path to the target git repo whose feature branches we build.
        work_dir: Directory under which per-feature worktrees are created.
        compose_file: docker-compose.yml that brings up sandbox + proxy.
        opencode_base_url: Base URL of the opencode server API.
        provider: opencode provider id (the custom proxy provider).
        model: Model id passed to opencode sessions.
        max_retries: Retries per task before the feature HALTs.
        task_timeout_s: Wall-clock budget per task implementation session.
    """

    target_repo: Path = field(default_factory=lambda: _env_path("TARGET_REPO", "."))
    work_dir: Path = field(
        default_factory=lambda: _env_path("WORK_DIR", "./.harness-work")
    )
    compose_file: Path = field(
        default_factory=lambda: _env_path(
            "COMPOSE_FILE", "./harness/sandbox/docker-compose.yml"
        )
    )
    opencode_base_url: str = field(
        default_factory=lambda: os.environ.get(
            "OPENCODE_BASE_URL", "http://127.0.0.1:4096"
        )
    )
    provider: str = field(
        default_factory=lambda: os.environ.get("OPENCODE_PROVIDER", "proxy")
    )
    # NOTE: this is the runner-side model. It cannot be the single source of
    # truth because opencode needs its own config: the same model MUST also be
    # listed in harness/sandbox/opencode.json (the sandbox provider config).
    # server.py logs the active model_ref at startup so a mismatch is visible.
    model: str = field(
        default_factory=lambda: os.environ.get(
            "OPENROUTER_MODEL", "qwen/qwen3.6-35b-a3b"
        )
    )
    suite_cmd: str = field(
        default_factory=lambda: os.environ.get("SUITE_CMD", "python3 -m pytest")
    )
    max_retries: int = field(
        default_factory=lambda: int(os.environ.get("MAX_RETRIES", "2"))
    )
    task_timeout_s: int = field(
        default_factory=lambda: int(os.environ.get("TASK_TIMEOUT_S", "900"))
    )

    @property
    def model_ref(self) -> str:
        """opencode model reference, ``provider/model`` form."""
        return f"{self.provider}/{self.model}"

    def __post_init__(self) -> None:
        # Fail fast on the one path that must already exist.
        if not self.target_repo.exists():
            raise ValueError(f"target_repo does not exist: {self.target_repo}")
        self.work_dir.mkdir(parents=True, exist_ok=True)


def load_config() -> Config:
    """Build a Config from the current environment."""
    return Config()
