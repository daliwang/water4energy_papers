# Revision Changelog: `v3` → `v4` (Elsevier *Climate Services* Journal-Style Alignment)

**Date:** December 24, 2026  
**Scope:** Non-destructive editorial, structural, and typographic alignment of `v3` to published 2023–2025 Elsevier *Climate Services* journal norms (`manuscript_v3/` and `submission_package_v3/` preserved completely untouched). **Zero scientific conclusions, datasets, tables, figures, or citations were altered.**

## Summary of Editorial Improvements (`v3` → `v4`)

1. **Abstract Aligned to Published *Climate Services* Range (163–290 words):**
   - Trimmed from **572 words** (151 numbers, 10 `\texttt{}` code tags) to **259 words** (29 numeric tokens including dates/leads; ~8 headline skill values) with zero monospace tags or confidence-interval bracket chains.
2. **Practitioner-Native *Practical Implications* Section:**
   - Condensed from **652 words** (127 numbers / 19.5% numeric density, 16 `\texttt{}` tags, dense statistical shorthand like `BSS_lo`, `iREV`, `EMOS`, `HCDN-6`) to **370 words** (14 numbers / 3.8% density) written in plain, prescriptive decision-maker prose matching published *Climate Services* norms.
3. **Publication-Grade Typography & Narrative Flow Across Sections 1–6:**
   - Eliminated **100% of inline `\textbf{}` bold emphasis** in running narrative paragraphs (**64 → 0**; boldface retained strictly for table headers, significant table cells, and CRediT author names).
   - Eliminated **100% of `\texttt{}` monospace code tokens** across the entire manuscript (**377 → 0**), replacing code identifiers with clean journal-standard names (e.g., `NMME-Hydro3`, `NMME-MME5`, `NMME-ALL`, `GFDL-SPEAR`, *subsurface runoff*).
   - Reduced main-body prose from **7,900 → 6,291 words** (**29 → 26 preprint pages**) and Results numeric density from **25.7% (858 numbers) → 16.2% (388 numbers)**, Discussion from **12.2% → 4.5%**, and Conclusions from **18.3% → 6.6%**, letting **Tables 1–6** and **Figures 1–5** carry every exact site-by-site score, confidence interval, and BH-FDR $q$-value cleanly.
   - Replaced the single 190-word run-on concluding sentence with two crisp, readable concluding paragraphs.
4. **Refined Elsevier Highlights (`Highlights_v4.txt`):**
   - Smoothed bullets 3 and 4 for general *Climate Services* readership (`HCDN-6` → `where ERA5-only scores inflate`; `SPEAR JJA T` → `SPEAR summer heat`), maintaining 5 bullets at 78–80 characters each (strictly ≤ 85 characters).
5. **100% Scientific & Reproducibility Parity Preserved:**
   - Identical 6 tables, 5 300-DPI figures (`../figures_v3/fig*.png`), 58/58 CrossRef-verified bibliography (`references_v4.bib`), author ORCIDs/divisions, CRediT taxonomy, full ORNL/DOE UT-Battelle disclaimer, and live Zenodo DOI (`10.5281/zenodo.25589822`) + Constellation DOI (`10.13139/ORNLNCCS/3398576`).
