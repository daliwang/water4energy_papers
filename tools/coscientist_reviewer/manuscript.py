"""Manuscript extraction and review-bundle assembly (PDF, LaTeX, BibTeX, JSON assets)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from .config import ReviewConfig


@dataclass
class ManuscriptBundle:
    paper_id: str
    title: str
    target_journal: str
    pdf_path: str
    pdf_sha256: str
    pdf_pages: int
    pdf_text: str
    pdf_truncated: bool
    tex_path: str | None = None
    tex_sections: list[str] = field(default_factory=list)
    abstract: str = ""
    highlights: list[str] = field(default_factory=list)
    figure_labels: list[str] = field(default_factory=list)
    table_labels: list[str] = field(default_factory=list)
    bib_keys: list[str] = field(default_factory=list)
    cited_keys: list[str] = field(default_factory=list)
    supplementary_summaries: dict[str, Any] = field(default_factory=dict)

    def to_metadata_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("pdf_text", None)
        d["pdf_chars"] = len(self.pdf_text)
        return d


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_pdf_text(pdf_path: Path, max_chars: int = 120_000) -> tuple[str, int, bool]:
    reader = PdfReader(str(pdf_path))
    pages_out: list[str] = []
    total_chars = 0
    truncated = False

    for idx, page in enumerate(reader.pages, start=1):
        raw = page.extract_text() or ""
        chunk = f"\n--- [Page {idx}] ---\n{raw.strip()}\n"
        if total_chars + len(chunk) > max_chars:
            remaining = max(0, max_chars - total_chars)
            if remaining > 0:
                pages_out.append(chunk[:remaining])
            truncated = True
            break
        pages_out.append(chunk)
        total_chars += len(chunk)

    return "".join(pages_out).strip(), len(reader.pages), truncated


def parse_tex_metadata(tex_path: Path) -> dict[str, Any]:
    text = tex_path.read_text(encoding="utf-8", errors="ignore")

    title_m = re.search(r"\\title\{(.+?)\}", text, flags=re.DOTALL)
    title = re.sub(r"\s+", " ", title_m.group(1)).strip() if title_m else ""

    abs_m = re.search(r"\\begin\{abstract\}(.+?)\\end\{abstract\}", text, flags=re.DOTALL)
    abstract = re.sub(r"\s+", " ", abs_m.group(1)).strip() if abs_m else ""

    hl_m = re.search(r"\\begin\{highlights\}(.+?)\\end\{highlights\}", text, flags=re.DOTALL)
    highlights: list[str] = []
    if hl_m:
        for item in re.findall(r"\\item\s+(.+)", hl_m.group(1)):
            highlights.append(item.strip())

    sections = [
        f"{kind}: {re.sub(r'\\s+', ' ', name).strip()}"
        for kind, name in re.findall(r"\\(section|subsection)\*?\{([^}]+)\}", text)
    ]
    fig_labels = re.findall(r"\\label\{(fig:[^}]+)\}", text)
    tab_labels = re.findall(r"\\label\{(tab:[^}]+)\}", text)

    cited_keys: list[str] = []
    for raw_cite in re.findall(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]+)\}", text):
        for k in raw_cite.split(","):
            key = k.strip()
            if key and key not in cited_keys:
                cited_keys.append(key)

    return {
        "title": title,
        "abstract": abstract,
        "highlights": highlights,
        "sections": sections,
        "figure_labels": fig_labels,
        "table_labels": tab_labels,
        "cited_keys": cited_keys,
        "raw_text": text,
    }


def parse_bib_keys(bib_path: Path) -> list[str]:
    text = bib_path.read_text(encoding="utf-8", errors="ignore")
    return re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,", text)


def summarize_json_asset(json_path: Path, max_preview_chars: int = 2500) -> dict[str, Any]:
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    summary: dict[str, Any] = {
        "file": json_path.name,
        "size_bytes": json_path.stat().st_size,
    }
    if isinstance(raw, dict):
        summary["top_level_keys"] = list(raw.keys())[:30]
        # Extract compact scalar metadata if present
        scalars = {
            k: v
            for k, v in raw.items()
            if isinstance(v, (str, int, float, bool))
        }
        if scalars:
            summary["scalars"] = scalars
    elif isinstance(raw, list):
        summary["length"] = len(raw)

    preview = json.dumps(raw, indent=2)[:max_preview_chars]
    summary["preview"] = preview
    return summary


def build_manuscript_bundle(cfg: ReviewConfig, cfg_dir: Path) -> ManuscriptBundle:
    pdf_path = cfg.resolve_path(cfg.manuscript.pdf_path, cfg_dir)
    if not pdf_path.is_file():
        raise FileNotFoundError(f"Compiled manuscript PDF not found: {pdf_path}")

    pdf_text, pdf_pages, pdf_truncated = extract_pdf_text(
        pdf_path, max_chars=cfg.manuscript.max_pdf_chars
    )

    tex_meta: dict[str, Any] = {}
    tex_path_str: str | None = None
    if cfg.manuscript.tex_path:
        tex_path = cfg.resolve_path(cfg.manuscript.tex_path, cfg_dir)
        if tex_path.is_file():
            tex_path_str = str(tex_path)
            tex_meta = parse_tex_metadata(tex_path)

    bib_keys: list[str] = []
    if cfg.manuscript.bib_path:
        bib_path = cfg.resolve_path(cfg.manuscript.bib_path, cfg_dir)
        if bib_path.is_file():
            bib_keys = parse_bib_keys(bib_path)

    highlights = list(tex_meta.get("highlights", []))
    if not highlights and cfg.manuscript.highlights_path:
        hl_path = cfg.resolve_path(cfg.manuscript.highlights_path, cfg_dir)
        if hl_path.is_file():
            highlights = [
                ln.lstrip("-•* ").strip()
                for ln in hl_path.read_text(encoding="utf-8", errors="ignore").splitlines()
                if ln.strip()
            ]

    supp_summaries: dict[str, Any] = {}
    for rel_json in cfg.manuscript.supplementary_json_paths:
        jp = cfg.resolve_path(rel_json, cfg_dir)
        if jp.is_file():
            supp_summaries[jp.name] = summarize_json_asset(jp)

    return ManuscriptBundle(
        paper_id=cfg.paper_id,
        title=tex_meta.get("title") or cfg.paper_title,
        target_journal=cfg.target_journal,
        pdf_path=str(pdf_path),
        pdf_sha256=_sha256(pdf_path),
        pdf_pages=pdf_pages,
        pdf_text=pdf_text,
        pdf_truncated=pdf_truncated,
        tex_path=tex_path_str,
        tex_sections=tex_meta.get("sections", []),
        abstract=tex_meta.get("abstract", ""),
        highlights=highlights,
        figure_labels=tex_meta.get("figure_labels", []),
        table_labels=tex_meta.get("table_labels", []),
        bib_keys=bib_keys,
        cited_keys=tex_meta.get("cited_keys", []),
        supplementary_summaries=supp_summaries,
    )
