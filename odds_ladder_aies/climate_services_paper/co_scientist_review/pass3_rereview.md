# Pass 3 Pre-Submission Consistency & Fresh-Reader Re-Review (`v6` + `Supplementary_Material.pdf`)

**Date:** December 25, 2026  
**Target Journal:** *Climate Services* (Elsevier)  
**Audited Bundle:** `manuscript_v6/climate_services_main_v6.pdf` (23 pp.), `manuscript_v6/Supplementary_Material.pdf` (6 pp.), `figures_v6/` (Figs. 1–5 + Fig. S1), and `submission_package_v6/`  
**Verdict:** **READY FOR SUBMISSION** (0 unresolved deal-breakers; all 10 Pass 1 critiques `C1`–`C10` verified resolved; 4 minor numerical/cross-reference issues caught during Pass 3 and fixed immediately in-place before re-compiling).

---

## 1. Point-by-Point Resolution of Pass 1 Critiques (`C1`–`C10`)

| ID | Severity | Resolution Status | Exact Location in `v6` Main Text & Supplement | Verification Evidence |
|---|---|---|---|---|
| **C2** | Fatal | **Resolved** | Main Sec. 4.2, Sec. 4.5, Tables 3 & 6, Figs. 2b & 5a–b; SI Text S2 & Table S2 | Three-way winter drift (ERA5 $-10.2\%$ vs. NOAA CPC $+20.7\%$ & USGS $+21.2\%$–$+27.7\%$); all 4 CV regimes reported (`Detrended`, `Frozen`, `Expanding`, `Prospective 2009–2023`); zero-reanalysis ONI+$Q$ and gauge-forced CPC soil retain live skill ($+0.266$ to $+0.375$); raw ERA5 explicitly warned against for frozen winter operations. |
| **C1** | Fatal | **Resolved** | Main Highlights #5, Abstract, Sec. 3.1, Sec. 4.5, Table 5, Fig. 5c–d; SI Text S4, Table S4 & Fig. S1 | Switched cleanly to $L_2$-regularized ordinal proportional-odds regression; purged $2 \times 2$ factorial ablation (`FF/FR/RF/RR` across Multinomial, Ordinal, EMOS) documented in SI Table S4 & Fig. S1; full $W \in \{10, 15, 20, 25, 30\}$~yr vs. causal expanding linear-trend sweep reported across ERA5 & Daymet; Lead-0 NAO explicitly qualified in Table 5 and text; Table 5 Hit/Heidke verified verbatim against `v2_verification_summary.json`. |
| **C3** | Major | **Resolved** | Main Sec. 2.1, Sec. 4.2, Table 1, Table 3; SI Text S1 & Table S1 | Replaced 7-day midpoint ERA5 with exact calendar-month daily aggregations (official ECMWF $D-1$ UTC shift, 24-h $T_{2m}$, continuous 2022/2023 stitch); boundary-free March--April CPC soil check (30-day gap before June 1) retains $+0.339^*$ on French Broad; weekly-vs.-exact parity ($r > 0.998$, $0\%$ flips) archived cleanly in SI Text S1 & Table S1 without polluting main text. |
| **C4** | Major | **Resolved** | Main Sec. 2.1, Sec. 4.2, Figs. 1a & 2b, Table 3; SI Text S1–S2, Tables S1–S2 | Added exact HUC-06 polygon mask + $84.5^\circ$W East/Central–West split; expanded USGS network from 3 to 8 gauges ($5{,}690\ \mathrm{mi}^2$, $13.9\%$ of basin; 7 HCDN-2009 + 1 explicitly labeled minimally regulated French Broad); area-weighted primary composites (`HCDN-6`, `All-8`, `East`, `Central--West`) in Main Text, with all individual gauges and legacy 3-gauge AW/EW subsets in SI Table S2. |
| **C5** | Major | **Resolved** | Main Sec. 3.1–3.3, Tables 2–4, Sec. 6; SI Text S2 | Per-family Benjamini--Hochberg FDR $q$-values reported (`0/32` atmospheric, `0/20` primary multi-model EMOS, min $q = 0.243$); exact uniform $(1/3, 1/3, 1/3)$ reference scoring guarantees $\mathrm{RPSS} \equiv 0$ at $b = 0$; purged 5-fold inner CV with fold-internal scaling; 5,000-draw gap-respecting moving-block bootstrap ($L = 2$~yr) with $L \in \{1..5\}$ and $K \in \{4..7\}$ robustness verified in SI Text S2. |
| **C6** | Major | **Resolved** | Main Sec. 2.2, Sec. 3.2, Sec. 4.4, Table 4, Fig. 4b; SI Text S3 & Table S3 | Upgraded EMOS to ensemble-size- and spread-aware ($M_i, S_i^2$) Normal-Quantile EMOS with purged inner-CV ridge shrinkage and uniform detrending; equal-year-weighted ($1/n_{\mathrm{tr}}$) empirical quantiles scored via Ferro (2014) Fair RPSS in Main Table 4; companion Weigel (2007) $\mathrm{RPSS}_D$ (within $|\Delta| \le 0.004$ on multi-model pools) and homoscedastic EMOS comparison archived in SI Text S3 & Table S3. |
| **C7** | Major | **Resolved** | Main Sec. 2.2, Sec. 4.3, Sec. 4.4, Fig. 3b & Fig. 4c; SI Table S1 | Strictly common-period ($1983$--$2023$, $N = 41$), issue-date-matched head-to-head tests (`Jul--Sep` for Oct-1, `Aug--Oct` for Nov-1, `Feb--Apr` for May-1) plotted cleanly in Fig. 3b; October CFSv2 wrong-sign regional outlier ($r = -0.494$ & post-2011 flip) diagnosed against all 7 operational NMME models in Fig. 4c; trailing 30-year causal Ni\~{n}o-3.4 check ($r = 0.996$) verified in SI Table S1. |
| **C8** | Major | **Resolved** | Main Sec. 4.4, Fig. 4d | Partial correlations $r(\text{N34}, \text{RO} \mid \text{soil}_0)$ separate dual soil-memory ($+0.61$–$+0.73$) + coupled ENSO forcing ($+0.41$–$+0.46$) at Nov Lead~1 from pure internal ENSO forcing ($+0.73$–$+0.86$) at May Lead~3; unbiased ANOVA $\mathrm{RPC}$ reported across all Table 4 rows; Gulf of Mexico SST moisture pathway ($r = +0.407$ ERA5 vs. near zero in COLA/CFSv2, captured by GFDL-SPEAR $+0.563$ at Nov-L1 and GFDL-FLOR $+0.444$ at May-L3) quantified in Fig. 4d and prose. |
| **C9** | Major | **Resolved** | Main Practical Implications, Sec. 3.3, Sec. 4.3, Sec. 5.1, Table 6, Fig. 3a,c–d; SI Text S5 & Table S5 | Bootstrapped 95\% CIs added to both dry ($c=0$) and wet ($c=2$) REV curves with integrated positive REV (`iREV`); wet-winter flood-pool drawdowns explicitly decoupled from dry-winter refill hedging (Table 6 tier: **Not supported**); Table 2 REV values reconciled against JSON; illustrative 3-category reservoir loss matrix and compound JJA heat--drought test ($7/42$ yr, $\mathrm{BSS} = +0.095$, NS) quarantined cleanly to SI Text S5 & Table S5. |
| **C10** | Moderate | **Resolved** | Main Sec. 1–6, `references_v6.bib` | Expanded and verified bibliography to **58/58** exact 1-to-1 cited entries (`0` missing, `0` unused), covering *Climate Services* adoption/value (Bruno Soares et al., 2018; Goodess et al., 2019; Anghileri et al., 2016; Turner et al., 2017), ESP/hydrology (Day, 1985; Wood & Lettenmaier, 2008; Koster et al., 2010; Shukla & Lettenmaier, 2011), HTESSEL/HCDN/CPC (Balsamo et al., 2009; Lins, 2012; Fan & van den Dool, 2004; Huang et al., 1996), WMO/OCN normals, and compound surname `{Bruno Soares}, M.`. |

