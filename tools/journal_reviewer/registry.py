"""Discovery, loading, and prompt rendering for modular Journal Profiles."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .models import JournalProfile

PACKAGE_JOURNALS_DIR = Path(__file__).resolve().parent / "journals"
GLOBAL_SKILL_JOURNALS_DIR = (
    Path.home() / ".gemini" / "config" / "skills" / "journal-peer-reviewer" / "journals"
)


def journal_search_dirs(extra_dir: str | Path | None = None) -> list[Path]:
    """Return ordered list of directories searched for journal profiles."""
    dirs: list[Path] = []
    if extra_dir:
        dirs.append(Path(extra_dir).expanduser().resolve())
    env_dir = os.environ.get("JOURNAL_REVIEWER_PROFILES_DIR", "").strip()
    if env_dir:
        dirs.append(Path(env_dir).expanduser().resolve())
    dirs.append(PACKAGE_JOURNALS_DIR)
    if GLOBAL_SKILL_JOURNALS_DIR not in dirs:
        dirs.append(GLOBAL_SKILL_JOURNALS_DIR)
    return dirs


def list_journal_profiles(extra_dir: str | Path | None = None) -> list[tuple[JournalProfile, Path]]:
    """List all valid JournalProfiles across search paths (deduplicated by slug)."""
    seen: set[str] = set()
    found: list[tuple[JournalProfile, Path]] = []
    for base in journal_search_dirs(extra_dir):
        if not base.is_dir():
            continue
        for child in sorted(base.iterdir()):
            prof_file = child / "profile.json"
            if not prof_file.is_file():
                continue
            try:
                raw = json.loads(prof_file.read_text(encoding="utf-8"))
                profile = JournalProfile.model_validate(raw)
            except Exception:
                continue
            if profile.slug not in seen:
                seen.add(profile.slug)
                found.append((profile, child))
    return found


def load_journal_profile(
    journal_ref: str,
    extra_dir: str | Path | None = None,
) -> tuple[JournalProfile, Path, str]:
    """Load a JournalProfile by slug, directory path, or direct profile.json path.

    Returns (profile, profile_dir, editorial_charter_markdown).
    """
    ref_path = Path(journal_ref).expanduser()
    if ref_path.is_file() and ref_path.name.endswith(".json"):
        profile_dir = ref_path.parent.resolve()
        profile = JournalProfile.model_validate(json.loads(ref_path.read_text(encoding="utf-8")))
        charter_path = profile_dir / "EDITORIAL_CHARTER.md"
        charter = charter_path.read_text(encoding="utf-8") if charter_path.is_file() else ""
        return profile, profile_dir, charter

    if ref_path.is_dir() and (ref_path / "profile.json").is_file():
        profile_dir = ref_path.resolve()
        profile = JournalProfile.model_validate(
            json.loads((profile_dir / "profile.json").read_text(encoding="utf-8"))
        )
        charter_path = profile_dir / "EDITORIAL_CHARTER.md"
        charter = charter_path.read_text(encoding="utf-8") if charter_path.is_file() else ""
        return profile, profile_dir, charter

    norm = journal_ref.strip().lower().replace("-", "_").replace(" ", "_")
    for base in journal_search_dirs(extra_dir):
        cand = base / norm / "profile.json"
        if cand.is_file():
            profile_dir = cand.parent.resolve()
            profile = JournalProfile.model_validate(json.loads(cand.read_text(encoding="utf-8")))
            charter_path = profile_dir / "EDITORIAL_CHARTER.md"
            charter = charter_path.read_text(encoding="utf-8") if charter_path.is_file() else ""
            return profile, profile_dir, charter

    # Fallback: match by display name or short_name
    for profile, profile_dir in list_journal_profiles(extra_dir):
        if norm in {
            profile.slug.lower(),
            profile.name.lower().replace(" ", "_"),
            profile.short_name.lower().replace(" ", "_"),
        }:
            charter_path = profile_dir / "EDITORIAL_CHARTER.md"
            charter = charter_path.read_text(encoding="utf-8") if charter_path.is_file() else ""
            return profile, profile_dir, charter

    available = [p.slug for p, _ in list_journal_profiles(extra_dir)]
    raise FileNotFoundError(
        f"Journal profile '{journal_ref}' not found. Available profiles: {available}. "
        "Use `python3 -m tools.journal_reviewer onboard --name ... --issn ...` to add a new journal."
    )


def format_journal_profile_for_prompt(
    profile: JournalProfile,
    charter_md: str = "",
    include_literature_snapshot: bool = True,
) -> str:
    """Render a concise, authoritative journal briefing block for reviewer/editor prompts."""
    req = profile.structural_requirements
    bib = profile.bibliometrics

    def _bullets(items: list[str]) -> str:
        return "\n".join(f"- {x}" for x in items) if items else "- (None listed)"

    rubric_lines = [
        f"- **{r.name}** (weight {int(round(r.weight * 100))}%): {r.description}\n"
        f"  - Score 5: {r.score_5_anchor}\n"
        f"  - Score 3: {r.score_3_anchor}\n"
        f"  - Score 1: {r.score_1_anchor}"
        for r in profile.review_rubric
    ]

    archetype_lines = [
        f"- **{a.id} — {a.title}**: {a.expertise} | Lens: {a.primary_lens}"
        for a in profile.reviewer_archetypes
    ]

    parts = [
        f"## Journal Affiliation Profile: *{profile.name}* ({profile.publisher})",
        f"- **ISSN:** {', '.join(profile.issn) or profile.issn_l or 'N/A'} | "
        f"**Open Access:** {'Yes' if profile.is_open_access else 'No/Hybrid'} | "
        f"**Peer-Review Model:** {req.review_model}",
    ]
    if bib.works_count:
        parts.append(
            f"- **OpenAlex Corpus Stats:** {bib.works_count:,} works, "
            f"{bib.cited_by_count or 0:,} citations, "
            f"2-yr mean citedness={bib.two_year_mean_citedness or 'N/A'}, "
            f"h-index={bib.h_index or 'N/A'}"
        )
        if bib.top_topics:
            top_t = ", ".join(f"{t.get('name')} ({t.get('count')})" for t in bib.top_topics[:8])
            parts.append(f"- **Empirical Top Community Topics:** {top_t}")

    parts.extend(
        [
            "",
            "### Aims & Scope",
            profile.aims_and_scope.mission,
            "",
            "**Core Objectives:**",
            _bullets(profile.aims_and_scope.core_objectives),
            "",
            "**Target Audience:**",
            _bullets(profile.aims_and_scope.target_audience),
            "",
            "**In-Scope Themes:**",
            _bullets(profile.aims_and_scope.in_scope_themes),
            "",
            "**Out-of-Scope & Common Desk-Rejection Triggers:**",
            _bullets(profile.aims_and_scope.out_of_scope_and_desk_reject_triggers),
            "",
            "### Editorial Preferences & Norms",
            "**What Editors & Senior Reviewers Reward:**",
            _bullets(profile.editorial_preferences.what_editors_reward),
            "",
            "**Common Weaknesses & Pitfalls in Submissions:**",
            _bullets(profile.editorial_preferences.common_weaknesses_and_pitfalls),
            "",
            f"**Main Text vs. Supplementary Information Philosophy:** "
            f"{profile.editorial_preferences.main_text_vs_si_philosophy}",
            "",
            "**Structural & Policy Requirements:**",
            f"- Article Types: {', '.join(req.article_types) or 'Research Article, Review, Short Communication'}",
            f"- Abstract length norm: {req.abstract_word_range[0]}–{req.abstract_word_range[1]} words",
            f"- Required sections: {', '.join(req.required_sections) or 'Standard IMRaD'}",
            f"- Highlights required: {req.requires_highlights} "
            f"({req.min_highlights}–{req.max_highlights} bullets, ≤{req.max_highlight_chars} chars each)"
            if req.requires_highlights
            else "- Highlights required: Optional/No",
            f"- Complexity/clarity guideposts: ≤{req.max_recommended_acronyms} unique ALL-CAPS acronyms in main prose; "
            f"≤{req.max_recommended_numbers_per_1k:.0f} prose numbers per 1k words; "
            f"average sentence length ≤{req.max_recommended_avg_sentence_words:.0f} words.",
            f"- Data/Code Policy: {req.data_code_policy}",
            f"- AI Disclosure Policy: {req.ai_disclosure_policy}",
            "",
            "### Evaluation Rubric (1–5 Scale)",
            "\n".join(rubric_lines) if rubric_lines else "- Standard scientific peer review rubric.",
            "",
            "### Editorial Decision Calibration",
            f"- **Accept:** {profile.decision_calibration.accept}",
            f"- **Minor Revision:** {profile.decision_calibration.minor_revision}",
            f"- **Major Revision:** {profile.decision_calibration.major_revision}",
            f"- **Reject & Resubmit:** {profile.decision_calibration.reject_and_resubmit}",
            f"- **Reject:** {profile.decision_calibration.reject}",
            "",
            "### Specialist Reviewer Archetype Pool",
            "\n".join(archetype_lines) if archetype_lines else "- General domain & methodology reviewers.",
        ]
    )

    if include_literature_snapshot:
        if profile.editorial_statements:
            parts.append("")
            parts.append("### Representative Journal Editorials")
            for ref in profile.editorial_statements[:6]:
                au = ", ".join(ref.authors[:3]) if ref.authors else "Editorial"
                parts.append(f"- ({ref.year}) {au}: *{ref.title}* [{ref.doi or ref.url}]")
        if profile.foundational_literature:
            parts.append("")
            parts.append("### Canonical High-Impact Community Papers in This Journal")
            for ref in profile.foundational_literature[:10]:
                au = ", ".join(ref.authors[:3]) if ref.authors else "Unknown"
                cites = f", cites={ref.cited_by_count}" if ref.cited_by_count is not None else ""
                parts.append(f"- ({ref.year}{cites}) {au}: *{ref.title}* [{ref.doi or ref.url}]")
        if profile.recent_literature_snapshot:
            parts.append("")
            parts.append("### Recent Published Articles Snapshot (Current Journal Discourse)")
            for ref in profile.recent_literature_snapshot[:8]:
                au = ", ".join(ref.authors[:2]) if ref.authors else "Unknown"
                parts.append(f"- ({ref.year}) {au}: *{ref.title}* [{ref.doi or ref.url}]")

    if charter_md.strip():
        parts.extend(["", "### Editorial Charter Notes", charter_md.strip()[:2500]])

    return "\n".join(parts).strip()


def load_dotenv_safe(extra_paths: list[Path] | None = None) -> dict[str, bool]:
    """Safely load KEY=VALUE pairs from ~/.env (and optional paths) without printing secrets."""
    paths = [Path.home() / ".env"]
    if extra_paths:
        paths.extend(extra_paths)
    loaded: dict[str, bool] = {}
    for p in paths:
        if not p.is_file():
            loaded[str(p)] = False
            continue
        for raw_line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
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
        loaded[str(p)] = True
    return loaded
