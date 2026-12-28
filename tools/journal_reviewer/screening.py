"""Deterministic Managing-Editor technical & journal-compliance screening (100% paper-agnostic)."""

from __future__ import annotations

import re
from typing import Any

from .models import JournalProfile, ScreeningIssue, ScreeningReport, SubmissionPackage

LLM_HYPE_WORDS = (
    "unlocks",
    "delve",
    "tapestry",
    "paramount",
    "pivotal",
    "breakthrough",
    "seamless",
    "game-changer",
    "proves decisively",
    "catastrophic",
    "underscore",
    "underscores",
    "taken together",
    "high-leverage",
)

COMMON_NON_ACRONYMS = {
    "II",
    "III",
    "IV",
    "VI",
    "VII",
    "VIII",
    "IX",
    "XI",
    "XII",
    "DOI",
    "URL",
    "PDF",
    "USA",
    "UK",
    "EU",
    "UN",
    "UTC",
    "AM",
    "PM",
    "FIG",
    "TAB",
    "EQ",
    "SEC",
    "ET",
    "AL",
    "NO",
    "ID",
}


def _strip_references(pdf_text: str) -> str:
    """Return body text prior to References section for prose metrics."""
    m = re.search(r"(?:^|\n)\s*(?:\d+\.?\s+)?References\s*(?:\n|$)", pdf_text, flags=re.IGNORECASE)
    body = pdf_text[: m.start()] if m else pdf_text
    body = re.sub(r"--- \[Page \d+\] ---", " ", body)
    body = re.sub(r"-\s*\n\s*", "", body)
    return body


def _parse_highlights_bullets(pkg: SubmissionPackage) -> list[str]:
    """Parse Highlights bullets from dedicated highlights file or embedded PDF section."""
    src = pkg.highlights_text.strip()
    if not src:
        m = re.search(
            r"(?:^|\n)\s*Highlights\s*\n(.*?)(?=\n\s*(?:Abstract|Keywords|Practical\s+Implications|1\.?\s+Introduction|--- \[Page 3\]))",
            pkg.manuscript_text[:10000],
            flags=re.DOTALL | re.IGNORECASE,
        )
        if m:
            src = re.sub(r"--- \[Page \d+\] ---", "\n", m.group(1)).strip()
    if not src:
        return []

    bullets: list[str] = []
    for raw_ln in src.splitlines():
        ln = raw_ln.strip()
        if not ln or ln.lower().startswith("highlights"):
            continue
        cleaned = re.sub(r"^(?:[-•*▪●◦]|\d+[.)])\s*", "", ln).strip()
        if len(cleaned) >= 10:
            bullets.append(cleaned)
    return bullets


def _check_section_present(section_name: str, headings_lower: list[str], full_text_lower: str) -> bool:
    """Check whether a required/recommended journal section appears in headings or text."""
    aliases: dict[str, tuple[str, ...]] = {
        "abstract": ("abstract",),
        "practical implications": ("practical implications", "practical implication"),
        "highlights": ("highlights",),
        "introduction": ("introduction",),
        "methods": ("methods", "data and methods", "methodology", "materials and methods"),
        "results": ("results", "findings"),
        "discussion": ("discussion", "results and discussion"),
        "conclusions": ("conclusions", "conclusion", "concluding remarks"),
        "data availability": (
            "data availability",
            "data and code availability",
            "code availability",
            "data statement",
            "open research",
        ),
        "competing interests": (
            "declaration of competing interest",
            "competing interests",
            "conflict of interest",
            "conflicts of interest",
        ),
        "ai disclosure": (
            "declaration of generative ai",
            "generative ai",
            "ai-assisted technologies",
            "use of ai",
        ),
        "references": ("references", "bibliography"),
    }
    key = section_name.strip().lower()
    targets = aliases.get(key, (key,))
    for t in targets:
        if any(t in h for h in headings_lower):
            return True
        if re.search(rf"(?:^|\n)\s*(?:\d+\.?\s+)?{re.escape(t)}\b", full_text_lower):
            return True
    return False


