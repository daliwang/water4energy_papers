"""Pydantic data models for journal profiles, blind submission intake, and editorial outputs.

Compatible with both Python 3.9+/Pydantic v1 and Python 3.10+/Pydantic v2.
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

ReviewMode = Literal["initial", "revision", "metareview"]
BackendMode = Literal["auto", "local-gemini", "gemini-enterprise", "dry-run"]
EditorialDecision = Literal[
    "Accept",
    "Minor Revision",
    "Major Revision",
    "Reject & Resubmit",
    "Reject",
]


class CompatModel(BaseModel):
    """BaseModel shim exposing Pydantic v2 `.model_validate()` / `.model_dump()` on Pydantic v1."""

    if not hasattr(BaseModel, "model_validate"):

        @classmethod
        def model_validate(cls, obj: Any) -> Any:  # type: ignore[override]
            return cls.parse_obj(obj)

    if not hasattr(BaseModel, "model_dump"):

        def model_dump(self, **kwargs: Any) -> Dict[str, Any]:  # type: ignore[override]
            return self.dict(**kwargs)


class RubricCriterion(CompatModel):
    id: str
    name: str
    weight: float = Field(ge=0.0, le=1.0)
    description: str
    score_5_anchor: str
    score_3_anchor: str
    score_1_anchor: str


class ReviewerArchetype(CompatModel):
    id: str
    title: str
    expertise: str
    primary_lens: str
    signature_questions: List[str] = Field(default_factory=list)


class LiteratureReference(CompatModel):
    title: str
    authors: List[str] = Field(default_factory=list)
    year: Optional[int] = None
    doi: Optional[str] = None
    openalex_id: Optional[str] = None
    cited_by_count: Optional[int] = None
    venue: str = ""
    url: str = ""
    abstract_snippet: str = ""
    role: str = ""


class StructuralRequirements(CompatModel):
    article_types: List[str] = Field(default_factory=list)
    review_model: str = "single-anonymous"
    abstract_word_range: Tuple[int, int] = (150, 300)
    requires_highlights: bool = False
    min_highlights: int = 3
    max_highlights: int = 5
    max_highlight_chars: int = 85
    required_sections: List[str] = Field(default_factory=list)
    recommended_sections: List[str] = Field(default_factory=list)
    max_recommended_acronyms: int = 40
    max_recommended_numbers_per_1k: float = 120.0
    max_recommended_avg_sentence_words: float = 28.0
    data_code_policy: str = ""
    ai_disclosure_policy: str = ""
    ethics_policy: str = ""


class Bibliometrics(CompatModel):
    works_count: Optional[int] = None
    cited_by_count: Optional[int] = None
    two_year_mean_citedness: Optional[float] = None
    h_index: Optional[int] = None
    i10_index: Optional[int] = None
    top_topics: List[Dict[str, Any]] = Field(default_factory=list)
    retrieved_utc: str = ""


class AimsAndScope(CompatModel):
    mission: str
    core_objectives: List[str] = Field(default_factory=list)
    target_audience: List[str] = Field(default_factory=list)
    in_scope_themes: List[str] = Field(default_factory=list)
    out_of_scope_and_desk_reject_triggers: List[str] = Field(default_factory=list)


class EditorialPreferences(CompatModel):
    what_editors_reward: List[str] = Field(default_factory=list)
    common_weaknesses_and_pitfalls: List[str] = Field(default_factory=list)
    main_text_vs_si_philosophy: str = ""
    prose_and_presentation_norms: List[str] = Field(default_factory=list)


class DecisionCalibration(CompatModel):
    accept: str
    minor_revision: str
    major_revision: str
    reject_and_resubmit: str
    reject: str


class JournalProfile(CompatModel):
    slug: str
    name: str
    short_name: str = ""
    publisher: str = ""
    issn: List[str] = Field(default_factory=list)
    issn_l: str = ""
    openalex_source_id: str = ""
    homepage_url: str = ""
    is_open_access: bool = False
    founded_year: Optional[int] = None
    editorial_leadership_notes: str = ""
    bibliometrics: Bibliometrics = Field(default_factory=Bibliometrics)
    aims_and_scope: AimsAndScope
    editorial_preferences: EditorialPreferences
    structural_requirements: StructuralRequirements = Field(default_factory=StructuralRequirements)
    review_rubric: List[RubricCriterion] = Field(default_factory=list)
    decision_calibration: DecisionCalibration
    reviewer_archetypes: List[ReviewerArchetype] = Field(default_factory=list)
    foundational_literature: List[LiteratureReference] = Field(default_factory=list)
    recent_literature_snapshot: List[LiteratureReference] = Field(default_factory=list)
    editorial_statements: List[LiteratureReference] = Field(default_factory=list)
    profile_version: str = "1.0"
    last_updated_utc: str = ""


class StagedFile(CompatModel):
    role: str
    staged_filename: str
    staged_path: str
    sha256: str
    size_bytes: int
    pages: Optional[int] = None
    original_filename: str = ""


class SubmissionPackage(CompatModel):
    """Strictly blind submission bundle containing ONLY author-submitted artifacts."""

    submission_id: str
    intake_dir: str
    staged_files: List[StagedFile] = Field(default_factory=list)
    manuscript_pdf_path: str
    manuscript_sha256: str
    manuscript_pages: int
    manuscript_text: str
    manuscript_truncated: bool = False
    manuscript_text_path: str = ""
    supplement_pdf_path: Optional[str] = None
    supplement_pages: int = 0
    supplement_text: str = ""
    highlights_text: str = ""
    cover_letter_text: str = ""
    response_letter_text: str = ""
    prior_decision_text: str = ""
    external_reviews: List[Dict[str, str]] = Field(default_factory=list)
    inferred_title: str = ""
    inferred_abstract: str = ""
    detected_headings: List[str] = Field(default_factory=list)
    extracted_dois: List[str] = Field(default_factory=list)
    reference_lines: List[str] = Field(default_factory=list)

    def to_blind_manifest(self) -> Dict[str, Any]:
        """Return audit metadata without leaking full text or local source paths."""
        return {
            "submission_id": self.submission_id,
            "manuscript_sha256": self.manuscript_sha256,
            "manuscript_pages": self.manuscript_pages,
            "manuscript_chars": len(self.manuscript_text),
            "manuscript_truncated": self.manuscript_truncated,
            "supplement_pages": self.supplement_pages,
            "has_highlights_file": bool(self.highlights_text),
            "has_cover_letter": bool(self.cover_letter_text),
            "has_response_letter": bool(self.response_letter_text),
            "has_prior_decision": bool(self.prior_decision_text),
            "external_review_count": len(self.external_reviews),
            "inferred_title": self.inferred_title,
            "detected_heading_count": len(self.detected_headings),
            "extracted_doi_count": len(self.extracted_dois),
            "reference_line_count": len(self.reference_lines),
            "staged_files": [
                {
                    "role": sf.role,
                    "staged_filename": sf.staged_filename,
                    "sha256": sf.sha256,
                    "size_bytes": sf.size_bytes,
                    "pages": sf.pages,
                }
                for sf in self.staged_files
            ],
        }


class ScreeningIssue(CompatModel):
    severity: Literal["error", "warning", "info"]
    category: str
    message: str
    evidence: str = ""


class ScreeningReport(CompatModel):
    journal_slug: str
    submission_id: str
    manuscript_pages: int
    metrics: Dict[str, Any] = Field(default_factory=dict)
    section_presence: Dict[str, bool] = Field(default_factory=dict)
    issues: List[ScreeningIssue] = Field(default_factory=list)

    def issue_counts(self) -> Dict[str, int]:
        return {
            "error": sum(1 for i in self.issues if i.severity == "error"),
            "warning": sum(1 for i in self.issues if i.severity == "warning"),
            "info": sum(1 for i in self.issues if i.severity == "info"),
        }


class ReferenceCheckItem(CompatModel):
    doi: str
    status: Literal["verified", "not_found", "error"]
    title: str = ""
    year: Optional[int] = None
    venue: str = ""
    source: str = ""


class CommunityLiteratureBrief(CompatModel):
    journal_slug: str
    journal_name: str
    openalex_source_id: str = ""
    queries_run: List[str] = Field(default_factory=list)
    in_journal_matches: List[LiteratureReference] = Field(default_factory=list)
    broader_field_matches: List[LiteratureReference] = Field(default_factory=list)
    reference_checks: List[ReferenceCheckItem] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    retrieved_utc: str = ""
