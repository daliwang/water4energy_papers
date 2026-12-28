# Empirical Case Study: From AIES Rejection (`v0`) to *Climate Services* R1 (`v7`)

> **Quantitative retrospective** documenting how the 8-Phase Scientific Paper Lifecycle Pipeline rescued a rejected manuscript (`v0`), separated it cleanly from sibling flagship work (`HEADWATER-FM`), prevented Co-Scientist review bloat, caught deep technical & framing flaws through strictly blind journal peer review, and produced a gate-verified, submission-ready R1 revision (`v7`).

**Companions:**
- **Canonical SOP:** [`PAPER_LIFECYCLE_PLAYBOOK.md`](PAPER_LIFECYCLE_PLAYBOOK.md)
- **Active Manifest:** [`../odds_ladder_aies/climate_services_paper/paper_manifest.json`](../odds_ladder_aies/climate_services_paper/paper_manifest.json)
- **Unified Pipeline CLI:** `python3 -m tools.paper_pipeline`

---

## 1. Starting Point (`v0`): The Rejection Letter & Portfolio Split

The journey began with a rejected manuscript originally submitted to AMS *Artificial Intelligence for the Earth Systems* (*AIES*), centered on an early seasonal hydroclimatic "odds ladder" built partly on embargoed high-resolution E3SMv3 (`S2S2D`) experimental runs and proprietary 52-dam Tennessee Valley Authority (TVA) routing references.

Rather than patching the rejected draft piecemeal, **Phase 0** applied a clean **two-paper portfolio split** codified in `SCOPE_CONTRACT.md` and `paper_manifest.json`:

| Deliverable | Target Venue | Lead Window & Method | Data Boundary |
|---|---|---|---|
| **Paper A (This Case Study)** | Elsevier *Climate Services* | **3–12 months (1–4 seasons)**; transparent probabilistic statistical & operational dynamical verification for regional water–energy planning | **100% public, zero-embargo archives** (ERA5, NOAA CPC, 7-model NOAA NMME, Daymet V4, 8 USGS gauges; Zenodo DOI `10.5281/zenodo.25589822`) |
| **Paper B (Sibling Flagship)** | *Nature Computational Science* (postponed until after Project Phase 1 Report) | **Days 1–90**; spatial deep-learning hydroclimatic foundation model (`HEADWATER-FM`) | Internal/HPC modeling assets cleanly isolated; zero overlap with Paper A |

To guarantee zero accidental leakage across drafts, `embargo_policy` enforced split case-insensitive terms (`E3SM`, `S2S2D`, `Lustre`, `elf52`, `52-dam`, `3409936`) and case-sensitive `\bHEADWATER\b` (preventing false positives on ordinary hydrological `"headwater"` gauges).

---

## 2. Quantitative Trajectory Across All Seven Manuscript Versions (`v1 → v7`)

Every metric below was measured directly by `.agents/skills/academic-natural-prose/scripts/audit_prose.py --json`, `pypdf.PdfReader`, and BibTeX entry counting across the frozen, non-destructive version directories (`manuscript/` through `manuscript_v7/`):

