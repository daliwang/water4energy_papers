# Revision Changelog: `v4` → `v5` (Natural-Prose Human Voice Pass)

**Date:** December 25, 2026  
**Scope:** Non-destructive natural-prose rewrite pass applied using the new workspace **Academic Natural-Prose** skill (`.agents/skills/academic-natural-prose/`), benchmarked directly against published 2023–2025 Elsevier *Climate Services* articles (`Chinyoka & Steeneveld, 2023`, Vol. 30; `Willis et al., 2024`, Vol. 33; `Linés & Werner, 2025`, Vol. 39). **All prior versions (`v1`–`v4`) remain untouched, and 100% of quantitative findings, tables, figures, equations, and citations are preserved.**

## Quantitative Prose Improvements (`v4` → `v5`)

| Metric | Published *Climate Services* | `v4` (Before) | `v5` (Natural Prose) |
|---|---:|---:|---:|
| Abstract words | 163–290 (~250 guide) | 259 | **250** (all 6 keywords on Page 2) |
| Practical Implications | 250–380 w, continuous prose | 370 w (numbered 4-item list) | **390 w** (3 flowing prose paragraphs) |
| Average sentence length | 25.0–29.7 words | 35.2 words | **26.3 words** |
| Long sentences (≥ 35 w) | 16.1%–29.9% | 45.7% | **21.8%** |
| Em-dashes (`---` / `—`) | 0.0 / 1k words | 20 (3.08 / 1k w) | **0** (0.0 / 1k w) |
| LLM hype / rhetoric words | 0.09–0.27 / 1k words | 29 (4.47 / 1k w) | **0** (0.0 / 1k w) |
| Inline `\textbf{}` / `\texttt{}` | 0 / 0 | 0 / 0 | **0 / 0** |
| Italic-lead bullet lists | 0 | 17 items (6 lists) | **0** (flowing paragraphs) |

## Specific Changes Made
1. **Sentence Rhythm:** Split 40–110 word stacked sentences across the Abstract, Practical Implications, Section 2 (USGS gauge list and NMME description), Section 3 (verification setup), Section 4 (Results), and Section 5 (Discussion) into clear, varied 14–28 word sentences.
2. **Removed All Em-Dashes (`20 → 0`):** Replaced parenthetical em-dash asides with commas, parentheses, colons, or clean follow-up sentences.
3. **Removed All Hype / LLM-Favored Verbs (`29 → 0`):** Replaced *unlocks, cures, proves, decisively, blueprint, pillars, high-leverage, recalibrated, underscores, taken together, vastly, catastrophic, sharpens, mirrors, nuance* with plain scientific verbs (*shows, indicates, provides, yields, improves, removes, remains, compares*). Also updated `Highlights_v5.txt` (`proves → shows`, `unlocks → yields`, `cure → remove`; 5 bullets, 74–80 chars).
4. **Replaced Repetitive Italic-Lead Bullet Templates (`17 → 0`):** Converted Practical Implications, Section 2.3 (NMME overview), and Sections 4.2–4.4 (Results) into continuous, naturally transitioning academic prose paragraphs.
5. **Preserved 100% Scientific & Submission Parity:** Identical Tables 1–6, Figures 1–5 (`../figures_v3/fig*.png`), 58/58 CrossRef-verified bibliography (`references_v5.bib`), author ORCIDs/divisions, CRediT roles, full ORNL/DOE notice, and live Zenodo DOI (`10.5281/zenodo.25589822`) + Constellation DOI (`10.13139/ORNLNCCS/3398576`).
