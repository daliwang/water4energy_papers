"""Strict blind submission intake & PDF extraction (zero prior knowledge of author repo)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from .models import StagedFile, SubmissionPackage

DOI_PATTERN = re.compile(r"\b(10\.\d{4,9}/[-._;()/:<>A-Za-z0-9]+)")


def strip_margin_line_numbers(pdf_text: str) -> str:
    """Strip monotonic margin line numbers added by LaTeX `lineno` (e.g., Elsevier review PDFs).

    Detects sequential trailing integers (e.g. `...text493`, `...doi:10.1016/...503`) that
    increment monotonically across the manuscript, removing only confirmed line-number runs
    while preserving ordinary prose numbers and years.
    """
    lines = pdf_text.splitlines()
    # Identify candidate trailing integers on non-empty, non-page-header lines
    candidates: list[tuple[int, int, str]] = []  # (line_idx, num, stripped_prefix)
    for idx, ln in enumerate(lines):
        s = ln.rstrip()
        if not s or s.startswith("--- [Page ") or s.isdigit():
            continue
        m = re.search(r"^(.*?)(\d{1,4})$", s)
        if m and m.group(1):
            num = int(m.group(2))
            if 1 <= num <= 5000:
                candidates.append((idx, num, m.group(1)))

    if len(candidates) < 25:
        return pdf_text

    # Find longest monotonically increasing +1/+2 margin sequence
    confirmed: set[int] = set()
    run: list[tuple[int, int]] = []
    for line_idx, num, _ in candidates:
        if not run:
            run = [(line_idx, num)]
        else:
            prev_line, prev_num = run[-1]
            # Margin line numbers advance by 1 (or small gap across blank/page lines)
            if 1 <= (num - prev_num) <= 5 and (line_idx - prev_line) <= 12:
                run.append((line_idx, num))
            else:
                if len(run) >= 8:
                    confirmed.update(li for li, _ in run)
                run = [(line_idx, num)]
    if len(run) >= 8:
        confirmed.update(li for li, _ in run)

    if len(confirmed) < 25:
        return pdf_text

    prefix_by_idx = {idx: pref.rstrip() for idx, _, pref in candidates}
    cleaned = [prefix_by_idx[i] if i in confirmed else ln for i, ln in enumerate(lines)]
    return "\n".join(cleaned)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_pdf_text(pdf_path: Path, max_chars: int = 180_000) -> tuple[str, int, bool]:
    """Extract clean page-indexed text from a PDF file."""
    reader = PdfReader(str(pdf_path))
    pages_out: list[str] = []
    total_chars = 0
    truncated = False

    for idx, page in enumerate(reader.pages, start=1):
        raw = page.extract_text() or ""
        chunk = f"\n--- [Page {idx}] ---\n{raw.strip()}\n"
        if total_chars + len(chunk) > max_chars:
            rem = max(0, max_chars - total_chars)
            if rem > 0:
                pages_out.append(chunk[:rem])
            truncated = True
            break
        pages_out.append(chunk)
        total_chars += len(chunk)

    return strip_margin_line_numbers("".join(pages_out).strip()), len(reader.pages), truncated


def read_text_or_pdf(path: Path, max_chars: int = 100_000) -> tuple[str, int | None]:
    """Read a submitted PDF, Markdown, or plain-text file."""
    if path.suffix.lower() == ".pdf":
        text, pages, _ = extract_pdf_text(path, max_chars=max_chars)
        return text, pages
    text = path.read_text(encoding="utf-8", errors="ignore")[:max_chars]
    return text.strip(), None


def _clean_doi(raw: str) -> str:
    doi = raw.strip().rstrip(".,;]}>\"'")
    # Strip trailing unmatched parenthesis only (preserve balanced ASCE DOIs like `111:2(157)`)
    while doi.endswith(")") and doi.count("(") < doi.count(")"):
        doi = doi[:-1]
    return doi.rstrip(".,;")


def extract_dois_from_text(text: str) -> list[str]:
    # Rejoin DOIs wrapped across lines (e.g., `doi:10.1016/j.cliser.2017.06.\n001.` or `10.1175/\n1520-...`)
    # Avoid joining across a terminal sentence period into the next bibliography author surname (`\nBarnston,`)
    rejoined = re.sub(
        r"(10\.\d{4,9}/[^\s]*?[\/\-:])\s*\n\s*([A-Za-z0-9<>()._\-:;]+)",
        r"\1\2",
        text,
    )
    rejoined = re.sub(
        r"(10\.\d{4,9}/[^\s]*?\.)\s*\n\s*([0-9][A-Za-z0-9.\-:;]*\.[ \t]*$|[0-9]{3,}[A-Za-z0-9.\-:;]*)",
        r"\1\2",
        rejoined,
        flags=re.MULTILINE,
    )
    seen: set[str] = set()
    ordered: list[str] = []
    for m in DOI_PATTERN.findall(rejoined):
        cleaned = _clean_doi(m)
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            ordered.append(cleaned)
    return ordered


def infer_title_and_abstract(pdf_text: str) -> tuple[str, str]:
    """Heuristically extract manuscript title and abstract from Page 1–2 PDF text."""
    # Focus on first ~6500 chars (typically pages 1-2)
    head = pdf_text[:7000]
    lines = [
        ln.strip()
        for ln in head.splitlines()
        if ln.strip() and not ln.strip().startswith("--- [Page ")
    ]

    # Title heuristic: leading non-metadata lines before author/abstract markers
    title_lines: list[str] = []
    for ln in lines[:12]:
        low = ln.lower()
        if any(
            low.startswith(prefix)
            for prefix in (
                "abstract",
                "highlights",
                "keywords",
                "preprint",
                "submitted to",
                "manuscript",
                "corresponding author",
                "article info",
            )
        ):
            if title_lines:
                break
            continue
        if "@" in ln or re.search(r"\b(?:university|laboratory|institute|department)\b", low):
            if title_lines:
                break
            continue
        # Stop if line looks like an author list (several capitalized names separated by commas/superscripts)
        if title_lines and re.search(r"[A-Z][a-z]+\s+[A-Z][a-z]+[a-z0-9*,†‡]+,", ln):
            break
        if len(ln) >= 6:
            title_lines.append(ln)
        if len(" ".join(title_lines)) > 220:
            break
    inferred_title = re.sub(r"\s+", " ", " ".join(title_lines)).strip()

    # Abstract heuristic: between "Abstract" and "Keywords" / "Practical Implications" / "1. Introduction"
    abs_match = re.search(
        r"(?:^|\n)\s*Abstract\s*[:.\-]?\s*\n?(.*?)"
        r"(?=\n\s*(?:Keywords?|Key\s+words|Practical\s+Implications|Highlights|"
        r"1\.?\s+Introduction|Introduction\b|Graphical\s+Abstract|--- \[Page 3\]))",
        pdf_text[:14000],
        flags=re.DOTALL | re.IGNORECASE,
    )
    inferred_abstract = ""
    if abs_match:
        raw_abs = abs_match.group(1)
        raw_abs = re.sub(r"--- \[Page \d+\] ---", " ", raw_abs)
        raw_abs = re.sub(r"-\s*\n\s*", "", raw_abs)
        inferred_abstract = re.sub(r"\s+", " ", raw_abs).strip()

    return inferred_title, inferred_abstract


def detect_section_headings(pdf_text: str) -> list[str]:
    """Detect numbered and standard unnumbered academic headings from PDF text."""
    headings: list[str] = []
    seen: set[str] = set()
    standard_names = {
        "abstract",
        "highlights",
        "practical implications",
        "keywords",
        "introduction",
        "data and methods",
        "methods",
        "methodology",
        "results",
        "discussion",
        "results and discussion",
        "limitations",
        "conclusions",
        "conclusion",
        "acknowledgments",
        "acknowledgements",
        "data availability",
        "data and code availability",
        "code availability",
        "declaration of competing interest",
        "competing interests",
        "declaration of generative ai",
        "funding",
        "references",
        "appendix",
        "supplementary material",
    }

    for raw_line in pdf_text.splitlines():
        ln = raw_line.strip()
        if not ln or len(ln) > 110 or ln.startswith("--- [Page "):
            continue
        is_numbered = bool(re.match(r"^(?:\d+(?:\.\d+){0,2}\.?)\s+[A-Z][A-Za-z0-9 ,:/&\-–()]+$", ln))
        is_standard = ln.lower().rstrip(":") in standard_names or any(
            ln.lower().startswith(s) and len(ln) <= len(s) + 28 for s in standard_names
        )
        if is_numbered or is_standard:
            norm = re.sub(r"\s+", " ", ln)
            if norm.lower() not in seen:
                seen.add(norm.lower())
                headings.append(norm)
    return headings[:60]


def extract_references_section(pdf_text: str) -> list[str]:
    """Extract individual reference strings from the References section of the PDF."""
    m = re.search(r"(?:^|\n)\s*References\s*\n(.*)$", pdf_text, flags=re.DOTALL | re.IGNORECASE)
    if not m:
        return []
    ref_blob = re.sub(r"--- \[Page \d+\] ---", "\n", m.group(1))
    # Split heuristically on lines starting with Author, X. or [N]
    entries: list[str] = []
    buf: list[str] = []
    for raw_line in ref_blob.splitlines():
        ln = raw_line.strip()
        if not ln:
            if buf:
                entries.append(" ".join(buf))
                buf = []
            continue
        starts_new = bool(
            re.match(r"^(?:\[\d+\]|\d+\.\s+|[A-Z][A-Za-z'\-À-ÖØ-öø-ÿ]+,\s+[A-Z]\.)", ln)
        )
        if starts_new and buf and len(" ".join(buf)) > 40:
            entries.append(" ".join(buf))
            buf = [ln]
        else:
            buf.append(ln)
    if buf:
        entries.append(" ".join(buf))
    return [re.sub(r"\s+", " ", e).strip() for e in entries if len(e) > 25]


def stage_blind_submission(
    pdf_path: str | Path,
    output_dir: str | Path,
    *,
    supplement_path: str | Path | None = None,
    highlights_path: str | Path | None = None,
    cover_letter_path: str | Path | None = None,
    response_letter_path: str | Path | None = None,
    prior_decision_path: str | Path | None = None,
    external_review_paths: list[str | Path] | None = None,
    max_pdf_chars: int = 180_000,
) -> SubmissionPackage:
    """Copy ONLY submitted files into an isolated intake directory with sanitized blind filenames.

    Sanitizing staged filenames (e.g., `submitted_manuscript.pdf`) guarantees that local
    version numbers (`v5`), branch names, or workspace paths cannot leak prior draft history
    to blind specialist reviewers.
    """
    src_pdf = Path(pdf_path).expanduser().resolve()
    if not src_pdf.is_file():
        raise FileNotFoundError(f"Submitted manuscript PDF not found: {src_pdf}")
    if src_pdf.suffix.lower() != ".pdf":
        raise ValueError(f"Primary manuscript must be a PDF file; got: {src_pdf.name}")

    out_root = Path(output_dir).expanduser().resolve()
    intake_dir = out_root / "intake_submission"
    intake_dir.mkdir(parents=True, exist_ok=True)

    staged_files: list[StagedFile] = []

    def _stage(src: Path, role: str, target_name: str) -> tuple[Path, StagedFile]:
        dest = intake_dir / target_name
        shutil.copy2(src, dest)
        digest = sha256_file(dest)
        sf = StagedFile(
            role=role,
            staged_filename=target_name,
            staged_path=str(dest),
            sha256=digest,
            size_bytes=dest.stat().st_size,
            original_filename=src.name,
        )
        staged_files.append(sf)
        return dest, sf

    staged_pdf, pdf_sf = _stage(src_pdf, "manuscript", "submitted_manuscript.pdf")
    pdf_text, pdf_pages, pdf_truncated = extract_pdf_text(staged_pdf, max_chars=max_pdf_chars)
    pdf_sf.pages = pdf_pages

    extracted_txt_path = intake_dir / "extracted_manuscript_text.txt"
    extracted_txt_path.write_text(pdf_text + "\n", encoding="utf-8")

    supp_pdf_str: str | None = None
    supp_pages = 0
    supp_text = ""
    if supplement_path:
        src_supp = Path(supplement_path).expanduser().resolve()
        if not src_supp.is_file():
            raise FileNotFoundError(f"Supplementary file not found: {src_supp}")
        supp_ext = src_supp.suffix.lower() or ".pdf"
        staged_supp, supp_sf = _stage(src_supp, "supplement", f"submitted_supplement{supp_ext}")
        supp_text, sp = read_text_or_pdf(staged_supp, max_chars=120_000)
        supp_pages = sp or 0
        supp_sf.pages = sp
        supp_pdf_str = str(staged_supp)
        (intake_dir / "extracted_supplement_text.txt").write_text(supp_text + "\n", encoding="utf-8")

    highlights_text = ""
    if highlights_path:
        src_hl = Path(highlights_path).expanduser().resolve()
        if not src_hl.is_file():
            raise FileNotFoundError(f"Highlights file not found: {src_hl}")
        staged_hl, hl_sf = _stage(src_hl, "highlights", f"submitted_highlights{src_hl.suffix.lower() or '.txt'}")
        highlights_text, hp = read_text_or_pdf(staged_hl, max_chars=10_000)
        hl_sf.pages = hp

    cover_letter_text = ""
    if cover_letter_path:
        src_cl = Path(cover_letter_path).expanduser().resolve()
        if not src_cl.is_file():
            raise FileNotFoundError(f"Cover letter file not found: {src_cl}")
        staged_cl, cl_sf = _stage(src_cl, "cover_letter", f"submitted_cover_letter{src_cl.suffix.lower() or '.txt'}")
        cover_letter_text, cp = read_text_or_pdf(staged_cl, max_chars=30_000)
        cl_sf.pages = cp

    response_letter_text = ""
    if response_letter_path:
        src_rl = Path(response_letter_path).expanduser().resolve()
        if not src_rl.is_file():
            raise FileNotFoundError(f"Response letter file not found: {src_rl}")
        staged_rl, rl_sf = _stage(src_rl, "response_letter", f"submitted_response_letter{src_rl.suffix.lower() or '.txt'}")
        response_letter_text, rp = read_text_or_pdf(staged_rl, max_chars=80_000)
        rl_sf.pages = rp

    prior_decision_text = ""
    if prior_decision_path:
        src_pd = Path(prior_decision_path).expanduser().resolve()
        if not src_pd.is_file():
            raise FileNotFoundError(f"Prior decision file not found: {src_pd}")
        staged_pd, pd_sf = _stage(src_pd, "prior_decision", f"prior_decision_letter{src_pd.suffix.lower() or '.md'}")
        prior_decision_text, pp = read_text_or_pdf(staged_pd, max_chars=80_000)
        pd_sf.pages = pp

    external_reviews: list[dict[str, str]] = []
    for idx, raw_rev in enumerate(external_review_paths or [], start=1):
        src_rev = Path(raw_rev).expanduser().resolve()
        if not src_rev.is_file():
            raise FileNotFoundError(f"External review file not found: {src_rev}")
        staged_rev, rev_sf = _stage(
            src_rev,
            f"external_review_{idx}",
            f"external_review_{idx}{src_rev.suffix.lower() or '.md'}",
        )
        rev_text, rvp = read_text_or_pdf(staged_rev, max_chars=60_000)
        rev_sf.pages = rvp
        external_reviews.append({"label": f"External Reviewer {idx}", "text": rev_text})

    inferred_title, inferred_abstract = infer_title_and_abstract(pdf_text)
    headings = detect_section_headings(pdf_text)
    ref_lines = extract_references_section(pdf_text)
    dois = extract_dois_from_text(pdf_text)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    submission_id = f"SUB-{stamp}-{pdf_sf.sha256[:8]}"

    pkg = SubmissionPackage(
        submission_id=submission_id,
        intake_dir=str(intake_dir),
        staged_files=staged_files,
        manuscript_pdf_path=str(staged_pdf),
        manuscript_sha256=pdf_sf.sha256,
        manuscript_pages=pdf_pages,
        manuscript_text=pdf_text,
        manuscript_truncated=pdf_truncated,
        manuscript_text_path=str(extracted_txt_path),
        supplement_pdf_path=supp_pdf_str,
        supplement_pages=supp_pages,
        supplement_text=supp_text,
        highlights_text=highlights_text,
        cover_letter_text=cover_letter_text,
        response_letter_text=response_letter_text,
        prior_decision_text=prior_decision_text,
        external_reviews=external_reviews,
        inferred_title=inferred_title,
        inferred_abstract=inferred_abstract,
        detected_headings=headings,
        extracted_dois=dois,
        reference_lines=ref_lines,
    )

    # Persist private audit manifest (kept out of reviewer prompts, kept for provenance)
    manifest: dict[str, Any] = pkg.to_blind_manifest()
    manifest["intake_timestamp_utc"] = stamp
    manifest["provenance_original_filenames"] = {
        sf.staged_filename: sf.original_filename for sf in staged_files
    }
    (intake_dir / "intake_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )
    return pkg