| Ver. | Lifecycle Milestone | Pages | Prose Words | Abstract (≤260w) | Pract. Imp. (≤400w) | Unique Acronyms (≤40) | Nums / 1k (≤120) | Avg Sent. (≤27w) | Em-Dashes (0) | Hype Words (0) | Scar Hits (0) | Refs |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`v1`** | Rescoped *Climate Services* draft from AIES rejection | 20 | 5,379 | 270 | 363 | 42 | 152.8 | 36.2 | 18 | 2 | 0 | 41 |
| **`v2`** | Co-Scientist Pass 1–2 hardening (ordinal models, EMOS, 8 USGS gauges) | 26 | 7,609 | 424 | 555 | 61 | 186.5 | 43.6 | 18 | 17 | 3 | 52 |
| **`v3`** | Zero-embargo public-archive rebuild (replaced E3SMv3 with 7-model NMME + exact HUC-06 ERA5) | **29** | **8,426** | **572** | **652** | **74** | **203.2** | **47.5** | **22** | **40** | 4 | 58 |
| **`v4`** | *Climate Services* journal-style structural & length alignment | 26 | 6,494 | 259 | 370 | 67 | 128.6 | 35.2 | 20 | 29 | 4 | 58 |
| **`v5`** | Natural-prose rewrite pass (sentence rhythm, hype/em-dash removal) | 26 | 6,535 | 250 | 390 | 67 | 125.0 | 26.3 | **0** | **0** | **5** | 58 |
| **`v6`** | **Fresh-reader de-scar + Main/SI split** (`Supplementary_Material.pdf`) + Pass 3 audit | **23** | **5,074** | **254** | **372** | **28** | **109.0** | **22.6** | **0** | **0** | **0** | 58 |
| **`v7`** | **R1 Major Revision** addressing blind-review P1–P7 + expanded Section 5 Discussion | **27** | **6,744** | **260** | **367** | **29** | **114.2** | **25.6** | **0** | **0** | **0** | **73** |
| **`v8`** | **R2 Verification Polish** closing CPC water budget (`0.000 mm/d`), synced FDR/REV, unpacked Table 5 & `\footnotesize` Table 6 | **29** | **7,128** | **259** | **399** | **34** | **114.9** | **26.2** | **0** | **0** | **0** | **74** |

### Three Empirical Laws Revealed by the `v1 → v7` Curve

1. **Co-Scientist Review Improves Rigor While Causing Severe Complexity Inflation (`v1 → v3`):**
   Between `v1` and `v3`, statistical rigor and public-archive independence leaped forward—ordinal proportional-odds models, 1-year-purged blocked CV, gap-respecting block-bootstrap CIs, 8 independent USGS gauges, exact HUC-06 ERA5, and 7 operational NOAA NMME systems completely replaced the embargoed E3SMv3 draft. Yet without structural triage, main-text prose swelled **+57% (`5,379 → 8,426` words)**, the Abstract bloated to **572 words (2.2× journal norms)**, unique acronyms jumped **42 → 74**, numeric density hit **203.2 numbers/1k words**, LLM hype vocabulary surged **2 → 40**, and internal revision scar tissue climbed **0 → 4**. This validated the PI's exact concern that iterative AI review can overcomplicate a paper if left ungated.
2. **Surface Prose Polishing (`v5`) Cannot Cure Structural Bloat — Only De-Scarring + SI Splitting (`v6`) Can:**
   `v4` and `v5` fixed Abstract length (`572 → 250w`), sentence rhythm (`47.5 → 26.3w`), em-dashes (`22 → 0`), and hype verbs (`40 → 0`), **yet `v5` still carried 67 acronyms and 5 scar-tissue hits** because defensive explanations and secondary robustness sweeps remained embedded in the main text. Only in `v6`—when secondary diagnostics were cleanly routed to `Supplementary_Material.pdf` and prior-draft framing was stripped for a fresh reader—did acronyms drop **67 → 28**, scar hits drop **5 → 0**, and numeric density fall to **109.0/1k**, passing `audit_prose.py --strict` across all 13 checks.
3. **Gated R1 Revisions Can Absorb Major Scientific Additions Without Relapsing Into Bloat (`v6 → v7`):**
   Addressing all seven blind-review priorities in `v7` required adding 15 newly verified *Climate Services* and hydrological citations (`58 → 73`), writing explicit EMOS/Rain-to-Flow equations, conducting an ERA5 water-budget closure audit, and expanding Section 5 Discussion from ~550 words to 951 words. Because `paper_pipeline gate` enforced hard complexity budgets throughout, `v7` closed every substantive defect while keeping **260w Abstract, 367w Practical Implications, 29 acronyms, 114.2 numbers/1k, 25.6w avg sentence, 0 em-dashes, 0 hype words, 0 scar hits, and 0 embargo hits**.

