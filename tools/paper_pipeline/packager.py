"""Automated Elsevier/journal submission package builder with standalone flat-zip compile check."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from tools.paper_pipeline.manifest import PaperManifest

UNICODE_MATH_PLAIN: dict[str, str] = {
    "→": "->", "←": "<-", "↔": "<->", "≤": "<=", "≥": ">=",
    "Δ": "Delta", "°": " deg ", "±": "+/-", "×": "x", "§": "Sec. ",
}

UNICODE_MATH_LATEX: dict[str, str] = {
    "→": "$\\rightarrow$", "←": "$\\leftarrow$", "↔": "$\\leftrightarrow$",
    "≤": "$\\le$", "≥": "$\\ge$", "Δ": "$\\Delta$", "°": "$^\\circ$",
    "±": "$\\pm$", "×": "$\\times$", "§": "\\S",
}


def sanitize_markdown_for_pdflatex(md_text: str) -> str:
    """Sanitize Unicode math symbols inside and outside backticks so pandoc+pdflatex never fails."""
    def _clean_code(match: re.Match[str]) -> str:
        inner = match.group(1)
        for ch, rep in UNICODE_MATH_PLAIN.items():
            inner = inner.replace(ch, rep)
        return f"`{inner}`"

    # Protect inline code spans first, convert remaining prose symbols safely
    protected: list[str] = []

    def _stash(match: re.Match[str]) -> str:
        protected.append(_clean_code(match))
        return f"@@CODE{len(protected) - 1}@@"

    tmp = re.sub(r"`([^`]+)`", _stash, md_text)
    for ch, rep in UNICODE_MATH_LATEX.items():
        tmp = tmp.replace(ch, rep)
    for idx, val in enumerate(protected):
        tmp = tmp.replace(f"@@CODE{idx}@@", val)
    return tmp


def _find_pandoc() -> str:
    cand = shutil.which("pandoc") or ("/opt/homebrew/bin/pandoc" if Path("/opt/homebrew/bin/pandoc").exists() else None)
    if not cand:
        raise RuntimeError("pandoc executable not found on PATH or /opt/homebrew/bin/pandoc.")
    return cand


def render_markdown_docx_pdf(
    md_path: Path,
    docx_out: Path,
    pdf_out: Path | None = None,
    *,
    margin: str = "0.85in",
    fontsize: str = "10pt",
) -> None:
    pandoc = _find_pandoc()
    subprocess.run([pandoc, str(md_path), "-o", str(docx_out)], check=True)
    if pdf_out is not None:
        sanitized = sanitize_markdown_for_pdflatex(md_path.read_text(encoding="utf-8"))
        with tempfile.NamedTemporaryFile("w", suffix=".md", encoding="utf-8", delete=False) as tf:
            tf.write(sanitized)
            tmp_md = Path(tf.name)
        try:
            subprocess.run(
                [
                    pandoc, str(tmp_md), "-o", str(pdf_out),
                    "--pdf-engine=pdflatex",
                    "-V", f"geometry:margin={margin}",
                    "-V", f"fontsize={fontsize}",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
        finally:
            tmp_md.unlink(missing_ok=True)


def verify_flat_latex_zip(zip_path: Path, main_tex_name: str) -> dict[str, Any]:
    """Extract LaTeX source bundle into isolated temp directory and compile end-to-end."""
    with tempfile.TemporaryDirectory(prefix="paper_pipeline_zip_") as tdir_s:
        tdir = Path(tdir_s)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(tdir)
        stem = Path(main_tex_name).stem
        for cmd in (
            ["pdflatex", "-interaction=nonstopmode", main_tex_name],
            ["bibtex", stem],
            ["pdflatex", "-interaction=nonstopmode", main_tex_name],
            ["pdflatex", "-interaction=nonstopmode", main_tex_name],
        ):
            proc = subprocess.run(cmd, cwd=str(tdir), capture_output=True, text=True)
            if proc.returncode != 0:
                raise RuntimeError(
                    f"Standalone flat-zip compile failed on {cmd}: {proc.stdout[-800:]}"
                )
        out_pdf = tdir / f"{stem}.pdf"
        pages = len(PdfReader(str(out_pdf)).pages)
        return {"compiled_ok": True, "pdf_bytes": out_pdf.stat().st_size, "pages": pages}


def build_submission_package(
    manifest: PaperManifest,
    base_dir: Path,
    *,
    run_compile_test: bool = True,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Assemble standardized submission_package_<vN>/ from manifest paths."""
    pkg_dir = manifest.resolve_path(manifest.paths.submission_package_dir, base_dir)
    if not pkg_dir:
        pkg_dir = (base_dir / f"submission_package_{manifest.active_version}").resolve()

    main_tex = manifest.resolve_path(manifest.paths.manuscript_tex, base_dir)
    main_pdf = manifest.resolve_path(manifest.paths.manuscript_pdf, base_dir)
    bib_file = manifest.resolve_path(manifest.paths.bib_file, base_dir)
    figs_dir = manifest.resolve_path(manifest.paths.figures_dir, base_dir)
    sup_tex = manifest.resolve_path(manifest.paths.supplement_tex, base_dir)
    sup_pdf = manifest.resolve_path(manifest.paths.supplement_pdf, base_dir)
    hl_txt = manifest.resolve_path(manifest.paths.highlights_txt, base_dir)
    cl_md = manifest.resolve_path(manifest.paths.cover_letter_md, base_dir)
    ci_md = manifest.resolve_path(manifest.paths.competing_interests_md, base_dir)
    tp_md = manifest.resolve_path(manifest.paths.title_page_md, base_dir)
    resp_md = manifest.resolve_path(manifest.paths.response_letter_md, base_dir)
    diff_pdf = manifest.resolve_path(manifest.paths.diff_pdf, base_dir)

    summary: dict[str, Any] = {
        "package_dir": str(pkg_dir),
        "version": manifest.active_version,
        "dry_run": dry_run,
        "artifacts": [],
    }
    if dry_run:
        for label, p in (
            ("main_tex", main_tex), ("main_pdf", main_pdf), ("bib_file", bib_file),
            ("figures_dir", figs_dir), ("supplement_pdf", sup_pdf),
            ("highlights_txt", hl_txt), ("cover_letter_md", cl_md),
            ("response_letter_md", resp_md), ("diff_pdf", diff_pdf),
        ):
            summary["artifacts"].append({"item": label, "path": str(p) if p else None, "exists": bool(p and p.exists())})
        return summary

    figs_prod = pkg_dir / "figures_production"
    latex_src = pkg_dir / "latex_source"
    figs_prod.mkdir(parents=True, exist_ok=True)
    latex_src.mkdir(parents=True, exist_ok=True)

    if main_pdf and main_pdf.is_file():
        dst = pkg_dir / f"01_Manuscript_{main_pdf.name}"
        shutil.copy2(main_pdf, dst)
        summary["artifacts"].append(dst.name)

    if hl_txt and hl_txt.is_file():
        dst_txt = pkg_dir / "02_Highlights.txt"
        if hl_txt.resolve() != dst_txt.resolve():
            shutil.copy2(hl_txt, dst_txt)
        subprocess.run([_find_pandoc(), str(dst_txt), "-o", str(pkg_dir / "02_Highlights.docx")], check=True)
        summary["artifacts"].extend(["02_Highlights.txt", "02_Highlights.docx"])

    if cl_md and cl_md.is_file():
        dst_md = pkg_dir / "03_Cover_Letter.md"
        if cl_md.resolve() != dst_md.resolve():
            shutil.copy2(cl_md, dst_md)
        render_markdown_docx_pdf(dst_md, pkg_dir / "03_Cover_Letter.docx", pkg_dir / "03_Cover_Letter.pdf", margin="0.8in")
        summary["artifacts"].extend(["03_Cover_Letter.md", "03_Cover_Letter.docx", "03_Cover_Letter.pdf"])

    if ci_md and ci_md.is_file():
        dst_md = pkg_dir / "04_Declaration_of_Competing_Interests.md"
        if ci_md.resolve() != dst_md.resolve():
            shutil.copy2(ci_md, dst_md)
        render_markdown_docx_pdf(dst_md, pkg_dir / "04_Declaration_of_Competing_Interests.docx")
        summary["artifacts"].extend(["04_Declaration_of_Competing_Interests.md", "04_Declaration_of_Competing_Interests.docx"])

    if tp_md and tp_md.is_file():
        dst_md = pkg_dir / "05_Title_Page_and_Metadata.md"
        if tp_md.resolve() != dst_md.resolve():
            shutil.copy2(tp_md, dst_md)
        render_markdown_docx_pdf(dst_md, pkg_dir / "05_Title_Page_and_Metadata.docx")
        summary["artifacts"].extend(["05_Title_Page_and_Metadata.md", "05_Title_Page_and_Metadata.docx"])

    if sup_pdf and sup_pdf.is_file():
        shutil.copy2(sup_pdf, pkg_dir / "06_Supplementary_Material.pdf")
        summary["artifacts"].append("06_Supplementary_Material.pdf")

    if resp_md and resp_md.is_file():
        dst_md = pkg_dir / "07_Response_to_Reviewers.md"
        if resp_md.resolve() != dst_md.resolve():
            shutil.copy2(resp_md, dst_md)
        render_markdown_docx_pdf(dst_md, pkg_dir / "07_Response_to_Reviewers.docx", pkg_dir / "07_Response_to_Reviewers.pdf", margin="0.9in")
        summary["artifacts"].extend(["07_Response_to_Reviewers.md", "07_Response_to_Reviewers.docx", "07_Response_to_Reviewers.pdf"])

    if diff_pdf and diff_pdf.is_file():
        dst_diff = pkg_dir / f"08_Tracked_Changes_{manifest.active_version}.pdf"
        shutil.copy2(diff_pdf, dst_diff)
        summary["artifacts"].append(dst_diff.name)

    if figs_dir and figs_dir.is_dir():
        for item in sorted(figs_dir.iterdir()):
            if item.is_file():
                shutil.copy2(item, figs_prod / item.name)
                if item.suffix.lower() in {".png", ".pdf"}:
                    shutil.copy2(item, latex_src / item.name)

    fig_prefix = f"../{figs_dir.name}/" if figs_dir else ""
    for src_f in (main_tex, sup_tex, bib_file):
        if src_f and src_f.is_file():
            txt = src_f.read_text(encoding="utf-8")
            if fig_prefix:
                txt = txt.replace(fig_prefix, "")
            (latex_src / src_f.name).write_text(txt, encoding="utf-8")

    safe_j = re.sub(r"[^A-Za-z0-9]+", "", manifest.journal_display_name) or "Manuscript"
    zip_path = pkg_dir / f"{safe_j}_{manifest.active_version}_LaTeX_Source.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(latex_src.iterdir()):
            if item.is_file():
                zf.write(item, arcname=item.name)
    summary["latex_zip"] = str(zip_path)

    if run_compile_test and main_tex:
        summary["flat_zip_compile"] = verify_flat_latex_zip(zip_path, main_tex.name)

    return summary
