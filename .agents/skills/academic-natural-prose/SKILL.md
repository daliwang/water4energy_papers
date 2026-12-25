---
name: academic-natural-prose
description: >-
  Audits and rewrites scientific manuscripts (.tex or .md) to match natural,
  human-authored academic journal prose and target-journal formatting norms
  (abstract length, sentence rhythm, zero em-dash overuse, zero LLM hype verbs,
  flowing narrative paragraphs instead of italic-headline bullet lists, and
  clean typography without inline bold/monospace clutter). Use whenever drafting,
  polishing, or preparing a scientific paper, cover letter, or highlights file
  for journal submission—especially when prose feels dense, robotic, or
  AI-generated.
---

# Academic Natural-Prose & Journal-Alignment Skill

Use this skill whenever the user asks to polish, humanize, or align a scientific manuscript (`.tex` or `.md`), cover letter, or practical-implications section with the natural voice and formatting norms of a target peer-reviewed journal (e.g., Elsevier *Climate Services*, AMS *AIES*/*BAMS*/*JHM*, *WRR*, *HESS*, *Nature* family).

---

## End-to-End Workflow

### Step 1: Benchmark the Target Journal (When Starting a New Journal)
Before rewriting, confirm the target journal's concrete norms (via Guide for Authors + 2–3 recent published open-access articles):
1. **Abstract length & style** (typically 200–250 words; minimal numbers; no code tags or confidence-interval dumps).
2. **Special sections** (e.g., *Climate Services* requires *Highlights* [3–5 bullets, ≤ 85 chars each] and a plain-language *Practical Implications* section [~250–380 words] written in prose for decision-makers).
3. **Typography & section layout** (tables carry full scorecards/CIs; prose explains patterns, physical mechanisms, and operational meaning).

See [references/style_benchmarks.md](./references/style_benchmarks.md) for empirical benchmarks measured directly from published 2023–2025 articles.

### Step 2: Run the Deterministic Prose Audit Script
Always measure quantitative prose fingerprints **before** and **after** editing:

```bash
python3 <SKILL_DIR>/scripts/audit_prose.py <MANUSCRIPT_PATH>
```

For strict pre-submission gating (exits non-zero if any threshold fails):

```bash
python3 <SKILL_DIR>/scripts/audit_prose.py <MANUSCRIPT_PATH> --strict \
  --max-abstract-words 260 \
  --max-avg-sentence 27 \
  --max-long-sentence-pct 25 \
  --max-em-dashes 0 \
  --max-hype-per-1k 0.5 \
  --max-italic-lists 0
```

You can also pass `--benchmark-pdf <PUBLISHED_PDF>` to measure any published target-journal PDF alongside your draft.

### Step 3: Apply the Six Natural-Prose Rules (Zero Science Lost)

1. **Vary sentence rhythm; keep average sentence length ~20–26 words.**
   - Split 35–55 word compound sentences that stack semicolons, parentheticals, and trailing participial clauses (`"...while..., proving..., underscoring..."`).
   - Mix crisp 12–18 word topic/conclusion sentences with clear 20–28 word analytical sentences.
2. **Eliminate em-dash (`---` / `—`) overuse.**
   - Target `0` em-dashes in standard scientific prose (published climate-science articles average near `0.0 / 1k` words vs. `2–5 / 1k` in LLM drafts). Use commas, parentheses, colons, or a second sentence instead.
3. **Replace LLM-favored hype verbs with calm, plain scientific verbs.**
   - Avoid: *unlocks, cures, proves decisively, blueprint, pillars, breakthrough, high-leverage, recalibrated, underscores, taken together, thrives, sharpens, mirrors, vastly, catastrophic, exceptional, paramount, pivotal, harness, foster, delve, seamless, tapestry, actionable* (unless quoting a formal tier name in a table).
   - Prefer: *shows, indicates, suggests, finds, provides, improves, reduces, removes, confirms, remains, differs, compares, depends on, supports*.
   - Keep scientific humility: use measured transitions (*"However," "In contrast," "As a result," "These results suggest that..."*) rather than press-release framing (*"Four findings decisively prove..."*).
4. **Write Results, Discussion, and Practical Implications as flowing narrative paragraphs.**
   - Replace repetitive numbered lists with italicized headlines (`1. \textit{Claim.} ... 2. \textit{Claim.} ...`) with natural prose paragraphs led by clear topic sentences (e.g., *"Table 3 compares winter and summer skill across land-surface models..."*).
   - Reserve `\begin{enumerate}` strictly for explicit research questions or genuine step-by-step protocols.
5. **Strip non-journal formatting clutter from prose.**
   - Remove all inline `\textbf{}` bold emphasis from narrative paragraphs (keep bold strictly for table headers, significant table entries, and CRediT author names).
   - Remove `\texttt{}` monospace code tags for model names, lead windows, and standard variables in prose and captions; write them in plain roman text (e.g., `GFDL-SPEAR`, `subsurface runoff`, `November-initialized 1-season lead`).
6. **Let Tables and Figures carry exhaustive scorecards and confidence intervals.**
   - State the physical pattern and 1–2 anchor headline numbers in prose, then direct the reader to the relevant Table or Figure for full multi-site CIs and $q$-values.
   - Keep every exact number, CI, $p$-/$q$-value, table cell, figure, equation, and citation 100% scientifically unchanged.

### Step 4: Re-Audit, Compile, and Visually Verify
1. Re-run `audit_prose.py --strict` and verify all gates pass.
2. Compile the LaTeX PDF (`pdflatex` + `bibtex` + `pdflatex` × 2) with `0` errors, `0` undefined citations/references, and `0` `Overfull \hbox` warnings.
3. Verify **1-to-1 citation parity** against `.bib` and check compound author surnames (e.g., `{Bruno Soares}, M.`).
4. Visually inspect the rendered title/abstract page (ensure Keywords do not orphan onto the next page) and the first page of Practical Implications / Results.
5. Always save revisions **non-destructively** (e.g., `manuscript_v5/`, never overwriting previous version folders) and generate a `latexdiff` PDF comparing before vs. after.