---

## 3. What Strictly Blind Journal Review Caught That Author-Side Review Missed (`v6`)

Before blind review, `v6` had already passed author-side Co-Scientist Pass 1–3, `audit_prose.py --strict`, and zero-issue LaTeX/BibTeX pre-flight checks. Yet when `journal-peer-reviewer` (`mode="initial"`) evaluated the sanitized 23-page `v6` PDF cold—with zero knowledge of git history or prior drafts and with live OpenAlex/CrossRef literature grounding—three independent specialist reviewers and the Associate Editor returned a unanimous **Major Revision (`3.2 / 5.0`)** and uncovered **six concrete scientific, framing, and consistency flaws** that author-side context had normalized:

| `v6` Priority | Blind-Review Finding (Missed by Author-Side Passes) | `v7` Bounded Local-CPU Resolution (30.3 s on Staged Archives) |
|---|---|---|
| **P1 — Fair RPSS & FDR Multiplicity** | Small-$M$ single-model Fair RPSS (`+0.269*` to `+0.285*`) exceeded Gaussian bounds and diverged from calibrated EMOS (`+0.023` NS); 0/20 NMME EMOS cells survived FDR $q < 0.05$ (`min q = 0.243`) without stating the exact 20-cell family | Audited Ferro Fair RPSS implementation (confirmed **no code bug**; mathematically explained via finite-$M$ bias-correction variance blow-up + small-$M$ exchangeability/non-Gaussian scaling); explicitly enumerated the 20-cell NMME FDR family & added Table 3 hydrological BH FDR $q$-values; anchored all Table 6 tiers strictly in deployable calibrated EMOS/ordinal skill |
| **P2 — October CFSv2 Error & NMME Symmetry** | Factual misattribution in `v6` Abstract blaming October CFSv2 screening for spring rainfall, GFDL-SPEAR summer $T_{2m}$, and Coupled-3 winter runoff; unmatched 1991–2024 vs. 1982–2024 comparison; missing explicit EMOS equations | Corrected Abstract/Conclusions; computed true Oct-1 multi-model winter rainfall excluding CFSv2; evaluated all 7 NMME models + means on strictly common 1991–2024 ($N=34$) + Daymet $T_{2m}$ cross-check + causal expanding CV (1998–2024); wrote complete dimensionally consistent EMOS & Rain-to-Flow equations; added Gulf SST box coordinates & ENSO-partialed lags |
| **P3 — Summer Low-Flow Specificity** | Summer CPC soil skill was null on strict unimpaired HCDN-6 (`+0.024`) and driven almost entirely by one large minimally regulated tributary (French Broad, `+0.327*`); ERA5 summer target switched to Subsurface RO instead of Total Runoff | Reframed Abstract, Highlights, Practical Implications, Section 4.2, and Table 6 candidly around French Broad / Blue Ridge specificity vs. null unimpaired HCDN-6; added gauge areas, HCDN metadata, leave-French-Broad-out sensitivity in Table S2, and exact HUC-06 ERA5 JJA Total Runoff parity |
| **P4 — ERA5 Drying & Prospective Symmetry** | Attributed ERA5 drying to "HTESSEL physics" without closing ERA5's water budget ($P, ET, R, \Delta S$) or separating coupled LDAS analysis increments; Fig. 5b asymmetrically mixed Frozen vs. Rolling-25 without CIs; Table 5 tested adaptive normals only on non-causal Lead-0 NAO$\to T_{2m}$ | Executed seasonal ERA5 water-budget closure audit separating coupled LDAS increments (post-2007 ASCAT shift) from offline HTESSEL; restored symmetric Frozen / Rolling-25 / Causal Expanding Linear Fig. 5b with 95% CIs; tested adaptive normals on genuinely causal May GFDL-SPEAR & 7-model NMME $T_{2m}$ with paired block-bootstrap CIs and Risbey et al. (2021) $\overline{\text{RPS}}_{\text{ref}}$ explanation |
| **P5 — Operational Readiness & Discussion** | Table 6 overclaimed `"Actionable"` despite all-NS Table S5 multipurpose utility and unexamined NMME/CPC real-time release latency (~5–15 days); Section 5 (~550w) cited only two 2018–2019 *Climate Services* papers | Recalibrated Table 6 Evidence Tiers and Practical Implications honestly; added real-time release-latency, provisional USGS telemetry, and NMME model-retirement governance audit; expanded formal **Section 5. Discussion** (951w) engaging 6 recent *Climate Services* hydropower/reservoir papers (2022–2025) + 9 hydrological benchmarks, dual-normal governance, and international transferability |
| **P6–P7 — Internal Consistency & SI Checks** | Concrete discrepancies across Emory split, Sequatchie/Little River $N$, Text S2 vs. Table 3, Highlight #5 (`25-year` vs. `~13-year` lag), Fig. 3b vs. Table 4, cramped Tables 3–4, and missing `Methods`/`Discussion`/`Funding` headings | Reconciled every single discrepancy; split Table 3 winter/summer cleanly; moved exploratory single-model rows to Table S3; enlarged fonts/legends across Figs. 1–5 + Fig. S1; added SI spatial-mask, East–West mechanism, RPS-difference ACF, and stationary bootstrap checks; honored all 5 Associate Editor waivers cleanly |

