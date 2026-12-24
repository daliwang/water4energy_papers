"""Configuration models and safe environment loading for the Co-Scientist review agent."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field


BackendName = Literal[
    "auto",
    "gemini-enterprise",
    "genai-interactions",
    "vertex-reasoning-engine",
    "http-rest",
    "local-multiagent",
    "dry-run",
]


class GitConfig(BaseModel):
    remote: str = "origin"
    branch: str = "main"
    repo_root: str = "."


class ManuscriptConfig(BaseModel):
    pdf_path: str
    tex_path: str | None = None
    bib_path: str | None = None
    highlights_path: str | None = None
    supplementary_json_paths: list[str] = Field(default_factory=list)
    reference_pdfs: list[str] = Field(default_factory=list)
    max_pdf_chars: int = 120_000


class BackendConfig(BaseModel):
    preferred: BackendName = "auto"
    # Gemini Enterprise / Discovery Engine streamAssist API (science.cloud.google / vertexaisearch.cloud.google)
    enterprise_project_env: str = "GEMINI_ENTERPRISE_PROJECT"
    enterprise_location_env: str = "GEMINI_ENTERPRISE_LOCATION"
    enterprise_engine_env: str = "GEMINI_ENTERPRISE_ENGINE_ID"
    enterprise_agent_env: str = "GEMINI_ENTERPRISE_AGENT_ID"
    enterprise_default_location: str = "us"
    # Hosted google-genai Interactions API (e.g., Co-Scientist / Deep Research agent ID)
    genai_agent_env: str = "COSCIENTIST_AGENT_ID"
    genai_default_agent: str = ""
    # Vertex AI Reasoning / Agent Engine resource name env var
    vertex_engine_env: str = "VERTEX_REASONING_ENGINE"
    # Generic hosted REST endpoint (Gemini Enterprise / Discovery Engine / DOE Genesis)
    rest_endpoint_env: str = "COSCIENTIST_ENDPOINT"
    rest_api_key_env: str = "COSCIENTIST_API_KEY"
    rest_poll_endpoint_env: str = "COSCIENTIST_POLL_ENDPOINT"
    rest_auth_mode: Literal["auto", "bearer-key", "google-adc"] = "auto"
    # Local Co-Scientist multi-agent loop model (via google-genai)
    local_model: str = "gemini-2.5-pro"
    use_vertexai: bool = False
    gcp_project_env: str = "GOOGLE_CLOUD_PROJECT"
    gcp_location: str = "us-central1"
    poll_interval_seconds: int = 10
    timeout_seconds: int = 1800


class AuditRules(BaseModel):
    forbidden_terms: list[str] = Field(
        default_factory=lambda: [
            "Gate G1",
            "Gate B4",
            "Gate C",
            "Gate D",
            "Option A",
            "Phase I",
            "Phase II",
            "Wave 1",
            "Wave 7",
            "Slurm",
            "receipt ID",
        ]
    )
    max_highlight_chars: int = 85
    min_highlights: int = 3
    max_highlights: int = 5


class ReviewConfig(BaseModel):
    paper_id: str
    paper_title: str
    target_journal: str
    output_dir: str
    git: GitConfig = Field(default_factory=GitConfig)
    manuscript: ManuscriptConfig
    probe_axes: list[str] = Field(default_factory=list)
    hard_constraints: list[str] = Field(default_factory=list)
    seed_assets: list[str] = Field(default_factory=list)
    backend: BackendConfig = Field(default_factory=BackendConfig)
    audit_rules: AuditRules = Field(default_factory=AuditRules)

    def resolve_path(self, raw_path: str, base_dir: Path) -> Path:
        p = Path(raw_path)
        if p.is_absolute():
            return p
        return (base_dir / p).resolve()


def load_dotenv_files(paths: list[Path]) -> dict[str, bool]:
    """Safely load KEY=VALUE pairs into os.environ without overwriting existing env vars.

    Returns a map of file path -> whether it was loaded; never returns secret values.
    """
    loaded: dict[str, bool] = {}
    for env_path in paths:
        if not env_path.is_file():
            loaded[str(env_path)] = False
            continue
        for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[len("export ") :].strip()
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
        loaded[str(env_path)] = True
    return loaded


def find_repo_root(start: Path) -> Path:
    cur = start.resolve()
    for parent in [cur, *cur.parents]:
        if (parent / ".git").exists():
            return parent
    return cur


def load_review_config(config_path: str | Path) -> tuple[ReviewConfig, Path, Path]:
    """Load ReviewConfig JSON and return (config, config_dir, repo_root)."""
    cfg_file = Path(config_path).resolve()
    if not cfg_file.is_file():
        raise FileNotFoundError(f"Review config not found: {cfg_file}")
    raw: dict[str, Any] = json.loads(cfg_file.read_text(encoding="utf-8"))
    cfg = ReviewConfig.model_validate(raw)
    cfg_dir = cfg_file.parent
    repo_root = cfg.resolve_path(cfg.git.repo_root, cfg_dir)
    if not (repo_root / ".git").exists():
        repo_root = find_repo_root(cfg_dir)

    # Load ~/.env and repo .env safely without leaking secrets
    load_dotenv_files([repo_root / ".env", Path.home() / ".env"])
    return cfg, cfg_dir, repo_root


def credential_presence_report(cfg: ReviewConfig) -> dict[str, bool]:
    """Return boolean presence of relevant credential/config env vars (never values)."""
    keys = [
        cfg.backend.enterprise_project_env,
        cfg.backend.enterprise_location_env,
        cfg.backend.enterprise_engine_env,
        cfg.backend.enterprise_agent_env,
        cfg.backend.genai_agent_env,
        cfg.backend.vertex_engine_env,
        cfg.backend.rest_endpoint_env,
        cfg.backend.rest_api_key_env,
        cfg.backend.gcp_project_env,
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_APPLICATION_CREDENTIALS",
    ]
    return {k: bool(os.environ.get(k)) for k in dict.fromkeys(keys)}
