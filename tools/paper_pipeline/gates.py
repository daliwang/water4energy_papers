"""Unified deterministic release-gate runner for the Paper Lifecycle Pipeline.

Runs six independent, zero-hallucination gates on the active version declared in `paper_manifest.json`:
  1. Natural-Prose & Complexity Gate (`audit_prose.py --strict`)
  2. Co-Scientist Pre-Flight Audit (`tools.coscientist_reviewer.auditor.run_local_audit`)
  3. Split Case-Sensitive / Case-Insensitive Embargo & Internal-Code Gate
  4. Highlights Count & Character-Limit Gate
  5. Cover Letter Salutation, DOI Placement & Page-Count Gate (via `pypdf`)
  6. Non-Destructive Protected-Version Git Integrity Gate
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from tools.paper_pipeline.bib_verify import audit_bib_file
from tools.paper_pipeline.manifest import PaperManifest

REPO_ROOT = Path(__file__).resolve().parents[2]
AUDIT_PROSE_SCRIPT = REPO_ROOT / ".agents" / "skills" / "academic-natural-prose" / "scripts" / "audit_prose.py"


@dataclass
class GateResult:
    name: str
    passed: bool
    summary: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class PipelineGateReport:
    paper_id: str
    active_version: str
    all_passed: bool
    gates: list[GateResult] = field(default_factory=list)


def _check_prose_gate(manifest: PaperManifest, base_dir: Path) -> GateResult:
    tex = manifest.resolve_path(manifest.paths.manuscript_tex, base_dir)
    if not tex or not tex.is_file():
        return GateResult("prose_complexity", False, f"Manuscript TeX missing: {tex}")
    if not AUDIT_PROSE_SCRIPT.is_file():
        return GateResult("prose_complexity", False, f"audit_prose.py missing: {AUDIT_PROSE_SCRIPT}")

    pp = manifest.prose_policy
    cmd = [
        sys.executable,
        str(AUDIT_PROSE_SCRIPT),
        str(tex),
        "--strict",
        "--json",
        "--max-abstract-words", str(pp.max_abstract_words),
        "--max-pi-words", str(pp.max_pi_words),
        "--max-acronyms", str(pp.max_acronyms),
        "--max-numbers-per-1k", str(pp.max_numbers_per_1k),
        "--max-avg-sentence", str(pp.max_avg_sentence),
        "--max-long-sentence-pct", str(pp.max_long_sentence_pct),
        "--max-em-dashes", str(pp.max_em_dashes),
        "--max-scar-hits", str(pp.max_scar_hits),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    parsed: dict[str, Any] = {}
    try:
        parsed = json.loads(proc.stdout)
    except Exception:
        parsed = {"raw_stdout": proc.stdout[-1200:], "raw_stderr": proc.stderr[-800:]}
    ok = proc.returncode == 0
    m = parsed.get("manuscript", parsed) if isinstance(parsed, dict) else {}
    if ok:
        summary = (
            f"PASS (abstract={m.get('abstract_words')}w, "
            f"acronyms={m.get('unique_acronyms')}, "
            f"nums/1k={m.get('prose_numbers_per_1k')}, "
            f"scar={m.get('scar_total')})"
        )
    else:
        summary = f"FAIL (rc={proc.returncode}): {m.get('strict_failures', parsed.get('raw_stderr', 'see details'))}"
    return GateResult("prose_complexity", ok, summary, parsed)


def _check_preflight_gate(manifest: PaperManifest, base_dir: Path) -> GateResult:
    cfg_path = manifest.resolve_path(manifest.paths.coscientist_config, base_dir)
    tex_path = manifest.resolve_path(manifest.paths.manuscript_tex, base_dir)
    pdf_path = manifest.resolve_path(manifest.paths.manuscript_pdf, base_dir)
    bib_path = manifest.resolve_path(manifest.paths.bib_file, base_dir)
    if not (cfg_path and cfg_path.is_file()):
        # Run standalone BibTeX hygiene fallback if no Co-Scientist config exists yet
        if bib_path and bib_path.is_file():
            bres = audit_bib_file(bib_path, check_network=False)
            return GateResult(
                "preflight_bib",
                bres.ok,
                f"{'PASS' if bres.ok else 'FAIL'} (standalone bib audit: {bres.entry_count} entries)",
                asdict(bres),
            )
        return GateResult("preflight_bib", False, "Neither coscientist_config nor bib_file found.")

    from tools.coscientist_reviewer.auditor import run_local_audit
    from tools.coscientist_reviewer.config import ReviewConfig
    from tools.coscientist_reviewer.manuscript import build_manuscript_bundle

    raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    if tex_path:
        raw["manuscript"]["tex_path"] = str(tex_path)
    if pdf_path:
        raw["manuscript"]["pdf_path"] = str(pdf_path)
    if bib_path:
        raw["manuscript"]["bib_path"] = str(bib_path)
    sup_tex = manifest.resolve_path(manifest.paths.supplement_tex, base_dir)
    if sup_tex and "supplement_tex_path" in raw["manuscript"]:
        raw["manuscript"]["supplement_tex_path"] = str(sup_tex)

    cfg = ReviewConfig.model_validate(raw)
    bundle = build_manuscript_bundle(cfg, cfg_path.parent)
    rep = run_local_audit(cfg, bundle)
    rep_d = asdict(rep)
    bib_res = audit_bib_file(bib_path, check_network=False) if (bib_path and bib_path.is_file()) else None
    issues = rep_d.get("issues", [])
    ok = (len(issues) == 0) and (bib_res is None or bib_res.ok)
    metrics = rep_d.get("metrics", {})
    bib_warn = f", bib_non_ascii_warn={len(bib_res.non_ascii_lines)}" if (bib_res and bib_res.non_ascii_lines) else ""
    summary = (
        f"{'PASS' if ok else 'FAIL'} (issues={len(issues)}, "
        f"cited={metrics.get('cited_key_count')}/{metrics.get('bib_entry_count')}, "
        f"unused_bib={len(metrics.get('unused_bib_keys', []))}{bib_warn})"
    )
    details = {"coscientist_preflight": rep_d, "bib_audit": asdict(bib_res) if bib_res else None}
    return GateResult("preflight_bib", ok, summary, details)


def scan_embargo_terms(
    files: list[Path],
    case_insensitive_terms: list[str],
    case_sensitive_terms: list[str],
    forbidden_filename_substrings: list[str] | None = None,
) -> list[dict[str, str]]:
    """Split case-insensitive & case-sensitive regex scan preventing false positives (e.g., headwater vs HEADWATER)."""
    hits: list[dict[str, str]] = []
    re_ci = re.compile("|".join(case_insensitive_terms), re.IGNORECASE) if case_insensitive_terms else None
    re_cs = re.compile("|".join(case_sensitive_terms)) if case_sensitive_terms else None
    fn_subs = [s.lower() for s in (forbidden_filename_substrings or []) if s]

    for fp in files:
        if not fp.is_file():
            continue
        low_name = fp.name.lower()
        for sub in fn_subs:
            if sub in low_name:
                hits.append({"file": str(fp), "mode": "filename", "match": sub})
        text = fp.read_text(encoding="utf-8", errors="ignore")
        if re_ci:
            for m in re_ci.finditer(text):
                hits.append({"file": str(fp), "mode": "case_insensitive", "match": m.group(0)})
        if re_cs:
            for m in re_cs.finditer(text):
                hits.append({"file": str(fp), "mode": "case_sensitive", "match": m.group(0)})
    return hits


def _check_embargo_gate(manifest: PaperManifest, base_dir: Path) -> GateResult:
    ep = manifest.embargo_policy
    if not (ep.case_insensitive_terms or ep.case_sensitive_terms or ep.forbidden_filename_substrings):
        return GateResult("embargo_hygiene", True, "PASS (no embargo restrictions configured)")

    scan_files: list[Path] = []
    for attr in (
        "manuscript_tex", "supplement_tex", "bib_file", "highlights_txt",
        "cover_letter_md", "competing_interests_md", "title_page_md", "response_letter_md",
    ):
        p = manifest.resolve_path(getattr(manifest.paths, attr, ""), base_dir)
        if p and p.is_file():
            scan_files.append(p)
    for rel in list(manifest.paths.active_scripts) + list(manifest.paths.active_results_json):
        p = manifest.resolve_path(rel, base_dir)
        if p and p.is_file():
            scan_files.append(p)
    pkg_dir = manifest.resolve_path(manifest.paths.submission_package_dir, base_dir)
    if pkg_dir and pkg_dir.is_dir():
        for ext in ("*.md", "*.txt"):
            scan_files.extend(sorted(pkg_dir.glob(ext)))

    # Deduplicate preserving order
    unique_files = list(dict.fromkeys(scan_files))
    hits = scan_embargo_terms(
        unique_files,
        ep.case_insensitive_terms,
        ep.case_sensitive_terms,
        ep.forbidden_filename_substrings,
    )
    ok = len(hits) == 0
    return GateResult(
        "embargo_hygiene",
        ok,
        f"{'PASS' if ok else 'FAIL'} (scanned {len(unique_files)} files, {len(hits)} hits)",
        {"scanned_files": len(unique_files), "hits": hits[:25]},
    )


def _check_highlights_gate(manifest: PaperManifest, base_dir: Path) -> GateResult:
    hl_path = manifest.resolve_path(manifest.paths.highlights_txt, base_dir)
    if not hl_path or not hl_path.is_file():
        return GateResult("highlights", True, "SKIP (no highlights_txt configured)")
    lines = [ln.strip() for ln in hl_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    lengths = [len(ln) for ln in lines]
    pp = manifest.prose_policy
    ok = (len(lines) == pp.highlight_count) and all(n <= pp.max_highlight_chars for n in lengths)
    return GateResult(
        "highlights",
        ok,
        f"{'PASS' if ok else 'FAIL'} (count={len(lines)}/{pp.highlight_count}, lengths={lengths}, max<={pp.max_highlight_chars})",
        {"count": len(lines), "lengths": lengths, "max_allowed": pp.max_highlight_chars},
    )


def _check_cover_letter_gate(manifest: PaperManifest, base_dir: Path) -> GateResult:
    cl_md = manifest.resolve_path(manifest.paths.cover_letter_md, base_dir)
    cl_pdf = manifest.resolve_path(manifest.paths.cover_letter_pdf, base_dir)
    if not cl_md or not cl_md.is_file():
        return GateResult("cover_letter", True, "SKIP (no cover_letter_md configured)")

    text = cl_md.read_text(encoding="utf-8")
    pol = manifest.cover_letter_policy
    errors: list[str] = []
    if pol.required_salutation_substring and pol.required_salutation_substring not in text:
        errors.append(f"Missing required salutation substring: {pol.required_salutation_substring!r}")
    for bad in pol.forbidden_substrings:
        if bad in text:
            errors.append(f"Contains forbidden substring: {bad!r}")
    for req_doi in pol.required_dois:
        if req_doi not in text:
            errors.append(f"Missing required Cover Letter DOI: {req_doi!r}")
    for bad_doi in pol.forbidden_dois:
        if bad_doi in text:
            errors.append(f"Contains forbidden Cover Letter DOI: {bad_doi!r}")

    page_count: int | None = None
    if cl_pdf and cl_pdf.is_file():
        page_count = len(PdfReader(str(cl_pdf)).pages)
        if page_count > pol.max_pages:
            errors.append(f"Cover Letter PDF has {page_count} pages > max {pol.max_pages}")

    ok = len(errors) == 0
    return GateResult(
        "cover_letter",
        ok,
        f"{'PASS' if ok else 'FAIL'} (pages={page_count}, errors={len(errors)})",
        {"pages": page_count, "errors": errors},
    )


def _check_non_destructive_git_gate(manifest: PaperManifest, base_dir: Path) -> GateResult:
    protected = [d.strip("/") for d in manifest.non_destructive_protected_dirs if d.strip()]
    if not protected:
        return GateResult("non_destructive_git", True, "PASS (no protected prior directories configured)")

    proc = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=str(base_dir),
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return GateResult("non_destructive_git", True, "SKIP (not inside a git working tree)")

    violations: list[str] = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        rel_path = line[3:].strip().strip('"')
        for pdir in protected:
            if f"/{pdir}/" in f"/{rel_path}" or rel_path.startswith(f"{pdir}/"):
                violations.append(rel_path)
                break
    ok = len(violations) == 0
    return GateResult(
        "non_destructive_git",
        ok,
        f"{'PASS' if ok else 'FAIL'} ({len(violations)} modified files across {len(protected)} protected dirs)",
        {"protected_dirs": protected, "violations": violations},
    )


def run_all_gates(manifest: PaperManifest, base_dir: Path, *, write_report: bool = True) -> PipelineGateReport:
    gates = [
        _check_prose_gate(manifest, base_dir),
        _check_preflight_gate(manifest, base_dir),
        _check_embargo_gate(manifest, base_dir),
        _check_highlights_gate(manifest, base_dir),
        _check_cover_letter_gate(manifest, base_dir),
        _check_non_destructive_git_gate(manifest, base_dir),
    ]
    report = PipelineGateReport(
        paper_id=manifest.paper_id,
        active_version=manifest.active_version,
        all_passed=all(g.passed for g in gates),
        gates=gates,
    )
    if write_report:
        out_path = base_dir / "pipeline_gate_report.json"
        out_path.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8")
    return report