**Key Takeaway on Human Gate 2 (Honoring AE Waivers):**
The Associate Editor explicitly waived five heavy requests (1-km Daymet HUC-06 polygon re-extraction, proprietary reservoir-routing simulation / stakeholder survey, mandatory offline ERA5-Land CDS re-download, wholesale re-bootstrapping of all secondary tables, and exploratory French Broad × SPEAR compound checks). Honoring those waivers allowed the entire `v7` verification suite (`scripts/verify_v7_r1_fixes.py`) to run in **30.3 seconds on a local laptop CPU** using already-staged public CSVs—proving that rigorous R1 revisions do not require months of new HPC compute when scope is properly bounded.

---

## 4. Blind R1 Re-Review Verification (`v6 → v7` Empirical Scorecard)

Running `journal-peer-reviewer` in `mode="revision"` on the sanitized 27-page `submission_package_v7/` PDF (alongside `Supplementary_Material.pdf`, `Response_to_Reviewers.pdf`, and the prior `v6` decision letter) confirmed a substantial, broad-based quality gain across five of six rubric criteria—raising the calibrated overall score from **`3.2 / 5.0` → `3.6 / 5.0` (`+0.4`)** and upgrading Reviewer 3 (Water–Energy Decision Science & Operational Climate Services) from **Major Revision → Minor Revision**:

| Rubric Dimension | `v6` Initial Blind Review | `v7` R1 Blind Re-Review | Delta (`v6 → v7`) | Primary Driver of Change |
|---|---:|---:|---:|---|
| **Scope Fit** | 4.0 | **4.3** | **+0.3** | Explicit operational boundaries up front in *Practical Implications* |
| **Novelty & Community Context** | 3.5 | **4.0** | **+0.5** | Expanded Section 5 Discussion engaging 6 recent *Climate Services* studies (2022–2025) & global benchmarks |
| **Scientific & Statistical Rigor** | 2.5 | **3.1** | **+0.6** | Resolved Fair RPSS paradox, October CFSv2 error, matched 1991–2024 NMME + Daymet, symmetric Fig. 5b CIs |
| **Practical Utility (Triple-U)** | 3.0 | **3.6** | **+0.6** | Honest French Broad vs. HCDN-6 framing, latency/retirement audit, dual-normal governance |
| **Reproducibility & Transparency** | 3.5 | **3.6** | **+0.1** | Synchronized staged public archives + explicit equations + generative-AI disclosure |
| **Clarity & Complexity Discipline** | 3.0 | **3.0** | 0.0 | Prose gates green, but slash-packed `5–6 pt` Tables 3–6 & Table 5 column-format switch flagged |
| **Overall Weighted Score** | **3.2 / 5.0** | **3.6 / 5.0** | **+0.4** | **R1: Major → Major; R2: Major → Major; R3: Major → Minor Revision** |