---

## 2. Programmatic Cross-Check Results & Pass 3 Fixes Applied

Over **360 table cells, headline numbers, metadata tokens, and cross-references** were audited programmatically against the ground-truth JSON outputs (`v2_verification_summary.json`, `v3_option_a_summary.json`, `v3_usgs_multilsm.json`):

### Four Minor Discrepancies Found and Fixed Immediately During Pass 3
1. **Main Table 5 (`Lead-1 DJF ONI -> P`, Daymet, Frozen 1983–2007 Heidke):** Corrected `+0.273` $\rightarrow$ **`+0.268`** (exact JSON `0.2683`).
2. **Main Section 4.4 (GFDL-SPEAR / GFDL-FLOR Gulf SST lead attribution):** Qualified exact initialization leads explicitly (`+0.563` at November Lead~1 for GFDL-SPEAR; `+0.444` at May Lead~3 for GFDL-FLOR) so a reader inspecting the Zenodo JSON finds exact correspondence.
3. **Main Section 3.2 (SI cross-reference completeness):** Updated `(Supplementary Table~S3)` $\rightarrow$ `(Supplementary Text~S3 and Table~S3)` so all five Supplementary Texts (`S1`–`S5`), all five Supplementary Tables (`S1`–`S5`), and `Fig.~S1` have explicit 1-to-1 main-text pointers.
4. **SI Table S4 (ERA5 `W=20` Hot/60 count):** Corrected `Hot/60: 31/31/30/30/26` $\rightarrow$ **`31/31/29/30/26`** (exact JSON `[11, 20, 29]`).

