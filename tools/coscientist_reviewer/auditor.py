"""Deterministic local pre-flight manuscript auditor and Pass-1 triage parser."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .config import ReviewConfig
from .manuscript import ManuscriptBundle


@dataclass
class AuditIssue:
    severity: str  # "error" | "warning" | "info"
    category: str
    message: str
    location: str = ""


@dataclass
class LocalAuditReport:
    paper_id: str
    tex_checked: bool
    bib_checked: bool
    issues: list[AuditIssue] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "paper_id": self.paper_id,
            "tex_checked": self.tex_checked,
            "bib_checked": self.bib_checked,
            "issue_counts": {
                "error": sum(1 for i in self.issues if i.severity == "error"),
                "warning": sum(1 for i in self.issues if i.severity == "warning"),
                "info": sum(1 for i in self.issues if i.severity == "info"),
            },
            "metrics": self.metrics,
            "issues": [asdict(i) for i in self.issues],
        }


def _strip_latex_for_len(s: str) -> str:
    s = re.sub(r"\\texttt\{([^}]+)\}", r"\1", s)
    s = re.sub(r"\\textit\{([^}]+)\}", r"\1", s)
    s = re.sub(r"\\textbf\{([^}]+)\}", r"\1", s)
    s = s.replace("--", "–").replace("~", " ").replace(r"\%", "%")
    return re.sub(r"\s+", " ", s).strip()


def run_local_audit(cfg: ReviewConfig, bundle: ManuscriptBundle) -> LocalAuditReport:
    """Run fast, deterministic checks on LaTeX, BibTeX, Highlights, and style hygiene."""
    report = LocalAuditReport(
        paper_id=cfg.paper_id,
        tex_checked=bool(bundle.tex_path),
        bib_checked=bool(bundle.bib_keys),
    )

    # 1. Highlights length & count check (Elsevier Climate Services: 3-5 bullets, <=85 chars)
    if bundle.highlights:
        n_hl = len(bundle.highlights)
        if n_hl < cfg.audit_rules.min_highlights or n_hl > cfg.audit_rules.max_highlights:
            report.issues.append(
                AuditIssue(
                    severity="warning",
                    category="highlights",
                    message=(
                        f"Found {n_hl} highlights; expected "
                        f"{cfg.audit_rules.min_highlights}-{cfg.audit_rules.max_highlights}."
                    ),
                    location="highlights",
                )
            )
        hl_lengths: list[int] = []
        for idx, raw_hl in enumerate(bundle.highlights, start=1):
            clean_hl = _strip_latex_for_len(raw_hl)
            hl_lengths.append(len(clean_hl))
            if len(clean_hl) > cfg.audit_rules.max_highlight_chars:
                report.issues.append(
                    AuditIssue(
                        severity="warning",
                        category="highlights",
                        message=(
                            f"Highlight #{idx} is {len(clean_hl)} chars "
                            f"(limit {cfg.audit_rules.max_highlight_chars}): '{clean_hl}'"
                        ),
                        location=f"highlight #{idx}",
                    )
                )
        report.metrics["highlight_char_lengths"] = hl_lengths

    # 2. BibTeX cross-check
    if bundle.cited_keys and bundle.bib_keys:
        bib_set = set(bundle.bib_keys)
        cited_set = set(bundle.cited_keys)
        missing_bib = sorted(cited_set - bib_set)
        unused_bib = sorted(bib_set - cited_set)
        report.metrics["cited_key_count"] = len(cited_set)
        report.metrics["bib_entry_count"] = len(bib_set)
        report.metrics["unused_bib_keys"] = unused_bib
        for key in missing_bib:
            report.issues.append(
                AuditIssue(
                    severity="error",
                    category="citations",
                    message=f"Cited key '{key}' is missing from references.bib.",
                    location="references.bib",
                )
            )
        if unused_bib:
            report.issues.append(
                AuditIssue(
                    severity="info",
                    category="citations",
                    message=f"{len(unused_bib)} unused BibTeX entry/entries: {', '.join(unused_bib[:10])}",
                    location="references.bib",
                )
            )

    # 3. Line-by-line LaTeX hygiene scan
    if bundle.tex_path:
        tex_path = Path(bundle.tex_path)
        lines = tex_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        full_tex = "\n".join(lines)

        # Unresolved \ref{} check
        labels = set(re.findall(r"\\label\{([^}]+)\}", full_tex))
        refs = set(re.findall(r"\\(?:eq)?ref\{([^}]+)\}", full_tex))
        for missing_ref in sorted(refs - labels):
            report.issues.append(
                AuditIssue(
                    severity="error",
                    category="crossref",
                    message=f"LaTeX reference '\\ref{{{missing_ref}}}' has no matching \\label.",
                    location=tex_path.name,
                )
            )

        # Forbidden internal project codes (ignoring comments)
        for lineno, line in enumerate(lines, start=1):
            code_part = line.split("%", 1)[0]
            if not code_part.strip():
                continue
            for term in cfg.audit_rules.forbidden_terms:
                if re.search(rf"\b{re.escape(term)}\b", code_part, flags=re.IGNORECASE):
                    report.issues.append(
                        AuditIssue(
                            severity="error",
                            category="internal_jargon",
                            message=f"Forbidden internal term '{term}' found in manuscript text.",
                            location=f"{tex_path.name}:L{lineno}",
                        )
                    )

            # Placeholders (e.g. unfilled AI disclosure bracket or TODO)
            for pat, desc in [
                (r"\[specify [^\]]+\]", "Unfilled bracket placeholder"),
                (r"\b(?:TODO|FIXME|TBD|XXX)\b", "Draft marker"),
            ]:
                m = re.search(pat, code_part, flags=re.IGNORECASE)
                if m:
                    report.issues.append(
                        AuditIssue(
                            severity="warning",
                            category="placeholder",
                            message=f"{desc}: '{m.group(0)}'",
                            location=f"{tex_path.name}:L{lineno}",
                        )
                    )

            # Revision scar-tissue & leaked review-ID check (Fresh-Reader hygiene)
            for pat, desc in [
                (r"\bC[1-9]\b|\bC1[0-5]\b|C\d+/C\d+", "Leaked internal critique ID"),
                (r"\b(?:Pass\s+[123]|Co-Scientist|previous draft|earlier draft|in v[1-5])\b", "Meta-revision phrasing"),
                (r"\b[A-Z][A-Za-z0-9]+_[A-Za-z0-9_]+\b", "Code-style underscore identifier in text"),
            ]:
                if re.search(r"\\label\{|\\ref\{|\\cite|\\includegraphics|\\bibliography", code_part):
                    continue
                m = re.search(pat, code_part)
                if m:
                    report.issues.append(
                        AuditIssue(
                            severity="warning",
                            category="scar_tissue",
                            message=f"{desc}: '{m.group(0)}' (clean before submission).",
                            location=f"{tex_path.name}:L{lineno}",
                        )
                    )

        # Defensive "X is not Y" LLM cadence density check
        neg_patterns = re.findall(
            r"\b(?:is not a|is not the|does not score|is not intended to|does not replace)\b",
            full_tex,
            flags=re.IGNORECASE,
        )
        report.metrics["defensive_negation_count"] = len(neg_patterns)
        if len(neg_patterns) >= 6:
            report.issues.append(
                AuditIssue(
                    severity="warning",
                    category="prose_style",
                    message=(
                        f"High count ({len(neg_patterns)}) of defensive negation phrases "
                        "('is not a...', 'does not score...'); inspect for robotic LLM cadence."
                    ),
                    location=tex_path.name,
                )
            )

    if bundle.pdf_truncated:
        report.issues.append(
            AuditIssue(
                severity="info",
                category="pdf_extract",
                message=(
                    f"Extracted PDF text hit max_pdf_chars ({cfg.manuscript.max_pdf_chars}); "
                    "increase manuscript.max_pdf_chars in config if needed."
                ),
                location=Path(bundle.pdf_path).name,
            )
        )

    return report


def extract_triage_json_from_markdown(markdown_text: str) -> list[dict[str, Any]]:
    """Extract the fenced JSON triage list from a Pass 1 review report."""
    blocks = re.findall(r"```json\s*(.*?)\s*```", markdown_text, flags=re.DOTALL | re.IGNORECASE)
    for block in reversed(blocks):
        try:
            parsed = json.loads(block)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
            return parsed
        if isinstance(parsed, dict) and isinstance(parsed.get("critiques"), list):
            return parsed["critiques"]
    return []


def write_triage_files(
    output_dir: Path,
    triage_items: list[dict[str, Any]],
) -> tuple[Path, Path]:
    """Write triage.json and update README.md triage table cleanly."""
    output_dir.mkdir(parents=True, exist_ok=True)
    normalized: list[dict[str, Any]] = []
    for idx, item in enumerate(triage_items, start=1):
        normalized.append(
            {
                "id": item.get("id", f"C{idx}"),
                "title": item.get("title", ""),
                "severity": item.get("severity", "Major"),
                "classification": item.get("classification", ""),
                "suggested_destination": item.get("suggested_destination", "Main-Text"),
                "location": item.get("location", ""),
                "summary": item.get("summary", item.get("title", "")),
                "recommended_action": item.get("recommended_action", ""),
                "triage": item.get("triage", "pending"),
                "notes": item.get("notes", ""),
                "status": item.get("status", "pending"),
            }
        )

    triage_json_path = output_dir / "triage.json"
    triage_json_path.write_text(json.dumps(normalized, indent=2) + "\n", encoding="utf-8")

    rows = [
        "| ID | Severity | Dest. | Co-Scientist Critique Summary | Section / Fig / Table | "
        "Triage (`Fix-Silent` / `Main-Text` / `Supplement-SI` / `Drop`) | Action / Notes | Status |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for it in normalized:
        summary = str(it["title"] or it["summary"]).replace("|", "/")[:100]
        loc = str(it["location"]).replace("|", "/")[:42]
        dest = str(it.get("suggested_destination", "Main-Text")).replace("|", "/")[:16]
        action = str(it["notes"] or it["recommended_action"]).replace("|", "/")[:85]
        rows.append(
            f"| {it['id']} | {it['severity']} | `{dest}` | {summary} | {loc} | "
            f"`{it['triage']}` | {action} | `{it['status']}` |"
        )

    readme_path = output_dir / "README.md"
    readme_text = (
        "# AI Co-Scientist Review Archive & Triage Log\n\n"
        "Review outputs generated by `tools.coscientist_reviewer` or exported manually:\n\n"
        "- `pass1_critique.md` — Pass 1 Adversarial Peer Review & Vulnerability Tournament\n"
        "- `triage.json` — Structured Pass 1 critiques (edit `triage` to `Fix-Silent`, `Main-Text`, `Supplement-SI`, or `Drop` before Pass 2)\n"
        "- `pass2_revision_plan.md` — Pass 2 Scientist-in-the-Loop Revision & Main-Text vs. SI Plan\n"
        "- `pass3_rereview.md` — Optional Pass 3 Pre-Submission & Fresh-Reader De-Scar Re-Review\n\n"
        "---\n\n"
        "## Pass 1 Critique Triage Sheet\n\n"
        + "\n".join(rows)
        + "\n"
    )
    readme_path.write_text(readme_text, encoding="utf-8")
    return triage_json_path, readme_path


def append_review_history(
    output_dir: Path,
    event: str,
    details: str,
    files_written: list[str],
    timestamp_utc: str | None = None,
) -> Path:
    """Append a structured audit-trail entry to co_scientist_review/REVIEW_HISTORY.md."""
    from datetime import datetime, timezone

    output_dir.mkdir(parents=True, exist_ok=True)
    ts = timestamp_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    hist_path = output_dir / "REVIEW_HISTORY.md"
    if not hist_path.is_file():
        hist_path.write_text(
            "# Co-Scientist Review History Log\n\n"
            "Automatically updated on every `audit`, `run`, `ingest`, or Antigravity workflow pass.\n\n"
            "| Timestamp (UTC) | Event | Details | Saved Files |\n"
            "|---|---|---|---|\n",
            encoding="utf-8",
        )
    files_cell = ", ".join(f"`{f}`" for f in files_written)
    clean_details = details.replace("|", "/").replace("\n", " ").strip()
    line = f"| `{ts}` | `{event}` | {clean_details} | {files_cell} |\n"
    with hist_path.open("a", encoding="utf-8") as fh:
        fh.write(line)
    return hist_path
