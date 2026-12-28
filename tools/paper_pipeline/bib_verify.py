"""Programmatic DOI & BibTeX verification with CrossRef polite pool + OpenAlex fallback.

Eliminates common manuscript-build failures:
  - CrossRef HTTP 403 rate limiting (falls back seamlessly to OpenAlex API)
  - OpenAlex lowercase journal titles (normalizes canonical title case)
  - Unbraced compound surnames (Sánchez García, Dalla Torre, van den Dool, van Vliet)
  - Unescaped Unicode accents/dashes breaking BibTeX / pdflatex
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

UNICODE_TO_LATEX: dict[str, str] = {
    "á": "{\\'a}", "é": "{\\'e}", "í": "{\\'i}", "ó": "{\\'o}", "ú": "{\\'u}",
    "Á": "{\\'A}", "É": "{\\'E}", "Í": "{\\'I}", "Ó": "{\\'O}", "Ú": "{\\'U}",
    "ñ": "{\\~n}", "Ñ": "{\\~N}", "ü": "{\\\"u}", "ö": "{\\\"o}", "ä": "{\\\"a}",
    "Ü": "{\\\"U}", "Ö": "{\\\"O}", "Ä": "{\\\"A}", "ë": "{\\\"e}", "ï": "{\\\"{\\i}}",
    "ç": "{\\c{c}}", "è": "{\\`e}", "à": "{\\`a}", "ì": "{\\`{\\i}}", "ò": "{\\`o}",
    "ù": "{\\`u}", "ô": "{\\^o}", "ê": "{\\^e}", "î": "{\\^i}", "û": "{\\^u}",
    "ğ": "{\\u{g}}", "ş": "{\\c{s}}", "ı": "{\\i}", "ø": "{\\o}", "å": "{\\aa}",
    "ý": "{\\'y}", "ß": "{\\ss}", "æ": "{\\ae}", "œ": "{\\oe}",
    "š": "{\\v{s}}", "č": "{\\v{c}}", "ž": "{\\v{z}}", "ř": "{\\v{r}}",
    "ł": "{\\l}", "ć": "{\\'c}", "ń": "{\\'n}", "ś": "{\\'s}", "ź": "{\\'z}", "ż": "{\\.z}",
    "\u2010": "-", "\u2011": "-", "\u2012": "--", "\u2013": "--", "\u2014": "---",
    "\u2018": "`", "\u2019": "'", "\u201c": "``", "\u201d": "''",
}

# Characters that frequently break 8-bit BibTeX / pdflatex compilation if left raw
TEX_UNSAFE_CHARS: frozenset[str] = frozenset({
    "Δ", "≤", "≥", "→", "←", "°", "±", "×", "§",
    "\u2010", "\u2011", "\u2012", "\u2013", "\u2014",
    "\u2018", "\u2019", "\u201c", "\u201d",
})

COMPOUND_SURNAMES: tuple[str, ...] = (
    "Sánchez García",
    "S{\\'a}nchez Garc{\\'i}a",
    "Dalla Torre",
    "Bruno Soares",
    "van den Dool",
    "van den Hurk",
    "van Vliet",
    "de la",
    "De La",
)

JOURNAL_CASE_NORMALIZATIONS: dict[str, str] = {
    "Hydrology and earth system sciences": "Hydrology and Earth System Sciences",
    "Earth system science data": "Earth System Science Data",
    "Journal of hydrology: regional studies": "Journal of Hydrology: Regional Studies",
    "Geoscientific model development": "Geoscientific Model Development",
    "Nature climate change": "Nature Climate Change",
    "Nature computational science": "Nature Computational Science",
}

TITLE_PROTECT_TOKENS: tuple[str, ...] = (
    "ERA5-Land", "ERA5", "NMME", "ENSO", "NAO", "WMO", "NOAA", "USGS", "CPC",
    "CFSv2", "SPEAR", "SEAS5", "SMYLE", "CanSIPS", "HTESSEL", "HUC-06",
    "Europe", "European", "North America", "North American", "United States",
    "Tennessee Valley", "Alpine", "Limpopo", "Pacific", "Atlantic", "Gulf of Mexico",
)


def latex_escape_unicode(text: str) -> str:
    out = text
    for ch, rep in UNICODE_TO_LATEX.items():
        out = out.replace(ch, rep)
    return out


def normalize_journal_title(title: str) -> str:
    cleaned = latex_escape_unicode(title.strip())
    return JOURNAL_CASE_NORMALIZATIONS.get(cleaned, cleaned)


def protect_title_acronyms(title: str) -> str:
    out = latex_escape_unicode(title.replace("\n", " ").strip())
    for tok in TITLE_PROTECT_TOKENS:
        # Only wrap if not already wrapped in braces
        out = re.sub(rf"(?<!\{{)\b{re.escape(tok)}\b(?!\}})", "{" + tok + "}", out)
    return out


def format_author_name(given: str, family: str) -> str:
    fam = latex_escape_unicode(family.strip())
    giv = latex_escape_unicode(given.strip())
    if any(cs.lower() in fam.lower() for cs in COMPOUND_SURNAMES) and not fam.startswith("{"):
        fam = "{" + fam + "}"
    return f"{fam}, {giv}" if giv else fam


def split_display_name(display_name: str) -> tuple[str, str]:
    dn = latex_escape_unicode(display_name.strip())
    for cs in COMPOUND_SURNAMES:
        cs_esc = latex_escape_unicode(cs)
        if dn.endswith(" " + cs_esc):
            given = dn[: -(len(cs_esc) + 1)].strip()
            return given, cs_esc
    parts = dn.rsplit(" ", 1)
    if len(parts) == 2:
        return parts[0], parts[1]
    return "", dn


def _http_get_json(url: str, user_agent: str, timeout: float = 12.0) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_doi_metadata(doi: str, *, contact_email: str = "wangd@ornl.gov", timeout: float = 12.0) -> dict[str, Any]:
    """Fetch verified bibliographic metadata via CrossRef with automatic OpenAlex fallback."""
    clean_doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi.strip())
    ua = f"Water4EnergyPaperPipeline/1.0 (mailto:{contact_email})"

    # 1. Try CrossRef polite pool first
    try:
        m = _http_get_json(f"https://api.crossref.org/works/{clean_doi}", ua, timeout=timeout)["message"]
        authors = [format_author_name(a.get("given", ""), a.get("family", "")) for a in m.get("author", [])]
        yr = (m.get("published-print") or m.get("published-online") or m.get("issued", {})).get("date-parts", [[""]])[0][0]
        raw_title = (m.get("title") or [""])[0]
        raw_journal = (m.get("container-title") or [""])[0]
        raw_pages = m.get("page", m.get("article-number", "")) or ""
        return {
            "source": "crossref",
            "doi": clean_doi,
            "authors": authors,
            "year": str(yr),
            "title": protect_title_acronyms(raw_title),
            "journal": normalize_journal_title(raw_journal),
            "volume": str(m.get("volume", "") or ""),
            "number": str(m.get("issue", "") or ""),
            "pages": latex_escape_unicode(raw_pages).replace("-", "--").replace("----", "--"),
        }
    except (urllib.error.URLError, urllib.error.HTTPError, KeyError, TimeoutError):
        pass

    # 2. Automatic OpenAlex fallback
    w = _http_get_json(f"https://api.openalex.org/works/https://doi.org/{clean_doi}", ua, timeout=timeout)
    authors = []
    for auth in w.get("authorships", []):
        dn = (auth.get("author") or {}).get("display_name", "")
        if dn:
            giv, fam = split_display_name(dn)
            authors.append(format_author_name(giv, fam))
    src = (w.get("primary_location") or {}).get("source") or {}
    bib = w.get("biblio") or {}
    fp, lp = bib.get("first_page") or "", bib.get("last_page") or ""
    pages = f"{fp}--{lp}" if (fp and lp and fp != lp) else str(fp or "")
    return {
        "source": "openalex",
        "doi": clean_doi,
        "authors": authors,
        "year": str(w.get("publication_year", "") or ""),
        "title": protect_title_acronyms(w.get("title") or ""),
        "journal": normalize_journal_title(src.get("display_name", "") or ""),
        "volume": str(bib.get("volume") or ""),
        "number": str(bib.get("issue") or ""),
        "pages": pages,
    }


def format_bibtex_entry(key: str, meta: dict[str, Any]) -> str:
    lines = [
        f"@article{{{key},",
        f"  author  = {{{' and '.join(meta['authors'])}}},",
        f"  year    = {{{meta['year']}}},",
        f"  title   = {{{meta['title']}}},",
        f"  journal = {{{meta['journal']}}},",
    ]
    if meta.get("volume"):
        lines.append(f"  volume  = {{{meta['volume']}}},")
    if meta.get("number"):
        lines.append(f"  number  = {{{meta['number']}}},")
    if meta.get("pages"):
        lines.append(f"  pages   = {{{meta['pages']}}},")
    lines.append(f"  doi     = {{{meta['doi']}}}")
    lines.append("}")
    return "\n".join(lines)


@dataclass
class BibAuditResult:
    bib_path: str
    entry_count: int = 0
    duplicate_keys: list[str] = field(default_factory=list)
    missing_fields: list[str] = field(default_factory=list)
    tex_unsafe_lines: list[tuple[int, str]] = field(default_factory=list)
    non_ascii_lines: list[tuple[int, str]] = field(default_factory=list)
    doi_failures: list[tuple[str, str]] = field(default_factory=list)
    strict_ascii: bool = False

    @property
    def ok(self) -> bool:
        hard_fail = bool(self.duplicate_keys or self.missing_fields or self.tex_unsafe_lines or self.doi_failures)
        if self.strict_ascii and self.non_ascii_lines:
            return False
        return not hard_fail


def audit_bib_file(
    bib_path: str | Path,
    *,
    check_network: bool = False,
    strict_ascii: bool = False,
) -> BibAuditResult:
    p = Path(bib_path).expanduser().resolve()
    text = p.read_text(encoding="utf-8")
    res = BibAuditResult(bib_path=str(p), strict_ascii=strict_ascii)

    for lineno, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith("%"):
            continue
        if any(ch in TEX_UNSAFE_CHARS for ch in line):
            res.tex_unsafe_lines.append((lineno, line.strip()[:80]))
        if any(ord(ch) > 127 for ch in line):
            res.non_ascii_lines.append((lineno, line.strip()[:80]))

    seen: set[str] = set()
    entries = re.split(r"(?m)^(?=@[a-zA-Z]+\{)", text)
    for chunk in entries:
        m = re.match(r"@([a-zA-Z]+)\{([^,\s]+)\s*,", chunk)
        if not m:
            continue
        etype, key = m.group(1).lower(), m.group(2).strip()
        if etype in {"comment", "preamble", "string"}:
            continue
        res.entry_count += 1
        if key in seen:
            res.duplicate_keys.append(key)
        seen.add(key)

        has_author = bool(re.search(r"\bauthor\s*=", chunk, re.IGNORECASE))
        has_year = bool(re.search(r"\byear\s*=", chunk, re.IGNORECASE))
        has_title = bool(re.search(r"\btitle\s*=", chunk, re.IGNORECASE))
        if not (has_author and has_year and has_title):
            res.missing_fields.append(key)

        if check_network:
            dm = re.search(r"\bdoi\s*=\s*[\{\"]([^\}\"]+)[\}\"]", chunk, re.IGNORECASE)
            if dm:
                doi_val = dm.group(1).strip()
                try:
                    fetch_doi_metadata(doi_val)
                except Exception as exc:
                    res.doi_failures.append((key, f"{doi_val}: {exc}"))

    return res
