---
name: academic-natural-prose
description: >-
  Audits and rewrites scientific manuscripts (.tex or .md) to match natural,
  human-authored academic journal prose, disciplined main-text complexity
  budgets, and target-journal formatting norms (abstract length, sentence
  rhythm, zero em-dash overuse, zero LLM hype verbs, flowing narrative
  paragraphs instead of italic-headline bullet lists, clean typography without
  inline bold/monospace clutter, acronym & numeric-density caps, and zero
  revision scar-tissue). Use whenever drafting, pruning, polishing, or
  preparing a scientific paper, supplementary material, cover letter, or
  highlights file for journal submission.
---

# Academic Natural-Prose, De-Scar & Journal-Alignment Skill

Use this skill whenever the user asks to simplify, de-scar, polish, humanize, or align a scientific manuscript (`.tex` or `.md`), supplementary material, cover letter, or practical-implications section with the natural voice and formatting norms of a target peer-reviewed journal (e.g., Elsevier *Climate Services*, AMS *AIES*/*BAMS*/*JHM*, *WRR*, *HESS*, *Nature* family).

---

## End-to-End Workflow

### Step 1: Benchmark the Target Journal & Complexity Contract
Before rewriting, confirm the target journal's concrete norms (via Guide for Authors + 2–3 recent published open-access articles):
1. **Abstract length & style** (typically 200–250 words; minimal numbers; no code tags or confidence-interval dumps).
2. **Special sections** (e.g., *Climate Services* requires *Highlights* [3–5 bullets, ≤ 85 chars each] and a plain-language *Practical Implications* section [~250–380 words] written in continuous prose for decision-makers).
3. **Main-Text Complexity Budget** (prevents adversarial-review bloat):
   - **Unique ALL-CAPS acronyms/codes in main prose:** ≤ 35–40 (typical published *Climate Services* articles use ~25–35).
   - **Prose numeric density:** ≤ 115–120 numbers per 1,000 words (let Tables, Figures, and Supplementary Material carry exhaustive scorecards).
   - **Revision scar-tissue hits:** `0` (never leak internal critique IDs like `C1`–`C10`, never narrate bugs from obsolete prior drafts, and never leave code-style underscores like `NMME_MME_ALL` in prose, captions, or figure titles).

See [references/style_benchmarks.md](./references/style_benchmarks.md) for empirical benchmarks measured directly from published 2023–2025 articles.

### Step 2: Run the Deterministic Prose & Complexity Audit Script
Always measure quantitative prose and complexity fingerprints **before** and **after** editing:

```bash
python3 <SKILL_DIR>/scripts/audit_prose.py <MANUSCRIPT_PATH>
```

For strict pre-submission gating (exits non-zero if any voice, complexity, or scar-tissue gate fails):

```bash
python3 <SKILL_DIR>/scripts/audit_prose.py <MANUSCRIPT_PATH> --strict \
  --max-abstract-words 260 \
  --max-avg-sentence 27 \
  --max-long-sentence-pct 25 \
  --max-em-dashes 0 \
  --max-hype-per-1k 0.5 \
  --max-italic-lists 0 \
  --max-acronyms 40 \
  --max-numbers-per-1k 120 \
  --max-scar-hits 0
```

You can also pass `--benchmark-pdf <PUBLISHED_PDF>` to measure any published target-journal PDF alongside your draft.

### Step 3: Apply the Fresh-Reader "De-Scar" Pruning Pass (Before Sentence Polish)
Sentence-level polishing cannot cure structural cognitive overload. Before polishing wording, read every paragraph, table row, and figure panel as an editor who **never saw earlier drafts or Co-Scientist reviews**:
1. **Delete or move prior-draft scar tissue to SI:** Remove comparisons against retired sampling schemes, obsolete straw-man models, legacy gauge subsets, and internal debugging anecdotes.
2. **Route secondary sensitivity checks to `Supplementary_Material.pdf`:** Move block-length/fold sweeps, redundant companion metrics differing by `< 0.01`, full multi-regime matrices, and illustrative synthetic utility matrices into SI, cited cleanly in one main-text clause.
3. **Collapse redundant acronyms:** Spell out single-use or technical shorthand in natural prose (e.g., write *"cross-validation"*, *"land-surface model"*, *"area-weighted"*, *"August--October"*, *"reliability and resolution"*, *"rainfall-to-streamflow regression"* instead of stacking extra ALL-CAPS codes).
4. **Audit Figure Artwork Too:** Check figure titles, axis labels, and legends for leaked critique tags (`C8`), hype words (`Breakthrough`), legacy subsets, or underscore variable names.

### Step 4: Apply the Six Natural-Prose Rules (Zero Science Lost)

1. **Vary sentence rhythm; keep average sentence length ~20–26 words.**
   - Split 35–55 word compound sentences that stack semicolons, parentheticals, and trailing participial clauses.
   - Mix crisp 12–18 word topic/conclusion sentences with clear 20–28 word analytical sentences.
2. **Eliminate em-dash (`---` / `—`) overuse.**
   - Target `0` em-dashes in standard scientific prose. Use commas, parentheses, colons, or a second sentence instead.
3. **Replace LLM-favored hype verbs with calm, plain scientific verbs.**
   - Avoid: *unlocks, cures, proves decisively, blueprint, pillars, breakthrough, high-leverage, recalibrated, underscores, taken together, thrives, sharpens, mirrors, vastly, catastrophic, exceptional, paramount, pivotal, harness, foster, delve, seamless, tapestry, robust, actionable* (unless quoting a formal tier name in a table).
   - Prefer: *shows, indicates, suggests, finds, provides, improves, reduces, removes, confirms, remains, differs, compares, depends on, supports*.
4. **Write Results, Discussion, and Practical Implications as flowing narrative paragraphs.**
   - Replace repetitive numbered lists with italicized headlines (`1. \textit{Claim.} ...`) with natural paragraphs opened by clear topic sentences.
   - Reserve `\begin{enumerate}` strictly for explicit research questions or genuine step-by-step protocols.
5. **Strip non-journal formatting clutter from prose.**
   - Remove inline `\textbf{}` bold emphasis from narrative paragraphs (keep bold strictly for table headers, significant table entries, and CRediT author names).
   - Remove `\texttt{}` monospace code tags for model names, lead windows, and standard variables in prose and captions.
6. **Let Tables, Figures, and SI carry exhaustive scorecards and confidence intervals.**
   - State the physical pattern and 1–2 anchor headline numbers in prose, then direct the reader to the relevant Table, Figure, or Supplementary Table for full CIs and $q$-values.

### Step 5: Re-Audit, Compile, and Visually Verify
1. Re-run `audit_prose.py --strict` and verify all voice, complexity, and scar-tissue gates pass.
2. Compile both `main.tex` and `supplement.tex` (`pdflatex` + `bibtex` + `pdflatex` × 2) with `0` errors, `0` undefined citations/references, and `0` `Overfull \hbox` warnings.
3. Verify **1-to-1 citation parity** against `.bib` and verify compound author surnames (e.g., `{Bruno Soares}, M.`).
4. Visually inspect the rendered title/abstract page (ensure Keywords do not orphan onto the next page), key figure pages, and Supplementary Material pages.
5. Always save revisions **non-destructively** (`manuscript_v6/`, never overwriting previous version folders) and generate a `latexdiff` PDF comparing before vs. after.
