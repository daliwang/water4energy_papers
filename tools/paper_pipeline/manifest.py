"""Declarative manifest schema (`paper_manifest.json`) for the 8-phase Paper Lifecycle Pipeline."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

PIPELINE_PHASES: list[tuple[int, str]] = [
    (0, "Intake, Portfolio Split & Journal Contract"),
    (1, "Staged Verification & Versioned Draft (v1)"),
    (2, "Author-Side Co-Scientist Review & 4-Bucket Triage"),
    (3, "Bounded Execution, DOI Verification & Main/SI Split"),
    (4, "Fresh-Reader De-Scar, Journal Alignment & Prose Gate"),
    (5, "Strictly Blind Simulated Journal Peer Review"),
    (6, "Bounded R1/R2 Revision, Diff & Response to Reviewers"),
    (7, "Automated Submission Package & Release Gate"),
]


class AuthorEntry(BaseModel):
    name: str
    email: str = ""
    orcid: str = ""
    affiliation: str = ""
    corresponding: bool = False


class SiblingPaperContract(BaseModel):
    paper_id: str
    target_journal: str
    scope_boundary: str
    data_separation: str = ""


class PaperPaths(BaseModel):
    manuscript_tex: str
    manuscript_pdf: str
    bib_file: str
    figures_dir: str
    supplement_tex: str = ""
    supplement_pdf: str = ""
    highlights_txt: str = ""
    cover_letter_md: str = ""
    cover_letter_pdf: str = ""
    competing_interests_md: str = ""
    title_page_md: str = ""
    response_letter_md: str = ""
    diff_pdf: str = ""
    submission_package_dir: str = ""
    coscientist_config: str = ""
    prior_blind_review_dir: str = ""
    active_scripts: list[str] = Field(default_factory=list)
    active_results_json: list[str] = Field(default_factory=list)


class EmbargoPolicy(BaseModel):
    case_insensitive_terms: list[str] = Field(default_factory=list)
    case_sensitive_terms: list[str] = Field(default_factory=list)
    forbidden_filename_substrings: list[str] = Field(default_factory=list)


class ProsePolicy(BaseModel):
    max_abstract_words: int = 260
    max_pi_words: int = 400
    max_acronyms: int = 40
    max_numbers_per_1k: float = 120.0
    max_avg_sentence: float = 27.0
    max_long_sentence_pct: float = 25.0
    max_em_dashes: int = 0
    max_scar_hits: int = 0
    highlight_count: int = 5
    max_highlight_chars: int = 85


class CoverLetterPolicy(BaseModel):
    required_salutation_substring: str = "Editor-in-Chief"
    forbidden_substrings: list[str] = Field(default_factory=list)
    required_dois: list[str] = Field(default_factory=list)
    forbidden_dois: list[str] = Field(default_factory=list)
    max_pages: int = 1


class VersionRecord(BaseModel):
    version: str
    date: str
    summary: str
    pages: int | None = None
    prose_words: int | None = None
    unique_acronyms: int | None = None
    numbers_per_1k: float | None = None
    blind_decision: str | None = None
    blind_score: float | None = None
    human_gate_approved: bool = False


class PaperManifest(BaseModel):
    schema_version: str = "1.0"
    paper_id: str
    paper_title: str
    short_title: str = ""
    target_journal: str = "climate_services"
    journal_display_name: str = "Climate Services"
    git_branch: str = ""
    active_version: str = "v1"
    current_phase: int = Field(default=0, ge=0, le=7)
    max_blind_review_rounds: int = Field(default=2, ge=1, le=3)
    blind_review_rounds_completed: int = Field(default=0, ge=0)
    authors: list[AuthorEntry] = Field(default_factory=list)
    sibling_contracts: list[SiblingPaperContract] = Field(default_factory=list)
    paths: PaperPaths
    embargo_policy: EmbargoPolicy = Field(default_factory=EmbargoPolicy)
    prose_policy: ProsePolicy = Field(default_factory=ProsePolicy)
    cover_letter_policy: CoverLetterPolicy = Field(default_factory=CoverLetterPolicy)
    non_destructive_protected_dirs: list[str] = Field(default_factory=list)
    version_history: list[VersionRecord] = Field(default_factory=list)
    gate_status: dict[str, Literal["pending", "passed", "failed", "waived"]] = Field(
        default_factory=lambda: {
            "human_gate_1_triage": "pending",
            "human_gate_2_revision_scope": "pending",
        }
    )

    def resolve_path(self, rel_or_abs: str, base_dir: Path) -> Path | None:
        if not rel_or_abs or not rel_or_abs.strip():
            return None
        p = Path(rel_or_abs).expanduser()
        return p.resolve() if p.is_absolute() else (base_dir / p).resolve()


def load_manifest(path: str | Path) -> tuple[PaperManifest, Path]:
    p = Path(path).expanduser().resolve()
    data = json.loads(p.read_text(encoding="utf-8"))
    return PaperManifest.model_validate(data), p.parent


def save_manifest(manifest: PaperManifest, path: str | Path) -> Path:
    p = Path(path).expanduser().resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return p
