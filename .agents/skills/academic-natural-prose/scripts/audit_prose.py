#!/usr/bin/env python3
"""Deterministic Academic Natural-Prose, Complexity & De-Scar Auditor.

Measures quantitative prose voice, structural complexity, and revision
scar-tissue fingerprints on a LaTeX (.tex) or Markdown (.md) manuscript—and
optionally benchmarks them against published open-access PDFs.

Metrics checked:
  - Abstract word count & numeric density
  - Practical Implications word count & numeric density (if present)
  - Section-by-section word counts & numeric density
  - Average sentence length & % long sentences (>= 35 words)
  - Em-dash count & rate per 1,000 words
  - LLM-favored hype / dramatic rhetoric word hits (with exact line numbers)
  - Inline \\textbf{} in narrative prose & \\texttt{} code tags across file
  - Italic-lead numbered/bulleted list items (\\item \\textit{...})
  - Unique ALL-CAPS acronyms/codes in main prose (cognitive-load budget)
  - Prose numeric density per 1,000 words
  - Revision scar-tissue hits (leaked C1..C10 critique IDs, meta-draft phrasing,
    code-style underscore tokens in text/tables/captions)
  - Optional --strict exit-code gate for CI / pre-submission checks
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

HYPE_PATTERNS: list[tuple[str, str]] = [
    ("unlock*", r"\bunlock(?:s|ed|ing)?\b"),
    ("blueprint*", r"\bblueprints?\b"),
    ("pillar*", r"\bpillars?\b"),
    ("decisively", r"\bdecisively\b"),
    ("crucially", r"\bcrucially\b"),
    ("breakthrough*", r"\bbreakthroughs?\b"),
    ("cure*", r"\bcures?\b|\bcured\b|\bcuring\b"),
    ("high-leverage", r"\bhigh[- ]leverage\b"),
    ("recalibrated", r"\brecalibrat(?:ed|ing|e)\b"),
    ("underscore*", r"\bunderscor(?:e|es|ed|ing)\b"),
    ("taken together", r"\btaken together\b"),
    ("thrive*", r"\bthriv(?:e|es|ed|ing)\b"),
    ("sharpen*", r"\bsharpen(?:s|ed|ing)?\b"),
    ("mirror*", r"\bmirror(?:s|ed|ing)?\b"),
    ("nuance*", r"\bnuances?\b"),
    ("proves/proving", r"\bprov(?:es|ing)\b"),
    ("vastly", r"\bvastly\b"),
    ("catastrophic", r"\bcatastrophic\b"),
    ("exceptional", r"\bexceptional(?:ly)?\b"),
    ("paramount", r"\bparamount\b"),
    ("pivotal", r"\bpivotal\b"),
    ("harness*", r"\bharness(?:es|ed|ing)?\b"),
    ("foster*", r"\bfoster(?:s|ed|ing)?\b"),
    ("delve*", r"\bdelv(?:e|es|ed|ing)\b"),
    ("seamless*", r"\bseamless(?:ly)?\b"),
    ("tapestry", r"\btapestry\b"),
    ("game-chang*", r"\bgame[- ]chang(?:er|ing)\b"),
    ("robust*", r"\brobust(?:ly|ness)?\b"),
    ("actionable", r"\bactionable\b"),
]

# Revision scar-tissue & leaked review/code identifiers checked across prose, tables, and captions
SCAR_TISSUE_PATTERNS: list[tuple[str, str]] = [
    ("leaked critique ID", r"\bC[1-9]\b|\bC1[0-5]\b|\bC\d+/C\d+\b"),
    ("meta-draft phrasing", r"\b(?:previous draft|earlier draft|prior draft|Pass\s+[123]|Co-Scientist|in v[1-6])\b"),
    ("legacy/obsolete tag", r"\blegacy\s+(?:three|3)[- ]gauge\b|\b7[- ]day midpoint\b"),
    ("code underscore token", r"\b(?:NMME|HCDN|ERA5|USGS|CPC)_[A-Za-z0-9_]+\b"),
]

# Standard geographic, Roman-numeral, statistical, and boilerplate tokens excluded from acronym budget
ACRONYM_IGNORE = {
    "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
    "USA", "US", "UK", "EU", "TN", "VA", "AL", "NC", "GA", "KY", "MS",
    "UTC", "PDF", "URL", "DOI", "ORNL", "DOE", "LLC", "OK", "ID", "NO",
    "CI", "SD", "SE", "SI", "NS", "NA", "KM", "MM",
    "ABSTRACT", "ARTICLE", "INFO", "CC", "BY-NC-ND",
}

# Sentences containing abbreviations shouldn't split falsely
ABBREV_RE = re.compile(
    r"\b(?:Fig|Figs|Eq|Eqs|Ref|Refs|Sec|Tab|al|vs|etc|e\.g|i\.e|Dr|Prof|St|U\.S|No|Vol|approx)\.",
    re.I,
)


def strip_latex_prose(s: str) -> str:
    s = re.sub(r"(?<!\\)%.*", "", s)
    s = re.sub(r"\\begin\{table\*?\}.*?\\end\{table\*?\}", " ", s, flags=re.S)
    s = re.sub(r"\\begin\{figure\*?\}.*?\\end\{figure\*?\}", " ", s, flags=re.S)
    s = re.sub(r"\\begin\{equation\*?\}.*?\\end\{equation\*?\}", " ", s, flags=re.S)
    s = re.sub(r"\\(?:sub)*section\*?\{[^}]*\}", "\n", s)
    s = re.sub(r"\\cite[a-zA-Z*]*\s*(?:\[[^\]]*\]\s*)*\{[^}]*\}", " ", s)
    s = re.sub(r"\\(ref|label|url|texttt|textbf|textit|emph|mathrm|text)\{([^}]*)\}", r" \2 ", s)
    s = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{[^}]*\})?", " ", s)
    s = re.sub(r"[{}$~\\]", " ", s)
    s = re.sub(r"[ \t]+", " ", s)
    return re.sub(r"\n+", "\n", s).strip()


def split_sentences(clean_text: str) -> list[str]:
    out: list[str] = []
    for block in clean_text.split("\n"):
        block = block.strip()
        if not block:
            continue
        masked = ABBREV_RE.sub(lambda m: m.group(0).replace(".", "<DOT>"), block)
        raw = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", masked)
        out.extend(x.replace("<DOT>", ".").strip() for x in raw if len(x.split()) >= 4)
    return out


def extract_unique_acronyms(clean_text: str) -> list[str]:
    toks = re.findall(r"\b[A-Z]{2,}(?:-[A-Z0-9]+)*[0-9]*\b", clean_text)
    return sorted({t for t in toks if t not in ACRONYM_IGNORE})


def count_hype_in_lines(lines: list[str], ignore_tables: bool = True) -> dict[str, list[int]]:
    hits: dict[str, list[int]] = {}
    in_table = False
    in_fig = False
    in_backmatter = False
    for idx, raw in enumerate(lines, 1):
        line = re.sub(r"(?<!\\)%.*", "", raw)
        if re.search(r"\\begin\{table", line):
            in_table = True
        if re.search(r"\\begin\{figure", line):
            in_fig = True
        if re.search(r"\\section\*\{(?:CRediT|Declaration|Data and code|Acknowledgments)", line):
            in_backmatter = True
        if ignore_tables and (in_table or in_fig or in_backmatter):
            if re.search(r"\\end\{table", line):
                in_table = False
            if re.search(r"\\end\{figure", line):
                in_fig = False
            continue
        if re.search(r"\\end\{table", line):
            in_table = False
        if re.search(r"\\end\{figure", line):
            in_fig = False
        for label, pat in HYPE_PATTERNS:
            for _ in re.finditer(pat, line, re.I):
                hits.setdefault(label, []).append(idx)
    return hits


def count_scar_tissue_in_lines(lines: list[str]) -> dict[str, list[int]]:
    """Scan main prose, tables, and figure captions (excluding comments/paths/refs) for scar tissue."""
    hits: dict[str, list[int]] = {}
    in_backmatter = False
    for idx, raw in enumerate(lines, 1):
        line = re.sub(r"(?<!\\)%.*", "", raw)
        if re.search(r"\\section\*\{(?:CRediT|Declaration|Data and code|Acknowledgments)|\\bibliography\{", line):
            in_backmatter = True
        if in_backmatter:
            continue
        # Mask LaTeX labels, refs, citations, and includegraphics file paths
        masked = re.sub(r"\\(?:label|ref|eqref|cite[a-zA-Z*]*|includegraphics|url|bibliography)(?:\[[^\]]*\])?\{[^}]*\}", " ", line)
        for label, pat in SCAR_TISSUE_PATTERNS:
            flags = 0 if label in ("leaked critique ID", "code underscore token") else re.I
            for _ in re.finditer(pat, masked, flags):
                hits.setdefault(label, []).append(idx)
    return hits


def audit_tex(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    lines = raw.splitlines()

    # Abstract
    m_abs = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", raw, re.S)
    abs_raw = m_abs.group(1) if m_abs else ""
    abs_clean = strip_latex_prose(abs_raw)
    abs_words = len(abs_clean.split())
    abs_nums = len(re.findall(r"[+-]?\d+(?:\.\d+)?%?", abs_clean))

    # Practical implications (if present)
    m_pi = re.search(
        r"\\section\*?\{Practical [Ii]mplications\}(.*?)(?=\\section\*?\{)",
        raw,
        re.S,
    )
    pi_clean = strip_latex_prose(m_pi.group(1)) if m_pi else ""
    pi_words = len(pi_clean.split())
    pi_nums = len(re.findall(r"[+-]?\d+(?:\.\d+)?%?", pi_clean))

    # Main prose (Abstract + Body before CRediT/Acknowledgments/Bibliography)
    body_start = raw.find("\\begin{abstract}")
    if body_start < 0:
        body_start = raw.find("\\begin{document}")
    body_end_m = re.search(
        r"\\section\*\{(?:CRediT|Declaration of competing|Data and code|Acknowledgments)|\\bibliography\{",
        raw,
    )
    body_raw = raw[max(0, body_start) : (body_end_m.start() if body_end_m else len(raw))]
    body_no_tab_fig = re.sub(r"\\begin\{table\*?\}.*?\\end\{table\*?\}", " ", body_raw, flags=re.S)
    body_no_tab_fig = re.sub(r"\\begin\{figure\*?\}.*?\\end\{figure\*?\}", " ", body_no_tab_fig, flags=re.S)
    # Remove frontmatter macro lines between \end{abstract} and \section
    body_prose_raw = re.sub(r"\\begin\{keyword\}.*?\\end\{frontmatter\}", " ", body_no_tab_fig, flags=re.S)
    body_prose_raw = re.sub(r"\\begin\{highlights\}.*?\\end\{highlights\}", " ", body_prose_raw, flags=re.S)

    em_dashes = len(re.findall(r"---|—", body_prose_raw))
    inline_textbf = len(re.findall(r"\\textbf\{", body_prose_raw))
    all_texttt = len(re.findall(r"\\texttt\{", raw))
    list_blocks = len(re.findall(r"\\begin\{(?:enumerate|itemize)\}", body_prose_raw))
    italic_list_items = len(re.findall(r"\\item\s+\\(?:textit|emph)\{", body_prose_raw))

    prose_clean = strip_latex_prose(body_prose_raw)
    prose_words = len(prose_clean.split())
    prose_nums = len(re.findall(r"[+-]?\d+(?:\.\d+)?%?", prose_clean))
    prose_nums_per_1k = 1000.0 * prose_nums / max(1, prose_words)
    acronyms = extract_unique_acronyms(prose_clean)

    sents = split_sentences(prose_clean)
    sent_lens = [len(s.split()) for s in sents]
    avg_sent = sum(sent_lens) / max(1, len(sent_lens))
    long_sent_pct = 100.0 * sum(1 for n in sent_lens if n >= 35) / max(1, len(sent_lens))
    max_sent = max(sent_lens) if sent_lens else 0

    hype_hits = count_hype_in_lines(lines, ignore_tables=True)
    hype_total = sum(len(v) for v in hype_hits.values())
    hype_per_1k = 1000.0 * hype_total / max(1, prose_words)

    scar_hits = count_scar_tissue_in_lines(lines)
    scar_total = sum(len(v) for v in scar_hits.values())

    # Section breakdown
    sec_rows = []
    after_abs = raw.split("\\end{frontmatter}", 1)[-1]
    after_abs = re.split(
        r"\\section\*\{(?:CRediT|Declaration of competing|Data and code|Acknowledgments)|\\bibliography\{",
        after_abs,
    )[0]
    parts = re.split(r"(\\section\*?\{[^}]+\})", after_abs)
    for i in range(1, len(parts), 2):
        title = re.search(r"\{([^}]+)\}", parts[i]).group(1)
        c = strip_latex_prose(parts[i + 1])
        w = len(c.split())
        n = len(re.findall(r"[+-]?\d+(?:\.\d+)?%?", c))
        sec_rows.append({"section": title, "words": w, "numbers": n, "num_pct": round(100.0 * n / max(1, w), 1)})

    return {
        "file": str(path),
        "prose_words": prose_words,
        "prose_numbers": prose_nums,
        "prose_numbers_per_1k": round(prose_nums_per_1k, 1),
        "unique_acronyms": len(acronyms),
        "acronym_list": acronyms,
        "abstract_words": abs_words,
        "abstract_numbers": abs_nums,
        "practical_implications_words": pi_words,
        "practical_implications_numbers": pi_nums,
        "sentence_count": len(sents),
        "avg_sentence_words": round(avg_sent, 1),
        "long_sentence_35plus_pct": round(long_sent_pct, 1),
        "max_sentence_words": max_sent,
        "em_dashes": em_dashes,
        "em_dashes_per_1k": round(1000.0 * em_dashes / max(1, prose_words), 2),
        "inline_textbf_prose": inline_textbf,
        "all_texttt": all_texttt,
        "list_blocks": list_blocks,
        "italic_lead_list_items": italic_list_items,
        "hype_total": hype_total,
        "hype_per_1k": round(hype_per_1k, 2),
        "hype_hits": hype_hits,
        "scar_total": scar_total,
        "scar_hits": scar_hits,
        "sections": sec_rows,
    }


def audit_pdf_benchmark(path: Path) -> dict[str, Any]:
    import pypdf

    pdf = pypdf.PdfReader(str(path))
    full = "\n".join(p.extract_text() or "" for p in pdf.pages)
    body = re.split(r"(?m)^References\b", full)[0]
    clean = re.sub(r"\s+", " ", body).strip()
    words = len(clean.split())
    nums = len(re.findall(r"[+-]?\d+(?:\.\d+)?%?", clean))
    acronyms = extract_unique_acronyms(clean)
    sents = split_sentences(clean)
    lens = [len(s.split()) for s in sents]
    em = len(re.findall(r"—|\s--\s", body))
    hype = {}
    for lbl, pat in HYPE_PATTERNS:
        c = len(re.findall(pat, body, re.I))
        if c:
            hype[lbl] = c
    htot = sum(hype.values())
    return {
        "file": path.name,
        "pages": len(pdf.pages),
        "body_words": words,
        "numbers_per_1k": round(1000.0 * nums / max(1, words), 1),
        "unique_acronyms": len(acronyms),
        "avg_sentence_words": round(sum(lens) / max(1, len(lens)), 1),
        "long_sentence_35plus_pct": round(100.0 * sum(1 for x in lens if x >= 35) / max(1, len(lens)), 1),
        "em_dashes": em,
        "hype_total": htot,
        "hype_per_1k": round(1000.0 * htot / max(1, words), 2),
        "hype_hits": hype,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit academic manuscript natural-prose & complexity metrics.")
    ap.add_argument("manuscript", type=Path, help="Path to .tex or .md manuscript")
    ap.add_argument("--benchmark-pdf", type=Path, action="append", default=[], help="Optional published journal PDF(s) to compare")
    ap.add_argument("--json", action="store_true", help="Print JSON output")
    ap.add_argument("--strict", action="store_true", help="Exit non-zero if any gate fails")
    ap.add_argument("--max-abstract-words", type=int, default=260)
    ap.add_argument("--max-pi-words", type=int, default=400)
    ap.add_argument("--max-avg-sentence", type=float, default=27.0)
    ap.add_argument("--max-long-sentence-pct", type=float, default=25.0)
    ap.add_argument("--max-em-dashes", type=int, default=0)
    ap.add_argument("--max-hype-per-1k", type=float, default=0.5)
    ap.add_argument("--max-inline-textbf", type=int, default=0)
    ap.add_argument("--max-texttt", type=int, default=0)
    ap.add_argument("--max-italic-lists", type=int, default=0)
    ap.add_argument("--max-acronyms", type=int, default=40)
    ap.add_argument("--max-numbers-per-1k", type=float, default=120.0)
    ap.add_argument("--max-scar-hits", type=int, default=0)
    ap.add_argument("--max-prose-words", type=int, default=0, help="Optional max main-text prose words (0 = disabled)")
    args = ap.parse_args()

    res = audit_tex(args.manuscript)
    benchmarks = [audit_pdf_benchmark(p) for p in args.benchmark_pdf]

    failures: list[str] = []
    if res["abstract_words"] > args.max_abstract_words:
        failures.append(f"Abstract words {res['abstract_words']} > {args.max_abstract_words}")
    if res["practical_implications_words"] > args.max_pi_words:
        failures.append(f"Practical Implications words {res['practical_implications_words']} > {args.max_pi_words}")
    if res["avg_sentence_words"] > args.max_avg_sentence:
        failures.append(f"Avg sentence length {res['avg_sentence_words']} > {args.max_avg_sentence}")
    if res["long_sentence_35plus_pct"] > args.max_long_sentence_pct:
        failures.append(f"Long sentences (>=35w) {res['long_sentence_35plus_pct']}% > {args.max_long_sentence_pct}%")
    if res["em_dashes"] > args.max_em_dashes:
        failures.append(f"Em-dashes {res['em_dashes']} > {args.max_em_dashes}")
    if res["hype_per_1k"] > args.max_hype_per_1k:
        failures.append(f"Hype/LLM words {res['hype_per_1k']}/1k ({res['hype_total']} total) > {args.max_hype_per_1k}/1k")
    if res["inline_textbf_prose"] > args.max_inline_textbf:
        failures.append(f"Inline prose \\textbf {{}} {res['inline_textbf_prose']} > {args.max_inline_textbf}")
    if res["all_texttt"] > args.max_texttt:
        failures.append(f"\\texttt {{}} count {res['all_texttt']} > {args.max_texttt}")
    if res["italic_lead_list_items"] > args.max_italic_lists:
        failures.append(f"Italic-lead list items {res['italic_lead_list_items']} > {args.max_italic_lists}")
    if res["unique_acronyms"] > args.max_acronyms:
        failures.append(f"Unique prose acronyms {res['unique_acronyms']} > {args.max_acronyms}")
    if res["prose_numbers_per_1k"] > args.max_numbers_per_1k:
        failures.append(f"Prose numeric density {res['prose_numbers_per_1k']}/1k > {args.max_numbers_per_1k}/1k")
    if res["scar_total"] > args.max_scar_hits:
        failures.append(f"Revision scar-tissue hits {res['scar_total']} > {args.max_scar_hits}")
    if args.max_prose_words > 0 and res["prose_words"] > args.max_prose_words:
        failures.append(f"Main prose words {res['prose_words']} > {args.max_prose_words}")

    res["strict_failures"] = failures
    if args.json:
        print(json.dumps({"manuscript": res, "benchmarks": benchmarks}, indent=2))
    else:
        print(f"=== ACADEMIC NATURAL-PROSE & COMPLEXITY AUDIT: {Path(res['file']).name} ===")
        print(f"  Prose words (Abstract + Body) : {res['prose_words']}")
        print(f"  Prose numeric density         : {res['prose_numbers']} numbers ({res['prose_numbers_per_1k']}/1k words)")
        print(f"  Unique prose acronyms/codes   : {res['unique_acronyms']} (cap <= {args.max_acronyms})")
        print(f"    -> {', '.join(res['acronym_list'])}")
        print(f"  Abstract                      : {res['abstract_words']} words ({res['abstract_numbers']} numbers)")
        if res["practical_implications_words"]:
            print(f"  Practical Implications        : {res['practical_implications_words']} words ({res['practical_implications_numbers']} numbers)")
        print(f"  Sentence rhythm               : avg {res['avg_sentence_words']} words | >=35w: {res['long_sentence_35plus_pct']}% | max: {res['max_sentence_words']}w ({res['sentence_count']} sents)")
        print(f"  Em-dashes (--- / —)           : {res['em_dashes']} ({res['em_dashes_per_1k']}/1k words)")
        print(f"  Inline \\textbf / All \\texttt  : {res['inline_textbf_prose']} / {res['all_texttt']}")
        print(f"  Lists / Italic-lead items     : {res['list_blocks']} / {res['italic_lead_list_items']}")
        print(f"  Hype / LLM-favored words      : {res['hype_total']} ({res['hype_per_1k']}/1k words)")
        if res["hype_hits"]:
            for k, lns in sorted(res["hype_hits"].items()):
                print(f"    - {k:18s}: {len(lns)}x (lines {lns[:8]})")
        print(f"  Revision scar-tissue hits     : {res['scar_total']}")
        if res["scar_hits"]:
            for k, lns in sorted(res["scar_hits"].items()):
                print(f"    - {k:22s}: {len(lns)}x (lines {lns[:8]})")
        if res["sections"]:
            print("  Sections:")
            for s in res["sections"]:
                print(f"    - {s['section'][:44]:44s}: {s['words']:4d} w | {s['numbers']:3d} nums ({s['num_pct']:4.1f}%)")
        if benchmarks:
            print("\n  Published PDF Benchmarks:")
            for b in benchmarks:
                print(
                    f"    - {b['file']:30s}: avg {b['avg_sentence_words']}w | >=35w: {b['long_sentence_35plus_pct']}% | "
                    f"em={b['em_dashes']} | hype={b['hype_per_1k']}/1k | acr={b['unique_acronyms']} | nums={b['numbers_per_1k']}/1k"
                )
        if failures:
            print("\n  STRICT GATES FAILED:")
            for f in failures:
                print(f"    [FAIL] {f}")
        else:
            print("\n  ALL STRICT NATURAL-PROSE & COMPLEXITY GATES PASSED!")

    return 1 if (args.strict and failures) else 0


if __name__ == "__main__":
    raise SystemExit(main())