def run_editorial_screening(
    profile: JournalProfile,
    pkg: SubmissionPackage,
) -> ScreeningReport:
    """Run deterministic Managing-Editor technical & complexity checks against the JournalProfile."""
    req = profile.structural_requirements
    issues: list[ScreeningIssue] = []
    metrics: dict[str, Any] = {}

    headings_lower = [h.lower() for h in pkg.detected_headings]
    full_lower = pkg.manuscript_text.lower()

    # 1. Required & recommended section check
    section_presence: dict[str, bool] = {}
    for sec in req.required_sections:
        present = _check_section_present(sec, headings_lower, full_lower)
        if sec.lower() == "highlights" and pkg.highlights_text.strip():
            present = True
        section_presence[sec] = present
        if not present:
            sev = "warning" if sec.lower() in {"highlights", "ai disclosure"} else "error"
            issues.append(
                ScreeningIssue(
                    severity=sev,
                    category="journal_structure",
                    message=(
                        f"Required *{profile.name}* section '{sec}' was not detected "
                        "in the submitted PDF (check if supplied as a separate file)."
                    ),
                    evidence=f"Detected headings sample: {', '.join(pkg.detected_headings[:10])}",
                )
            )
    for sec in req.recommended_sections:
        if sec not in section_presence:
            section_presence[sec] = _check_section_present(sec, headings_lower, full_lower)

    # 2. Abstract length check
    abs_words = len(re.findall(r"\b\w+(?:[-']\w+)*\b", pkg.inferred_abstract))
    metrics["abstract_word_count"] = abs_words
    lo_abs, hi_abs = req.abstract_word_range
    if abs_words == 0:
        issues.append(
            ScreeningIssue(
                severity="warning",
                category="abstract",
                message="Could not automatically isolate the Abstract block from PDF pages 1–2.",
            )
        )
    elif abs_words > hi_abs + 25:
        issues.append(
            ScreeningIssue(
                severity="warning",
                category="abstract",
                message=(
                    f"Abstract appears long (~{abs_words} words vs. *{profile.name}* norm "
                    f"{lo_abs}–{hi_abs} words)."
                ),
            )
        )
    elif abs_words < max(80, lo_abs - 50):
        issues.append(
            ScreeningIssue(
                severity="info",
                category="abstract",
                message=(
                    f"Abstract appears brief (~{abs_words} words vs. *{profile.name}* norm "
                    f"{lo_abs}–{hi_abs} words)."
                ),
            )
        )

    # 3. Highlights check (when required or provided)
    highlights = _parse_highlights_bullets(pkg)
    metrics["highlights_count"] = len(highlights)
    if highlights:
        hl_lens = [len(h) for h in highlights]
        metrics["highlight_char_lengths"] = hl_lens
        if len(highlights) < req.min_highlights or len(highlights) > req.max_highlights:
            issues.append(
                ScreeningIssue(
                    severity="warning",
                    category="highlights",
                    message=(
                        f"Found {len(highlights)} Highlights bullets; *{profile.name}* expects "
                        f"{req.min_highlights}–{req.max_highlights}."
                    ),
                )
            )
        for idx, h in enumerate(highlights, start=1):
            if len(h) > req.max_highlight_chars:
                issues.append(
                    ScreeningIssue(
                        severity="warning",
                        category="highlights",
                        message=(
                            f"Highlight #{idx} is {len(h)} chars (limit {req.max_highlight_chars}): '{h}'"
                        ),
                    )
                )
    elif req.requires_highlights:
        issues.append(
            ScreeningIssue(
                severity="info",
                category="highlights",
                message=(
                    f"*{profile.name}* requires separate Highlights ({req.min_highlights}–{req.max_highlights} "
                    f"bullets, ≤{req.max_highlight_chars} chars each); none detected in PDF or --highlights."
                ),
            )
        )

    # 4. Readability, Complexity & Hygiene Indicators (body text before References)
    body = _strip_references(pkg.manuscript_text)
    words = re.findall(r"\b[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*\b", body)
    word_count = len(words)
    metrics["body_word_count_approx"] = word_count
    metrics["reference_count_approx"] = len(pkg.reference_lines)
    metrics["extracted_doi_count"] = len(pkg.extracted_dois)

    # Sentence length estimate
    raw_sents = re.split(r"(?<=[.!?])\s+(?=[A-Z])", re.sub(r"\s+", " ", body))
    prose_sents = [s for s in raw_sents if 5 <= len(s.split()) <= 120]
    if prose_sents:
        sent_lens = [len(s.split()) for s in prose_sents]
        avg_sent = round(sum(sent_lens) / len(sent_lens), 1)
        pct_long = round(100.0 * sum(1 for n in sent_lens if n >= 35) / len(sent_lens), 1)
        metrics["avg_sentence_words_approx"] = avg_sent
        metrics["long_sentences_ge35_pct"] = pct_long
        if avg_sent > req.max_recommended_avg_sentence_words + 2.0:
            issues.append(
                ScreeningIssue(
                    severity="info",
                    category="readability",
                    message=(
                        f"Average sentence length is relatively high (~{avg_sent} words; "
                        f"{pct_long}% ≥35 words). Reviewers may note dense prose."
                    ),
                )
            )

    # Acronym density (unique ALL-CAPS tokens >=2 chars)
    acronyms = sorted(
        {
            tok
            for tok in re.findall(r"\b[A-Z]{2,}(?:-[A-Z0-9]{1,6})?\b", body)
            if tok not in COMMON_NON_ACRONYMS and not tok.isdigit()
        }
    )
    metrics["unique_allcaps_acronyms_count"] = len(acronyms)
    metrics["unique_allcaps_acronyms_sample"] = acronyms[:45]
    if len(acronyms) > req.max_recommended_acronyms:
        issues.append(
            ScreeningIssue(
                severity="warning",
                category="complexity",
                message=(
                    f"High acronym density detected ({len(acronyms)} unique ALL-CAPS codes in body "
                    f"vs. typical *{profile.name}* guidepost ≤{req.max_recommended_acronyms}). "
                    "May cause reader cognitive overload."
                ),
                evidence=", ".join(acronyms[:25]),
            )
        )

    # Numeric density per 1k words
    nums = re.findall(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?%?", body)
    nums_per_1k = round((len(nums) / max(word_count, 1)) * 1000.0, 1)
    metrics["numbers_per_1k_words_approx"] = nums_per_1k
    if nums_per_1k > req.max_recommended_numbers_per_1k:
        issues.append(
            ScreeningIssue(
                severity="info",
                category="complexity",
                message=(
                    f"High numeric density in manuscript body (~{nums_per_1k} numbers/1k words; "
                    f"guidepost ≤{req.max_recommended_numbers_per_1k:.0f}). Check if tables/SI "
                    "can carry secondary scorecards."
                ),
            )
        )

    # Em-dashes & LLM hype rhetoric check
    em_dashes = len(re.findall(r"—|---", body))
    metrics["em_dash_count"] = em_dashes
    hype_hits: list[str] = []
    body_lower = body.lower()
    for hw in LLM_HYPE_WORDS:
        cnt = len(re.findall(rf"\b{re.escape(hw)}\b", body_lower))
        if cnt:
            hype_hits.append(f"{hw}({cnt})")
    metrics["rhetorical_hype_hits"] = hype_hits

    # Draft placeholders & leaked internal revision/code markers
    placeholder_hits = re.findall(r"\b(?:TODO|FIXME|TBD|XXX)\b|\[specify [^\]]+\]", body, flags=re.I)
    if placeholder_hits:
        issues.append(
            ScreeningIssue(
                severity="error",
                category="draft_hygiene",
                message=f"Unfilled draft placeholder(s) found in PDF: {', '.join(placeholder_hits[:8])}",
            )
        )

    scar_hits: list[str] = []
    for pat, label in (
        (r"\bC[1-9]\b|\bC1[0-5]\b", "possible critique ID"),
        (r"\b(?:previous draft|earlier draft|in v[1-9]|Pass [123])\b", "meta-draft reference"),
        (r"\b[A-Z][A-Za-z0-9]+_[A-Za-z0-9_]+\b", "code-style underscore token"),
    ):
        found = sorted(set(re.findall(pat, body)))
        if found:
            scar_hits.extend(f"{label}:{f}" for f in found[:5])
    metrics["hygiene_flags"] = scar_hits
    if scar_hits:
        issues.append(
            ScreeningIssue(
                severity="warning",
                category="draft_hygiene",
                message=f"Potential internal/code artifacts in text: {', '.join(scar_hits[:8])}",
            )
        )

    if pkg.manuscript_truncated:
        issues.append(
            ScreeningIssue(
                severity="info",
                category="intake",
                message="Extracted PDF text reached max_pdf_chars limit; review full PDF directly.",
            )
        )

    return ScreeningReport(
        journal_slug=profile.slug,
        submission_id=pkg.submission_id,
        manuscript_pages=pkg.manuscript_pages,
        metrics=metrics,
        section_presence=section_presence,
        issues=issues,
    )