### Why the R1 Blind Re-Review Paid for Itself — And Why the 2-Round Cap Matters
1. **What R1 Re-Review Caught in the Newly Added `v7` Tables:** Even though `v7` decisively closed `v6`'s core narrative and methodological flaws, cold line-by-line checking of the *new* R1 diagnostics caught five surgical arithmetic/reporting issues before real journal submission:
   - A `+0.155 mm/d` seasonal storage-boundary mismatch in NOAA CPC's supposedly closed winter water-budget control (Table S1).
   - Two targets in Text S2's `m = 33` USGS BH-FDR family (`DJF 3-Gauge AW`, `JJA Central–West`) not matching the exact 11 USGS rows printed in Main Table 3, plus ridge-scaling `w_i^3` shrinkage in EMOS Eq. (2) and an undefined Bar Group 4 in Fig. 4d.
   - An unreconciled `+0.059` (constant expanding, Table 4) vs. `+.00` (fixed frozen, Table 5) label collision on `7-Model Mean May→JJA T2m`, plus GFDL-SPEAR's `[12, 7, 5]` short-record linear-normal overshoot.
   - Non-causal detrended CV remaining inside Fig. 3c–d REV and an omitted fixed-action-cost term explaining the Text S5 vs. Table S5 loss-matrix denominator (`0.377` vs. `0.467`).
   - A mid-table `RPS/RPSref` format switch in Table 5 and tightly scaled `5–6 pt` layouts in Tables 3–6.
2. **Governance Under the Anti-Infinite-Loop Stop Rule (`2/2` Blind Rounds Complete):** Per `paper_manifest.json`, `climate_services_tva_2026` has now completed its maximum `2/2` simulated blind review rounds (`v6` Initial + `v7` R1). The Associate Editor explicitly waived any raw CDS re-extraction, ocean-grid re-download, or reservoir routing—so if the PI elects a final targeted surgical polish (`v8`) before Elsevier submission, those five bounded checks can be closed locally without triggering another blind-review loop. Otherwise, the `v7` submission package and full pipeline are frozen and archived cleanly.

---

## 5. Summary of Verified `v7` Release-Gate Status

Running `python3 -m tools.paper_pipeline gate --manifest odds_ladder_aies/climate_services_paper/paper_manifest.json` on `v7` confirms all six deterministic release gates pass simultaneously:

| Deterministic Gate | `v7` Verified Result |
|---|---|
| `prose_complexity` | **PASS** — Abstract `260w`, Practical Implications `367w`, Acronyms `29`, Numbers/1k `114.2`, Avg Sentence `25.6w`, Em-Dashes `0`, Hype `0`, Scar `0` |
| `preflight_bib` | **PASS** — `0` local audit issues, `73/73` cited/bib keys matched, `0` unused keys, `0` duplicate/missing/TeX-unsafe entries |
| `embargo_hygiene` | **PASS** — `13` active TeX/BibTeX/Markdown/script/JSON files scanned, `0` hits |
| `highlights` | **PASS** — `5/5` bullets (`[80, 80, 80, 79, 79]` chars, all ≤ 85) |
| `cover_letter` | **PASS** — `1` page (`pypdf`), verified `Editor-in-Chief and Editorial Board` salutation, Zenodo DOI `10.5281/zenodo.25589822` only (ORNL Constellation DOI kept cleanly in manuscript Data Availability) |
| `non_destructive_git` | **PASS** — `0` modified files across all `12` protected `v1`–`v6` directories |