### Verified 100% Clean After Pass 3 Fixes
- **Numerical Parity:** **360/360** exact matches (standard half-up rounding) across Main Tables 2–5, SI Tables S1–S5, prose headlines, and verified JSONs.
- **Cross-Document Metadata Parity:** Identical full title, 4 verified ORCIDs, DOE Award `DE-SCL0000253` (`DE-FOA-0003612`), UT-Battelle Contract `DE-AC05-00OR22725`, Constellation DOI `10.13139/ORNLNCCS/3398576`, live Zenodo DOI `10.5281/zenodo.25589822`, and exact 5 Highlights (`77`–`82` chars $\le 85$) across `main_v6.tex`, `supplement_v6.tex`, `02_Highlights.txt/.docx`, `03_Cover_Letter.md/.docx/.pdf`, `04_Declaration_of_Competing_Interests.md/.docx`, `05_Title_Page_and_Metadata.md/.docx`, and `SUBMISSION_CHECKLIST.md`.
- **Fresh-Reader De-Scar & Complexity Gate (`audit_prose.py --strict`):** **PASS** — `5,044` prose words, `254`-word Abstract (fits cleanly on Page 2 with all 6 Keywords), **`28` unique prose acronyms** (cap $\le 40$), **`109.6` numbers/1k words** (cap $\le 120$), avg **`22.5` words/sentence** (`>= 35w`: `6.7%`), `0` em-dashes, `0` hype words, `0` inline `\textbf`/`\texttt`, `0` italic-lead lists, **`0` revision scar-tissue hits**.
- **Preflight & Compilation Integrity (`tools.coscientist_reviewer.auditor` + standalone ZIP compile):** `{'error': 0, 'warning': 0, 'info': 0}` (`issues: []`), `0` broken references (`(?)`/`??`), `0` duplicate words, `0` `Overfull \hbox`, **58/58** BibTeX parity, and **`0` E3SM/S2S2D/embargo/Lustre/`elf52`/`52-dam`/`HEADWATER`/`3409936` leaks** across all PDFs, LaTeX sources, figures, and submission package files.

---

## 3. Remaining Deal-Breakers Before Submission

**None.** The manuscript (`v6`, 23 pp.), companion `Supplementary_Material.pdf` (6 pp.), de-scarred production figures (`figures_v6/`), live Zenodo reproducibility archive (`10.5281/zenodo.25589822`), and `submission_package_v6/` are verified and ready for co-author sign-off and upload to Elsevier *Climate Services* Editorial Manager.
