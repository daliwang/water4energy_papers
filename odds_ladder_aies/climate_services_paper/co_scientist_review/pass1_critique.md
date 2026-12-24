# Pass 1 Co-Scientist Adversarial Peer Review & Meta-Review Report

**Target Journal:** *Climate Services* (Elsevier)  
**Manuscript:** *Seasonal-to-Annual Probabilistic Outlooks for Regional Water--Energy Planning: Teleconnection Baselines, Land-Memory Hydrology, Dynamical Benchmarks, and Non-Stationarity in the Tennessee Valley*  
**Authors:** Dali Wang, Daniel M. Ricciuto, Xiaoying Shi, Deeksha Rastogi  
**Audited Files:** `climate_services_main.pdf` (20 PDF pp. / 19 numbered pp.), `climate_services_main.tex` (473 lines), `references.bib` (41 entries; 27 cited, 14 unused), `Highlights.txt` (5 bullets; 79--84 chars).

---

### Executive Meta-Review Summary

Across two Swiss-style Elo tournament rounds (10 pairwise debates across 10 critiques), the review panel converged on a clear editorial assessment: **the manuscript addresses a high-value regional water--energy verification problem and contains genuinely useful findings (most notably the reanalysis-vs.-gauge summer baseflow inflation warning and May-initialized Lead-3 E3SMv3 winter hydrological potential), but it currently faces a high probability of rejection or major revision at *Climate Services* unless two Fatal flaws (`C2`, `C1`) and seven Major methodological/fairness flaws (`C7`, `C3`, `C4`, `C5`, `C8`, `C9`, `C6`) are resolved.**

All recommended resolutions below run strictly on **local CPU** using existing staged observational, reanalysis, hindcast, or public gauge archives, stay strictly within the **seasonal-to-annual (1--4+ seasons / 3--15 months)** scope, and rely exclusively on transparent statistical baselines and dynamical ensembles.

| Rank | ID | Elo | 2-Rd Record | Severity | Primary Vulnerability |
|---:|---|---:|---|---|---|
| 1 | **C2** | 1532.00 | 2W--0L (beat C1, C4) | **Fatal** | Opposite-sign ERA5 vs. USGS secular winter drift, non-causal fold-detrending, omitted `ONI + lagged Q` baseline |
| 2 | **C7** | 1532.00 | 2W--0L (beat C8, C5) | **Major** | 1--2 month issue-date handicap against CFSv2/E3SM, mixed periods in Fig. 3b, undiagnosed CFSv2 failure, omitted L3 hydrological head-to-head |
| 3 | **C1** | 1501.47 | 1W--1L (lost C2; beat C9) | **Fatal** | "Winter NAO Paradox" confounded by multinomial non-monotonicity, simultaneous model retraining, 13-yr lag bias, unqualified Lead-0 framing |
| 4 | **C3** | 1500.00 | 1W--1L (lost C4; beat C6) | **Major** | 7-day midpoint-bucketed ERA5 archive violates zero-overlap causality, spills boundary storms, flips 14% of DJF/SON terciles |
| 5 | **C4** | 1500.00 | 1W--1L (beat C3; lost C2) | **Major** | 3.4x oversized bounding box, <10% 3-gauge coverage, non-HCDN French Broad mislabeled unimpaired, equal-weighting bias, DJF 1997 deletion |
| 6 | **C5** | 1500.00 | 1W--1L (beat C6; lost C7) | **Major** | Zero BH-FDR multiple-testing control, broken EMOS `b = 0` invariance, unpurged inner CV, gap-wrapping circular block bootstrap |
| 7 | **C8** | 1500.00 | 1W--1L (lost C7; beat C10) | **Major** | Nov-L1 E3SM runoff teleconnection is an initialized soil-memory artifact; ensemble-mean `r` inflates May-L3 coupling; unused staged Gulf SST |
| 8 | **C9** | 1498.53 | 1W--1L (beat C10; lost C1) | **Major** | Dry-tercile REV misapplied to winter flood control while wet-tail USGS skill fails; unbootstrapped peak-REV inflation; Table 2 JSON mismatches |
| 9 | **C6** | 1468.00 | 0W--2L (lost C5, C3) | **Major** | 3 vs. 6--10 member heterogeneity breaks homoscedastic EMOS, biases empirical terciles, omits Weigel/Ferro finite-ensemble RPSS debiasing |
| 10 | **C10** | 1468.00 | 0W--2L (lost C9, C8) | **Moderate** | Thin seasonal-hydrology, non-stationary-normals, and *Climate Services* positioning; 14 uncited `references.bib` entries |

---

## 1. Ranked Substantive Critiques

### 1. `C2` — Opposite-Sign ERA5 vs. USGS Secular Runoff Drift, Non-Causal Fold-Detrending, and Omitted Real-Time Local-Gauge Baselines Undermine Operational Winter Streamflow Claims

- **Elo Score:** `1532.00` (2W--0L; defeated `C1` in Round 1 and `C4` in Round 2)
- **Severity:** `Fatal`
- **Classification:** `Hydrological Non-Stationarity, Predictor Attribution, & Baseline Completeness`
- **Exact Location:** Abstract (`.tex` L46; PDF p. 2), Practical Implications item 1 (`.tex` L71; PDF p. 3), Sections 3.1--3.2 (`.tex` L156--168; PDF pp. 7--8), Section 4.2 (Table 3 `\label{tab:runoff_cv}`, `.tex` L249--290; Fig. 2b; PDF pp. 10--11), Section 4.5 (`\label{sec:res_nonstat}`, `.tex` L361; PDF p. 14), Section 5.1 (Table 6 `\label{tab:decision_guide}`, `.tex` L421; PDF p. 16)
- **Technical Critique:**
  The manuscript's flagship operational recommendation—promoting ERA5 autumn soil moisture combined with SON ONI to `"Actionable (USGS p < 0.05)"` in Table 6 for winter flood-control and hydropower budgeting—collapses under three compounding physical and experimental flaws that a senior hydrology reviewer will immediately expose:
  1. **Unreported opposite-sign secular runoff drift between ERA5 and observed USGS gauges:** Section 4.5 (`.tex` L361) reports that ERA5 subsurface drainage declined across all four seasons (DJF `ssro` `-0.113 mm d^-1`, frozen 2009--2023 counts `[9, 2, 4]`) and attributes this physically to warming-driven evaporative demand. Yet the manuscript excludes its own three unimpaired USGS gauges from the Section 4.5 / Table 5 non-stationarity audit. Over the identical 1983--2007 vs. 2009--2023 windows, observed USGS winter discharge shifted strongly **wetter** (consistent with observed winter precipitation increases), directly opposite to ERA5's drying autumn soil-moisture predictors.
  2. **Non-causal two-sided fold-detrending masks frozen-regime and prospective operational collapse:** Table 3 displays only fold-detrended 5-fold blocked CV, where interior folds fit target trends using future years unavailable operationally while leaving drifting ERA5 soil predictors `X` undetrended. Under stationary frozen blocked CV (already archived in `results/usgs_independent_validation.json`), **0 of 4** USGS DJF ONI+Soil targets remain statistically significant (all 95% CIs span zero), and simple observed USGS lagged-discharge persistence outperforms ONI+Soil on Clinch, French Broad, and the 3-gauge composite. More decisively, under a strictly causal prospective 2009--2023 holdout, the opposing ERA5-soil drying vs. USGS-wetting drift drives Frozen and Detrended ONI+Soil to **negative RPSS** on Clinch and French Broad—issuing ~50% mean dry-winter probabilities during a 15-year era of 60%+ observed wet winters—and even under the recommended Causal Rolling 25-yr normal, ONI+Soil fails to reach statistical significance on any gauge and trails observed USGS persistence on Clinch, French Broad, and the 3-gauge composite. Under strictly causal expanding-window CV, 0 of 3 individual USGS gauges achieve 95% significance.
  3. **Omitted zero-reanalysis local-gauge baseline (`ONI + lagged USGS Q`), soil-layer bundling, and selective omission of negative USGS seasons:** Section 3.2 and Table 3 never evaluate `ONI + lagged USGS Q` (zero reanalysis fields, zero latency) or the nested `ONI + lagged Q + ERA5 soil` specification. Under detrended blocked CV, `ONI + ERA5 soil` is statistically indistinguishable from `ONI + lagged Q` across every gauge and composite, and adding ERA5 soil to `ONI + lagged Q` never reaches `p < 0.05`; under frozen blocked CV on French Broad, pure gauge-based `ONI + lagged Q` significantly outperforms `ONI + ERA5 soil`. Furthermore, adding ONI to ERA5 soil on Clinch River significantly *degrades* DJF RPSS relative to soil-only (`paired p = 0.0064`), bundling `sw23` and `sw4` masks divergent winter (`sw23`-driven) vs. summer (`sw4`-driven) storage physics, and Table 3 omits USGS MAM and SON entirely—hiding statistically negative ERA5-soil skill on Clinch MAM and SON.
- **Verified Audit Evidence:**
  - *Opposite-sign secular shifts (1983--2007 vs. 2009--2023; 1983--2024 decade slopes):* ERA5 DJF `ssro` `-0.1133 mm d^-1` (`-0.0601/dec`, frozen `[9, 2, 4]`) and ERA5 SON `soil_root` `-0.0131 m^3 m^-3` (`-0.0058/dec`, `[8, 4, 3]`; SON `sw4` `-0.0023/dec`) vs. USGS DJF Clinch `+0.5293 mm d^-1` (`+0.1133/dec`, `[2, 4, 9]`), French Broad `+0.5755 mm d^-1` (`+0.1820/dec`, `[3, 3, 9]`), Buffalo `+0.0169` (`+0.0105/dec`, `[5, 6, 4]`), and 3-Gauge Composite `+0.3648 mm d^-1` (`+0.0989/dec`, `[4, 5, 6]`).
  - *Frozen blocked CV (`usgs_independent_validation.json`, DJF L1):* 0/4 USGS ONI+Soil targets significant—Clinch `+0.100 [-0.028, +0.214]` (Pers. `+0.135`), French Broad `+0.091 [-0.052, +0.217]` (Pers. `+0.245 [+0.010, +0.438]`), Buffalo `+0.074 [-0.004, +0.152]`, 3-Gauge Composite `+0.125 [-0.051, +0.279]` (Pers. `+0.154`).
  - *Prospective 2009--2023 holdout (`n = 15`, DJF ONI+Soil vs. USGS Persistence):* Clinch Frozen `-0.233` (mean probs `[0.500, 0.292, 0.208]` vs. obs `[2, 4, 9]`), Detrended `-0.582`, Rolling-25yr `+0.055 [-0.34, +0.37]` (all trailing Pers.: `+0.099`, `+0.018`, `+0.115`); French Broad Frozen `-0.149` (mean probs `[0.486, 0.291, 0.223]` vs. obs `[3, 2, 10]`), Detrended `-0.156`, Rolling-25yr `+0.100 [-0.24, +0.43]` (trailing Pers.: `+0.460`, `+0.523`, `+0.365 [+0.16, +0.59]`); 3-Gauge Composite Frozen `+0.084`, Detrended `+0.072`, Rolling-25yr `+0.165 [-0.34, +0.49]` (trailing Pers.: `+0.207`, `+0.300`, `+0.247`).
  - *Missing `ONI + lagged Q` & Soil-only ablations (5-fold blocked CV):* Detrended DJF ONI+Soil vs. ONI+Q—French Broad `+0.225` vs. `+0.193` (`p = 0.690`), Clinch `+0.162` vs. `+0.086` (`p = 0.404`), Equal-Weight 3-Gauge `+0.185` vs. `+0.104` (`p = 0.440`), Area-Weight 3-Gauge `+0.258` vs. `+0.221 [+0.03, +0.43]` (`p = 0.684`). Frozen French Broad ONI+Q (`+0.286 [+0.07, +0.48]`) significantly beats ONI+Soil (`+0.091`, `p = 0.030`). On Clinch DJF (detrended), adding ONI to ERA5 soil degrades RPSS from `+0.214` to `+0.162` (`delta = -0.0524`, paired `p = 0.0064`).
  - *Omitted negative USGS seasons:* Clinch MAM Soil `-0.181` detrended / `-0.189 [-0.431, -0.002]` frozen; Clinch SON ONI+Soil `-0.174` detrended / `-0.203 [-0.427, -0.022]` frozen.
- **Minimum Decisive Evidence to Resolve (CPU-Local Revision):**
  1. Add all USGS gauges and composites to the Section 4.5 / Table 5 / Fig. 5 secular non-stationarity audit and replace the ERA5-only evaporative-drying interpretation with an explicit reanalysis-vs.-gauge trend reconciliation.
  2. Report **Frozen**, **symmetrically `(X, y)`-detrended**, and **strictly causal rolling/expanding CV** scores across **all four seasons** (including MAM and SON) in Table 3 / Supplementary Information.
  3. Add `ONI + lagged USGS Q`, `ONI + lagged Q + ERA5 soil`, `sw23`-only, and `sw4`-only ablations with paired `p_vs_Soil` and `p_vs_ONI+Q` tests; downgrade or condition Table 6's `"Actionable"` tier for ERA5 soil + ONI unless ERA5 soil demonstrably adds causal out-of-sample value over `ONI + lagged Q` under operational drift.

---

### 2. `C7` — Asymmetric Issue-Date Timing, Mixed Periods in Fig. 3b, Omitted Matched Hydrological Head-to-Head Tests, and Undiagnosed CFSv2 Pathologies Compromise Benchmark Fairness

- **Elo Score:** `1532.00` (2W--0L; defeated `C8` in Round 1 and `C5` in Round 2)
- **Severity:** `Major`
- **Classification:** `Dynamical Benchmark Fairness, Issue-Date Alignment, & CFSv2 Diagnostics`
- **Exact Location:** Section 1 RQ2 (`.tex` L90; PDF pp. 4--5), Sections 2.2--2.3 (`.tex` L140--147; PDF pp. 6--7), Section 4.3 (Fig. 3b, `.tex` L300--305; PDF pp. 11--12), Section 4.4 (Table 4 `\label{tab:dynamical}`, `.tex` L313--345; PDF pp. 12--13), Section 5.1 (Table 6, `.tex` L421--422; PDF p. 16)
- **Technical Critique:**
  RQ2 asks how transparent causal statistical baselines compare against "fairly calibrated dynamical forecasts," yet four benchmarking asymmetries undermine that comparison:
  1. **Systematic 1--2 month issue-date handicap against both dynamical benchmarks:** Section 4.3, Fig. 3b, and Tables 3 vs. 4 compare October-1-initialized CFSv2 and November-1-initialized E3SMv3 exclusively against `SON` statistical predictors (requiring observations through November 30, available only in early December after DJF begins). This grants statistical models a 2-month information advantage over CFSv2 (Oct-1 causal cutoff = `JAS`) and a 1-month advantage over E3SMv3 (Nov-1 causal cutoff = `ASO`), including November soil recharge unavailable on Nov 1. Notably, `scripts/verify_seasonal_suite.py` (L1315, L1321) already computes the Oct-1-matched `JAS-ONI` baseline, yet the manuscript omits it entirely.
  2. **Incompatible verification periods, misleading Fig. 3b caption, and omitted matched hydrological head-to-head tests:** Primary statistical tables cover 1983--2024 (`N = 42`), CFSv2 covers 1983--2023 (`N = 41`), and E3SMv3 covers 1980/1981--2018/2019 (`N = 33--38`). Although Fig. 3b's caption labels the panel `"Matched-period RPSS [95% CI]"`, only the top four DJF precipitation bars share 1983--2019 (`N = 36`); the lower five bars mix 1981--2019 (`N = 35--38`), 1983--2023 (`N = 41`), and a single Frozen ERA5 `R_tot` bar (`+0.049`, omitting Detrended `-0.096`) with zero statistical runoff or USGS baselines plotted. Moreover, no common-period, issue-date-matched paired test compares E3SMv3 against statistical baselines on Lead-1 or Lead-3 hydrology—leaving Table 6's promotion of `"E3SMv3 May init EMOS (L3)"` untested against May-1-causal (`FMA`/`MAM`) statistical baselines, even though running that exact test supplies strong constructive evidence supporting E3SM's Lead-3 value.
  3. **Undiagnosed failure of single-model October-initialized CFSv2:** Section 4.3 reports near-zero CFSv2 skill (`r = +0.078`, `RES = 0.000`) without diagnosing why. The staged CFSv2 archive exhibits two severe pathologies masked by `b >= 0` EMOS clipping: (i) wrong-sign ENSO teleconnection over the Tennessee Valley (negative correlation with observed SON/DJF ONI, opposite to ERA5/Daymet), and (ii) a sharp 2011/2012 hindcast-to-real-time regime discontinuity.
  4. **Non-causal centered 30-year climatology in CPC ONI:** NOAA CPC's operational ONI archive defines anomalies relative to centered 30-year base periods stepped every 5 years, embedding up to 15 years of future SSTs into historical predictors—a subtle departure from strict real-time causality.
- **Verified Audit Evidence:**
  - *Issue-date alignment impact:* On DJF precipitation (1983--2023, frozen), switching Dec-1 `SON` ONI to Oct-1 `JAS` ONI lowers ERA5 RPSS from `+0.059` to `+0.022` and Daymet from `+0.074` to `+0.031` (paired `p_CFS_vs_ONI` rises from `0.115` to `0.438` ERA5; `0.252` to `0.603` Daymet). On DJF runoff ONI+Soil (1983--2024, detrended), shifting `SON -> ASO -> JAS` cuts ERA5 `R_tot` RPSS from `+0.377 [+0.156, +0.552]` to `+0.195 [+0.043, +0.337]` (`ASO`) and `+0.035 [-0.163, +0.195]` (`JAS`); USGS 3-Gauge Composite drops from `+0.185` to `+0.063 [-0.074, +0.189]` (`ASO`) and `-0.025 [-0.296, +0.175]` (`JAS`).
  - *Omitted matched Lead-3 hydrological head-to-head (USGS 3-gauge DJF `Q`, 1982--2019, `N = 33`, detrended):* E3SM May-L3 EMOS attains `RPSS = +0.189` (frozen `+0.210`), significantly outperforming May-1-causal `FMA-ONI` (`-0.008`, paired `p = 0.036`), `MAM-ONI` (`-0.002`), `FMA-ONI+Soil` (`-0.014`), `MAM-ONI+Soil` (`+0.009`), and `MAM` USGS persistence (`-0.054`).
  - *Fig. 3b mixed periods (`plot_all_climate_services_figures.py` L401--419):* Rows 1--4 use 1983--2019 (`N = 36`), row 5 uses 1981--2019 (`N = 36`), row 6 uses 1983--2023 (`N = 41`), row 7 uses 1981--2019 frozen (`N = 38`), and rows 8--9 use 1981--2019 (`N = 36, 35`).
  - *CFSv2 pathologies (`cfsv2_oct_tva_1982_2022.csv`, `N = 41`):* Oct->DJF `prate` correlates negatively with SON ONI (`r = -0.280`; MAM `-0.598`) vs. ERA5 (`+0.352`), causing 2/5 detrended EMOS folds to clip negative slopes to 0; mean anomaly jumps from `-0.027 mm d^-1` in 1983--2011 (`r_ERA5 = +0.122`) to `+0.146 mm d^-1` in 2012--2023 (`r_ERA5 = -0.369`).
  - *CPC ONI centered base-period steps (`oni.ascii.txt`):* Implied SON climatology (`TOTAL - ANOM`) jumps every 5 years using centered future SSTs (`26.54 °C` in 1986--1990 -> `26.75 °C` in 1991--1995 -> `26.68 °C` in 1996--2000 -> `26.77 °C` in 2001--2005).
- **Minimum Decisive Evidence to Resolve (CPU-Local Revision):**
  1. Report strictly issue-date-matched statistical baselines (`JAS` for Oct-1 CFSv2; `ASO` for Nov-1 E3SMv3; `FMA`/`MAM` for May-1 E3SMv3 L3) alongside Dec-1 `SON` updates.
  2. Add a common-period, issue-date-matched paired head-to-head table and fix Fig. 3b (including both Lead-1 and Lead-3 ERA5 `R_tot` and USGS 3-gauge `Q`, with exact common `N` clearly annotated).
  3. Add the CFSv2 wrong-sign ENSO and 1983--2011 vs. 2012--2023 regime-discontinuity diagnostic to Section 4.3, and include a sensitivity check replacing centered CPC ONI with strictly causal trailing-window Niño-3.4 SST anomalies.

---

### 3. `C1` — "Winter NAO Paradox" and Causal 25-Year Rolling Normal Claims Are Confounded by Multinomial Non-Monotonicity, Simultaneous Retraining, 13-Year Lag Bias, and Unqualified Lead-0 Framing

- **Elo Score:** `1501.47` (1W--1L; lost to `C2` in Round 1, defeated `C9` in Round 2)
- **Severity:** `Fatal`
- **Classification:** `Non-Stationarity, Model Specification, & Reference-Normal Confounding`
- **Exact Location:** Highlights bullet 5 (`.tex` L42; PDF p. 1), Abstract (`.tex` L46; PDF p. 2), Practical Implications item 4 (`.tex` L74; PDF p. 3), Section 3.1 (`\label{sec:cv_nonstat}`, `.tex` L158--163; PDF p. 7), Section 4.5 (`\label{sec:res_nonstat}`, `.tex` L361--397; Table 5 `\label{tab:nonstat}`; Fig. 5d; PDF pp. 14--15), Section 5.2 (`\label{sec:disc_nonstat}`, `.tex` L433--437; PDF p. 16)
- **Technical Critique:**
  The paper's headline non-stationarity result—that secular warming causes the frozen-normal winter NAO calibration collapse and that a causal trailing 25-year rolling normal cures it—rests on four compounding methodological flaws:
  1. **Unconstrained multinomial non-monotonicity artifact:** The dramatic frozen collapse on ERA5 (`Hit = 0.133`, `HSS = -0.054`, unordered `BSS = -0.019` despite ordered `RPSS = +0.098`) is primarily an artifact of fitting *unordered* multinomial logistic regression to `n_tr = 25` (imbalanced `[8, 9, 8]` training counts because 25 is not divisible by 3), where small-sample noise in 1983--2007 produced higher mean NAO in near-normal winters than hot winters. Inner LOO-CV selected inverted, non-monotonic slopes (`w_1 > w_2`) issuing **0/15** hot-winter predictions across 2009--2023 in both ERA5 and Daymet. Applying the manuscript's own ordinal Normal-Quantile EMOS on the *exact same frozen 1983--2007 normal* eliminates the paradox entirely.
  2. **Simultaneous model retraining confounds normal updating:** Regime 3 (`.tex` L162) simultaneously updates tercile boundaries *and* retrains model weights and penalty `C` on `[t-25, t-1]` (omitting the 1-year purge enforced in the fixed 1983--2007 vs. 2009--2023 split), ingesting 2009--2022 winters where `r(NAO, T_2m)` strengthened sharply. A 2x2 factorial ablation proves that keeping the frozen normal fixed and only retraining the model outperforms full Rolling-25yr normal+model on every ERA5 metric, while on Daymet updating only the rolling normal improves RPSS by just `+0.007` and full Rolling-25yr degrades hot-tercile Murphy reliability error by `+63%`.
  3. **Unquantified 13-year lag bias, quantile sampling variance, and unfair static-detrending straw-man:** Under linear warming, an unweighted trailing `W = 25`-year window lags target year `t` by `13.0` years (`~0.5 sigma` cold bias), still classifying over half of 2009--2023 ERA5 seasons (`31/60 = 51.7%`; `8/15` in DJF) as hot while inflating empirical tercile sampling error (`SE = 0.259 sigma`) and degrading causal DJF `ONI -> P` skill (`+0.061 -> +0.008` ERA5; `+0.055 -> -0.003` Daymet). Rejecting linear detrending relies on an unfair straw-man: extrapolating a single static 1983--2007 slope 16 years forward without annual updating, rather than testing causal annually updated expanding linear/hinge trends or variable-specific Optimal Climate Normals (`10--15 yr` for `T_2m`; longer/parametric normals for noisy `P`).
  4. **Unqualified Lead-0 framing and Table 5 transcription error:** Highlights bullet 5 and the Abstract claim a 25-year rolling normal "restores winter NAO temperature calibration (`RPSS = +0.159, BSS = +0.079`)" without disclosing that this is a **contemporaneous (Lead-0, non-causal)** diagnostic, whereas causal Lead-1 NAO winter temperature skill is strictly negative (`-0.007` to `-0.012`, Table 2). Additionally, Table 5 (`.tex` L391--393) misreports ERA5 DJF `ONI -> P` HSS values relative to the staged verification summary JSON.
- **Verified Audit Evidence:**
  - *Multinomial non-monotonicity vs. frozen ordinal EMOS (`1983--2007` train, `n = 25`, `[8, 9, 8]`):* ERA5 frozen logistic selects `C = 0.20`, inverted slopes `W = [-0.391, +0.289, +0.102]`, `b = [-0.076, +0.080, -0.004]` (`0/15` hot predictions); Daymet selects `C = 0.05`, `W = [-0.070, +0.025, +0.045]`, `b = [-0.040, +0.079, -0.039]` (`0/15` hot predictions). Frozen Normal-Quantile EMOS on the identical 1983--2007 normal jumps ERA5 Frozen to `RPSS = +0.157, BSS = +0.141, Hit = 0.600, HSS = +0.262` and Daymet Frozen to `RPSS = +0.123, BSS = +0.105, Hit = 0.533, HSS = +0.192`.
  - *2x2 factorial ablation on 2009--2023 (`n = 15`):*
    - ERA5: `FrozenNorm+FrozenModel (FF)` `RPSS = +0.098, BSS = -0.019, Hit = 0.133, HSS = -0.054, REL_hi = 0.0957`; `FrozenNorm+RollingModel (FR)` `RPSS = +0.267, BSS = +0.217, Hit = 0.600, HSS = +0.262, REL_hi = 0.0352`; `RollingNorm+FrozenModel (RF)` `RPSS = +0.143, BSS = +0.073, Hit = 0.267, HSS = +0.083, REL_hi = 0.0581`; `RollingNorm+RollingModel (RR, Table 5)` `RPSS = +0.159, BSS = +0.079, Hit = 0.400, HSS = +0.196, REL_hi = 0.0665`.
    - Daymet: `FF` `RPSS = +0.038, REL_hi = 0.0446`; `FR` `RPSS = +0.074, Hit = 0.533, HSS = +0.204, REL_hi = 0.0294`; `RF` `RPSS = +0.045, REL_hi = 0.0446`; `RR` `RPSS = +0.113, REL_hi = 0.0728` (`+63%` worse reliability error).
  - *Lag bias across 60 season-years (2009--2023, stationary target `[20, 20, 20]`):* Rolling 25-yr still classifies `31/60 (51.7%)` of ERA5 seasons as hot (`[11, 18, 31]` vs. Frozen `[9, 12, 39]`) and `27/60 (45.0%)` in Daymet (`[12, 21, 27]` vs. Frozen `[11, 20, 29]`), whereas a causal annually updated expanding linear-trend normal yields `[19, 21, 20]` (ERA5) and `[20, 17, 23]` (Daymet).
  - *Table 5 HSS transcription mismatch (`.tex` L391--393):* Printed ERA5 DJF `ONI -> P` HSS is `+0.318 / +0.149 / +0.151` vs. `+0.3333 / +0.1667 / +0.1111` in the staged verification summary JSON.
- **Minimum Decisive Evidence to Resolve (CPU-Local Revision):**
  1. Replace unconstrained multinomial softmax with an **ordinal** model (proportional-odds logistic regression or Normal-Quantile EMOS) for ordered terciles, and run the full **2x2 factorial ablation** (Frozen vs. Rolling normal x Frozen vs. Rolling model) with consistent 1-year purging (`[t-26, t-2]`).
  2. Benchmark trailing windows `W ∈ {10, 15, 20, 25, 30}` alongside **causal annually updated expanding linear-trend normals** across all four seasons, reporting absolute RPS/BS and Murphy REL/RES to separate lag bias from sampling variance (motivating variable-specific Optimal Climate Normals for `T_2m` vs. `P`).
  3. Explicitly label `DJF NAO -> T_2m` as **contemporaneous (Lead-0)** in Highlights bullet 5 and the Abstract, and correct the Table 5 HSS entries.

---

### 4. `C3` — 7-Day Midpoint-Bucketed ERA5 Archive Violates Strict Zero-Overlap Causality, Transfers Boundary Storms Across Seasons, and Flips 14% of Winter/Autumn Terciles

- **Elo Score:** `1500.00` (1W--1L; lost to `C4` in Round 1, defeated `C6` in Round 2)
- **Severity:** `Major`
- **Classification:** `Temporal Aggregation & Causal Boundary Leakage`
- **Exact Location:** Section 2.1 (`\label{sec:domain}`, `.tex` L110; Table 1 row 2; PDF pp. 5--6), Section 2.2 (`\label{sec:indices}`, `.tex` L140; PDF p. 6), Section 4.2 (Table 3, `.tex` L249--290; PDF pp. 10--11), Section 4.4 (Table 4, `.tex` L329--336; PDF p. 13)
- **Technical Critique:**
  Aggregating all ERA5 soil-moisture predictors (`soil_root`/`sw23`, `sw4`) and runoff targets (`R_tot`, `ssro`, `sro`) from contiguous 7-day accumulations bucketed to calendar months by block midpoint (`.tex` L110) directly breaks the manuscript's zero-overlap causality guarantee in Section 2.2 (`.tex` L140):
  1. **Direct boundary-day look-ahead leakage:** For any 7-day block `[d, d+6]` assigned to the month of midpoint `d+3`, straddling blocks with midpoints on Nov 28--30 or May 29--31 inject 1--3 days of December or June forcing into SON or MAM soil predictors (overlapping exact calendar-month USGS December/June discharge), while midpoints on Dec 1--3 or Jun 1--3 pull 1--3 days of issue-season forcing into DJF or JJA ERA5 runoff targets.
  2. **Empirical cross-boundary storm spillover and boundary-concentrated skill:** Auditing `era5_tva_monthly_hydro_1980_2025.csv` against exact calendar-month ERA5 (`tva_monthly_means_1980_2024.csv`) demonstrates systematic storm displacement in 5-week boundary months (35 days) relative to 4-week months, inflating Nov->Dec and May->Jun runoff persistence. Moreover, Lead-1 ERA5 hydrological skill is heavily concentrated in the blurred boundary month itself.
  3. **Non-uniform seasonal lengths, 14% tercile aliasing, and undocumented `+0.39` to `+2.18 °C` `T_2m` offset:** Across 1983--2024, February contains 35 days (`n_weeks = 5`) in 1984 and 2012, DJF varies between 84 and 91 days while seasonal averaging weights all three months equally, and 14.3% of DJF and SON seasons flip precipitation terciles relative to exact calendar-month ERA5 despite the `r = 0.971--0.978` cross-check cited at `.tex` L110. In addition, `era5_hydro` carries an undocumented warm `T_2m` offset relative to `era5_exact` across all 12 months, indicating a sampling/masking mismatch between the two ERA5 streams that also affects exact-calendar-month E3SMv3 verification in Table 4.
- **Verified Audit Evidence:**
  - *Non-uniform lengths:* `1984-02` and `2012-02` have `n_weeks = 5` (35 days); DJF spans 12 weeks (5 yrs) or 13 weeks (37 yrs); MAM/JJA span 13--14 weeks.
  - *Cross-boundary spillover `r(hydro_tp[m] - exact_tp[m], exact_tp[m-1])` (1983--2024):* December 5-wk months (`n = 16`) `r = +0.363` vs. 4-wk (`n = 26`) `r = -0.025`; June 5-wk (`n = 12`) `r = +0.492` vs. 4-wk (`n = 30`) `r = -0.068`. Concrete SON->DJF transfers: `2010-11` (`-1.02 mm d^-1`) -> `2010-12` (`+0.90 mm d^-1`); `2015-11` (`-1.36`) -> `2015-12` (`+0.46`).
  - *Boundary persistence & skill concentration:* `r(ro_Nov, ro_Dec) = +0.869` (5-wk Dec) vs. `+0.720` (4-wk Dec); `r(ro_May, ro_Jun) = +0.830` (5-wk Jun) vs. `+0.632` (4-wk Jun). Monthly `r(soil_root, DJF ERA5 R_tot)` rises from `+0.217` (Sep) to `+0.589` (Oct) to `+0.723` (Nov); excluding the boundary month cuts detrended Soil-only RPSS from `+0.496` to `+0.210` (ERA5 JJA `ssro`) and from `+0.322` to `+0.197` (ERA5 DJF `R_tot`).
  - *Tercile flips (`hydro` vs. `exact`, `N = 42`):* DJF `6/42 (14.3%)`, SON `6/42 (14.3%)`, MAM `4/42 (9.5%)`, JJA `4/42 (9.5%)`.
  - *Undocumented `T_2m` bias (`era5_hydro - era5_exact`, 1981--2024):* `+0.39 °C` (Dec) to `+2.18 °C` (Apr), `+1.96 °C` (May), `+1.93 °C` (Jun), `+1.86 °C` (Jul), `+1.80 °C` (Aug).
- **Minimum Decisive Evidence to Resolve (CPU-Local Revision):**
  Replace the 7-day midpoint-bucketed archive with **exact calendar-month ERA5 single-level monthly-averaged land/runoff fields** (`ro`, `sro`, `ssro`, `swvl2--4` from Copernicus CDS, aggregated on local CPU using the identical land mask and calendar convention as `era5_exact`), re-run Tables 3--4, and include a boundary-free seasonal sensitivity check (two-month `Sep--Oct` and `Mar--Apr` antecedent soil predictors vs. exact-month `SON`/`MAM`) to separate multi-month storage memory from boundary-week persistence.

---

### 5. `C4` — Oversized Bounding Box (3.4x Watershed), <10% 3-Gauge Coverage, Non-HCDN Mislabeling, Equal-Weighting Bias, and Unnecessary DJF 1997 Deletion Distort Regional Verification

- **Elo Score:** `1500.00` (1W--1L; defeated `C3` in Round 1, lost to `C2` in Round 2)
- **Severity:** `Major`
- **Classification:** `Spatial Scale Mismatch, Gauge Representativeness, & Composite Aggregation`
- **Exact Location:** Section 2.1 (`\label{sec:domain}`, Fig. 1a, Table 1, `.tex` L101, L112--113; PDF pp. 5--6), Section 4.2 (Table 3 `\label{tab:runoff_cv}`, `.tex` L271--290; Fig. 2b; PDF pp. 10--11), Section 4.4 (Table 4, `.tex` L338--340; PDF p. 13), Section 5.1 (Table 6, `.tex` L421, L424; PDF p. 16), Section 6 (`.tex` L447; PDF p. 17)
- **Technical Critique:**
  Four spatial-scale and gauge-aggregation defects undermine the manuscript's claim of "basin-wide" Tennessee Valley hydrological guidance:
  1. **3.4x oversized bounding box vs. <10% gauge coverage:** Averaging all fields over `[34.0--37.8°N, 90.5--81.0°W]` (`~361,500 km^2` / `~139,600 mi^2`) pools `3.41x` the actual Tennessee River watershed (`~40,900 mi^2`), meaning ~71% of averaged land area lies outside TVA across neighboring Mississippi Alluvial, Ohio, Atlantic Piedmont, and Gulf basins. Conversely, the three USGS gauges total only `3,779 mi^2` (`9.2%` of TVA; `2.7%` of the box), leaving central/southern TVA provinces (Cumberland Plateau, Sequatchie Valley, middle/lower tributaries near major river-cooled plants) unrepresented and producing 50--55% higher specific runoff than the ERA5 box mean.
  2. **Smoothed east--west hydroclimatic divide and omitted JJA null rows:** Inter-gauge coupling between eastern Blue Ridge headwaters (French Broad) and Lower-West Highland Rim (Buffalo) is weak (`R^2 = 13--14%`), and skill splits sharply across this gradient. Table 3 omits Clinch and Buffalo JJA rows entirely—masking null summer skill on Clinch and non-significant skill on Buffalo while Practical Implications and Table 6 spotlight French Broad (`REV = +0.44`).
  3. **Factually inaccurate "zero dam regulation" label and 2.8x equal-weighting bias:** Table 3 (`.tex` L271) asserts `"zero dam regulation"` across all three sites, yet French Broad (`03455000`, `49.2%` of gauged area) is explicitly flagged `hcdn=False` in `scripts/verify_usgs_streamflow.py` (L54) and drains the urbanized Asheville corridor with minor upstream impoundments. Meanwhile, unweighted `1/3` compositing overweights small Buffalo (`11.8%` of gauged area, weakest persistence) by `2.8x`, materially altering significance across both statistical and dynamical results.
  4. **Unnecessary listwise deletion of valid DJF 1997 data:** Because `verify_usgs_streamflow.py` intersects all models with lagged SON discharge (`q_lag_map`), French Broad's missing `1996-09` month discards completely observed DJF 1997 (`N = 40 -> 39`), swinging equal-weight DJF ONI+Soil RPSS from statistically significant to non-significant.
- **Verified Audit Evidence:**
  - *Geometry & specific runoff:* Box area = `361,497 km^2` (`3.41x` TVA; `70.7%` outside); 3-gauge area = `1,474 (39.0%) + 1,858 (49.2%, hcdn=False) + 447 (11.8%) = 3,779 mi^2` (`9.2%` TVA, `2.7%` box). DJF ERA5 `R_tot = 1.396 mm d^-1` vs. USGS equal-weight `2.169` (Clinch `2.038`, French Broad `1.888`, Buffalo `2.582`); JJA ERA5 `0.570` vs. French Broad `1.178`. Inter-gauge `r(French Broad, Buffalo) = 0.376` (DJF), `0.359` (JJA).
  - *Omitted Table 3 JJA rows:* Clinch Persistence `-0.003 [-0.084, +0.069]`, Soil `-0.029 [-0.150, +0.083]`; Buffalo Persistence `+0.061 [-0.093, +0.201]`, Soil `+0.032 [-0.210, +0.253]`.
  - *Equal-weight vs. drainage-area-weighted composite (5-fold CV, detrended, `N = 39`):* DJF ONI+Soil `+0.185 [-0.037, +0.366]` -> `+0.258 [+0.10, +0.42]`; DJF ONI+Q `+0.104` -> `+0.221 [+0.03, +0.43]`; JJA Soil-only `+0.099` -> `+0.046` (`r` vs. ERA5 `0.772 -> 0.699`); E3SM May-L3 EMOS (`N = 35`) `+0.143 [-0.01, +0.28]` -> `+0.178 [+0.05, +0.29]`.
  - *DJF 1997 sensitivity:* Retaining observed DJF 1997 for ONI+Soil (`N = 40`) lifts equal-weight DJF ONI+Soil RPSS from `+0.185 [-0.037, +0.366]` to `+0.260 [+0.10, +0.42]` (available-gauge `N = 42` yields `+0.254 [+0.10, +0.40]`).
- **Minimum Decisive Evidence to Resolve (CPU-Local Revision):**
  1. Mask ERA5, Daymet, and dynamical predictors to the actual **HUC-06 Tennessee River watershed** (with an Upper/Eastern Appalachian vs. Middle/Lower TVA sub-basin split).
  2. Expand the public USGS NWIS audit with additional HCDN-2009 reference gauges covering missing TVA provinces (e.g., Emory `03540500`, Sequatchie `03571000`, Powell `03531500`, Little River `03497300`), report all individual gauges for all seasons (including JJA Clinch/Buffalo) plus both drainage-area-weighted and equal-weight composites and `N = 40/42` missing-data sensitivity, and accurately qualify French Broad's non-HCDN status.

---

### 6. `C5` — Statistical Inference & Pipeline Flaws: Zero Multiple-Testing Control (BH-FDR), Broken EMOS `b = 0` Invariance, Unpurged Inner CV, and Gap-Wrapping Circular Block Bootstrap

- **Elo Score:** `1500.00` (1W--1L; defeated `C6` in Round 1, lost to `C7` in Round 2)
- **Severity:** `Major`
- **Classification:** `Statistical Inference, Multiple Testing, & Verification Pipeline Rigor`
- **Exact Location:** Sections 3.1--3.3 (`\label{sec:cv_nonstat}`, `\label{sec:models}`, `\label{sec:metrics}`, Eq. 1, `.tex` L156--197; PDF pp. 7--9), Sections 4.1--4.2 (Tables 2--3, `.tex` L205--290; PDF pp. 9--11), Section 4.4 (Table 4, `.tex` L313--348; PDF pp. 12--13), Section 5.1 (Table 6, `.tex` L410--431; PDF p. 16)
- **Technical Critique:**
  Four interacting inference and verification-pipeline defects inflate significance across Tables 2--4 and break the paper's explicit `"leak-free"` and `"fairness invariant"` claims:
  1. **Zero multiple-testing control and selective table display:** The pipeline evaluates large multi-way grids (`32` detrended atmospheric, `48` ERA5 runoff, `12--16` USGS, `53` E3SM cells) with zero Benjamini--Hochberg (BH) FDR or FWER adjustment, selectively displays subsets (`11/32`, `9/48`, `6/16`, `12/50+`), and promotes unadjusted boldface CIs directly into Table 6 operational tiers. Under family-wise BH-FDR (`q < 0.05`), **0/53** E3SM correlations, **0/50** E3SM EMOS RPSS scores, **0/48** ERA5 `p_vs_Pers` tests, highlighted ERA5 DJF `ssro` L2 Soil-only, and **0/12** USGS Soil-only, Persistence (including bolded French Broad JJA), and two-sided ONI+Soil cells survive—while every USGS paired `p_vs_ONI` already exceeds `0.05` uncorrected (`0.053--0.104`).
  2. **Broken EMOS fairness Invariant (i) at `b = 0`:** Section 3.2 (`.tex` L170) asserts that Normal-Quantile EMOS guarantees zero artificial skill at `b = 0` by reducing identically to `(1/3, 1/3, 1/3)`. Yet Eq. (1) scores EMOS against empirical training-fold climatology `p_ref = (o_bar_0, o_bar_1, o_bar_2)`. Because 1-year-purged 5-fold CV produces training sizes `n_tr` not divisible by 3, `p_ref != (1/3, 1/3, 1/3)`, allowing strictly anti-correlated E3SM forecasts (`b = 0` in every fold) to earn *statistically significant positive* RPSS purely from `n_tr mod 3` rounding.
  3. **Unpurged inner LOO-CV and outer-fold scaling:** Inner LOO-CV selecting logistic `C` (`verify_seasonal_suite.py` L538--558) drops the 1-year purge buffer despite multi-year ENSO and deep-soil memory (`sw4` lag-1 ACF `0.34--0.39`) and standardizes predictors once on the full outer training fold rather than inside inner splits.
  4. **Flawed fixed `L = 2` circular block bootstrap across missing gaps, fixed OOF triplets, and pooled members:** Fixing `L = 2` without empirical ACF diagnostics understates multi-year hydrological persistence (flipping borderline Table 3 claims across zero at `L = 3--4`) while artificially narrowing CIs relative to i.i.d. `L = 1` when lag-1 ACF is negative—pushing two Table 4 E3SM correlations into boldface significance. Circular wrapping `(starts + offsets) % n` wraps warm/wet 2024 directly onto 1983 and fabricates contiguous blocks across multi-year missing gaps (1995--1997 in French Broad/composite; 5 missing years in E3SM). Resampling fixed OOF triplets ignores CV refit/boundary variance (`K ∈ {4..7}` swings USGS 3-gauge RPSS `+0.185` to `+0.275`), and pooled E3SM member correlations apply `block_len = 3` across concatenated members rather than year-clustered resampling.
- **Verified Audit Evidence:**
  - *BH-FDR audit (`q < 0.05`):* E3SM correlations (`m = 53`): `11/53` raw `p < 0.05`, `0/53` BH-FDR (`min q = 0.1484`; Table 6 May->DJF L3 USGS `r = +0.393` has raw `p = 0.021`, `q = 0.2120`). E3SM EMOS RPSS (`m = 50`): `0/50` (`min q_1 = 0.210`). ERA5 runoff (`m = 48`): DJF `ssro` L2 Soil-only fails (`q_1 = 0.223`, `q_2 = 0.445`); `0/48` `p_vs_Pers` (`min q = 0.144`). USGS (`m = 12` / `16`): `0/12` Soil-only (`min q_1 = 0.068`), `0/12` Persistence (French Broad JJA `q_1 = 0.106--0.141`), `0/12` two-sided ONI+Soil (`min q_2 = 0.055`; Clinch fails one-sided `q_1 = 0.094`); all uncorrected `p_vs_ONI` lie in `0.053--0.104`.
  - *Broken EMOS `b = 0` invariant:* `6/100` E3SM cells with `r < 0` yield positive EMOS RPSS; May->JJA_Y2 (L5) Precip (`r = -0.2752`, `b = 0` in all 5 folds) earns significant `RPSS = +0.0093 [+0.0018, +0.0189]` (`p_gt0 = 0.0084`; frozen `+0.0080 [+0.0018, +0.0162]`, `p_gt0 = 0.0050`) purely from beating imbalanced Fold-4 `[10/28, 9/28, 9/28]`.
  - *Inner-CV & bootstrap pathologies:* `MAM sw4 ACF_1 = 0.394`, `SON sw4 ACF_1 = 0.343`. Clinch DJF ONI+Soil crosses zero at `L = 3` (`[-0.001, +0.308]`) and ERA5 DJF `ssro` L2 at `L = 4` (`[-0.006, +0.271]`). Conversely, `L = 2` narrows CIs vs. `L = 1` on Nov->JJA L3 `T_2m` (`[-0.05, +0.60], p = 0.096` -> `[+0.0021, +0.5666], p = 0.0484`) and May->JJA L1 `ssro` (`[-0.01, +0.54], p = 0.056` -> `[+0.0185, +0.5012], p = 0.036`). Varying `K ∈ {4, 5, 6, 7}` swings USGS 3-gauge DJF ONI+Soil RPSS from `+0.185` to `+0.275 [+0.10, +0.44]`.
- **Minimum Decisive Evidence to Resolve (CPU-Local Revision):**
  1. Report full season x lead x variable verification matrices (in Supplementary Information) with **BH-FDR `q`-values** per test family and recalibrate Table 6 evidence tiers accordingly.
  2. Fix Eq. (1) / EMOS reference alignment to exact `(1/3, 1/3, 1/3)` (or match `p_ref` consistently) so `b = 0` enforces `RPSS = 0` identically.
  3. Add a 1-year purge and inner-fold standardization to inner CV, and replace naive circular OOF blocking with a **gap-respecting moving/stationary block bootstrap** (reporting `L = 1..5` and `K = 4..7` sensitivity plus year-clustered resampling for pooled E3SM members).

---

### 7. `C8` — Confounded E3SMv3 Internal Teleconnection Diagnostic: Apparent Nov-L1 Runoff Coupling Is an Initialized Soil-Memory Artifact, and Ensemble-Mean Correlations Inflate May-L3 Fidelity

- **Elo Score:** `1500.00` (1W--1L; lost to `C7` in Round 1, defeated `C10` in Round 2)
- **Severity:** `Major`
- **Classification:** `Dynamical Process Attribution & Teleconnection Diagnostics`
- **Exact Location:** Highlights bullet 4 (`.tex` L41; PDF p. 1), Abstract (`.tex` L46; PDF p. 2), Section 2.3 (`.tex` L147; PDF p. 7), Fig. 1a (`.tex` L106; PDF p. 5), Section 4.4 (`.tex` L356; Fig. 4c `.tex` L352; PDF pp. 13--14), Section 5.3 (`.tex` L441; PDF pp. 16--17), Section 6 (`.tex` L449; PDF p. 17)
- **Technical Critique:**
  Section 4.4 and Fig. 4c's internal teleconnection attribution—featured prominently in Highlights, Abstract, Discussion, and Conclusions—suffers from three physical and statistical flaws:
  1. **Apparent Nov-L1 "preserved winter runoff teleconnection" is an initialization-inherited land-memory confound, not dynamical ENSO forcing:** Section 4.4 (`.tex` L356) argues that despite weak Nov-L1 internal rainfall coupling (`r = +0.141`), "E3SM preserves the winter *runoff* teleconnection closely (`r = +0.391` for `QRUNOFF` vs. `+0.432` ERA5)... reinforced by initialized land-surface storage." Physically, an atmosphere that fails to couple DJF Niño-3.4 to DJF rainfall cannot dynamically drive a `+0.391` DJF runoff teleconnection. Partial-correlation analysis on E3SM's own staged November (`lead_month = 1`) ELM root-zone soil water proves that Nov-L1 runoff coupling is overwhelmingly inherited from reanalysis autumn soil water on Nov 1 (which already correlates with ENSO and drains into DJF `QRUNOFF`). Conditioning on initial November soil water collapses Nov-L1 internal `r(Niño-3.4, QRUNOFF)` to `+0.040`, whereas at May-L3 (where May-1 soil water is uncorrelated with winter ENSO) conditioning on initial land state leaves internal runoff coupling completely intact (`+0.678`)—cleanly isolating genuine coupled atmospheric forcing exclusively at May-L3.
  2. **Apples-to-oranges comparison of ensemble-mean `r` against single-realization ERA5:** Claiming May-L3 ensemble-mean internal coupling (`+0.601` P, `+0.646` R) is "matching or exceeding ERA5" (`+0.394`, `+0.432`) overlooks that averaging `M` members suppresses uncorrelated weather noise by `1/M` (Scaife & Smith, 2018). On an apples-to-apples single-member basis and in physical regression slopes (`mm d^-1 °C^-1`), E3SM's May-L3 coupling remains 23--28% weaker than ERA5. Furthermore, unweighted member pooling overweights the 6--10 member 1998--2018 era relative to the 3-member 1981--1996 era, hiding a sharp era jump.
  3. **Weak "wave-train spin-up" mechanism and unused staged Gulf SST diagnostics:** Attributing the Nov-L1 (`+0.141`) to May-L3 (`+0.601`) jump solely to "once the coupled tropical--extratropical wave train has spun up" ignores that tropical Rossby wave trains reach North America in 2--4 weeks (well ahead of DJF, months 2--4 of a Nov-1 start). Meanwhile, staged Gulf of Mexico SST (`gulf_C`)—extracted in Section 2.3 (`.tex` L147) and mapped in Fig. 1a yet never analyzed in Results—reveals zero ENSO->Gulf coupling at Nov-L1 (despite strong Gulf->TVA rainfall coupling) versus strong ENSO->Gulf coupling at May-L3, alongside already-computed external-coupling and ANOVA RPC diagnostics exposing spurious Nov-L2 MAM over-coupling.
- **Verified Audit Evidence:**
  - *Partial-correlation proof (`e3sm_s2s2d_tva_monthly_10mem.csv`):* On `n = 35` Nov-L1 years with ELM soil water, Nov (`lead_month = 1`) `sw_root_m3m3` correlates with DJF Niño-3.4 (`r = +0.455`) and DJF `QRUNOFF` (`r = +0.693`); conditioning on `sw_root_lm1` collapses Nov-L1 internal `r(N34_DJF, QRUNOFF_DJF)` from `+0.341` to `+0.040` (`+0.078` controlling for `tws_lm1`), while conditioning on `P_DJF` (`n = 37`) raises `r` from `+0.391` to `+0.422`. At May-L3 (`n = 32`), May soil water is uncorrelated with DJF Niño-3.4 (`r = -0.201`), and partial `r(N34, QRUNOFF | sw_root_May) = +0.678`.
  - *Single-member `r`, physical slopes, and era weighting:* At May-L3 (`n = 35`), single-member pooled `r` (`+0.348` P, `+0.381` R) trails ERA5 (`+0.421`, `+0.440`), and regression slopes (`dP/dT_N34 = +0.203`, `dR/dT_N34 = +0.199 mm d^-1 °C^-1`) are 23--28% weaker than ERA5 (`+0.265`, `+0.276`). Equal-year-weighted Nov-L1 single-member `r` drops from `+0.094` to `+0.060` (P) and `+0.320` to `+0.251` (R), concealing a jump from 1981--1996 (`r_P = +0.049`, `r_R = +0.138`) to 1998--2018 (`r_P = +0.317`, `r_R = +0.689`).
  - *Unused Gulf SST & external/RPC diagnostics:* Nov-L1 (`n = 37`) `r(N34, Gulf) = -0.031`, `r(Gulf, P) = +0.365` vs. May-L3 (`n = 35`) `r(N34, Gulf) = +0.570`, `r(Gulf, P) = +0.546`. External `obs_oni_to_e3sm_ensmean_r` shows spurious Nov-L2 MAM over-coupling (`+0.489` vs. ERA5 `-0.041`); unbiased ANOVA RPC shifts from `0.66` (P) / `0.64` (R) at Nov-L1 to `1.43` / `1.06` at May-L3.
- **Minimum Decisive Evidence to Resolve (CPU-Local Revision):**
  Upgrade Fig. 4c and Section 4.4 to report: (a) partial correlations `r(Niño-3.4_DJF, QRUNOFF_DJF | Land_init)` cleanly separating Nov-1 land-initialization inheritance from May-L3 coupled atmospheric forcing; (b) equal-year-weighted single-member correlations, physical regression slopes (`mm d^-1 °C^-1`), and unbiased ANOVA RPC/SNR metrics; (c) era-stratified (`1981--1996` vs. `1998--2018`) coupling checks; and (d) the already-staged Gulf SST (`gulf_C`) and external-coupling pathway diagnostics, resolving the dangling Section 2.3 / Fig. 1a reference.

---

### 8. `C9` — Binary Dry-Tercile REV Misrepresents Flood-Control and Thermal-Derating Operations, Masks Wet-Tail Failure, Reports Unbootstrapped Peak-REV Inflation, and Conflicts with Table 2 JSON Outputs

- **Elo Score:** `1498.53` (1W--1L; defeated `C10` in Round 1, lost to `C1` in Round 2)
- **Severity:** `Major`
- **Classification:** `Decision-Utility Translation, Metric Validity, & Practitioner Claim Calibration`
- **Exact Location:** Abstract (`.tex` L46; PDF p. 2), Practical Implications items 1--2 (`.tex` L71--72; PDF p. 3), Section 3.3 (Eq. 3, `.tex` L191--196; PDF pp. 8--9), Section 4.1 (Table 2, `.tex` L216--229; PDF p. 9), Section 4.2 (Table 3, `.tex` L272--277; PDF p. 10), Section 4.3 (Fig. 3a,c, `.tex` L295--306; PDF pp. 11--12), Section 5.1 (Table 6, `.tex` L406--424; PDF p. 16), Section 6 (`.tex` L449; PDF p. 17)
- **Technical Critique:**
  Translating seasonal terciles into utility recommendations via static binary cost--loss REV exhibits four validity and reporting failures critical to *Climate Services* practitioners:
  1. **Dry-tercile REV misapplied to winter flood control while wet-tercile flood skill fails:** Practical Implications item 1 (`.tex` L71), Section 5.1 (`.tex` L406), and Table 6 (`.tex` L421) cite *dry-winter* `REV_max = +0.60--0.68` across `0.15 <= C/L <= 0.55` to recommend autumn soil + SON ONI for `"winter flood-control"` (`"DJF Flood-pool & hydro budget"`), and Fig. 3a/3c plot exclusively the dry outer tercile (`c = 0`). Yet flood-pool drawdowns hedge against the **wet/high-flow outer tercile (`c = 2`)**, where `BSS_hi` 95% CIs span zero on *every* USGS gauge and the 3-gauge composite, and wet-tercile `REV_hi` on the composite is **negative** across the low-`C/L` flood-protection regime (`0.10 <= C/L <= 0.35`).
  2. **Structural mismatch with multipurpose reservoir and compound thermal-derating operations:** TVA flood-guide and spring-refill operations are sequential, two-sided storage trade-offs (over-drawing for an anticipated wet winter risks spring refill deficits and lost summer head), not isolated binary wagers. Likewise, summer thermoelectric deratings occur under *compound* extremes of low flow (`<= 15--20th` percentile) coinciding with high ambient temperature (`>= 80--85th` percentile); given zero causal JJA temperature skill (Table 2), univariate 33rd-percentile streamflow REV overstates thermal-compliance utility.
  3. **Unbootstrapped peak-REV inflation, overstated `C/L` bands, and Table 2 JSON discrepancies:** Despite promising 95% block-bootstrap CIs on every skill score (`.tex` L196), zero REV curves or `REV_max` values report CIs. Taking unbootstrapped `max_alpha REV(alpha)` over 19 `C/L` points severely inflates null models near `alpha = 1/3` (zero-skill ERA5 DJF Precip L4 displays `REV_max = +0.37`), and USGS 3-gauge dry REV is statistically positive only at `C/L ∈ {0.30, 0.35, 0.40}`, not across `0.15--0.55`. Furthermore, Table 2's `REV_max` column omits whether it reflects ERA5 or Daymet and prints values matching *neither* dataset in the staged verification summary JSON across five rows.
  4. **Over-calibrated reliability claims and cross-section numeric conflicts:** Claiming `"statistically reliable"` `"Actionable"` guidance overlooks that the USGS 3-gauge composite dry-tercile reliability error (`REL = 0.063`) is `21x` larger than ERA5 (`0.003`) with non-monotonic bin frequencies (`0%` observed dry in `[0.2--0.4]` jumping to `87.5%` in `[0.4--0.6]` and dropping to `50.0%` in `[0.6--0.8]`), while numeric ranges conflict across sections (USGS DJF `REV_max` quoted as `+0.31--+0.68` in Abstract/Conclusions vs. `+0.60--+0.68` in Practical Implications/Section 5.1; JJA USGS skill quoted as `+0.099--+0.213` in Abstract vs. `+0.06--+0.21` in Practical Implications).
- **Verified Audit Evidence:**
  - *Wet-tercile flood failure (USGS DJF ONI+Soil, detrended):* `BSS_hi` CIs span zero everywhere—French Broad `+0.152 [-0.054, +0.328]`, Clinch `+0.049 [-0.108, +0.201]`, Buffalo `+0.065 [-0.004, +0.129]`, 3-Gauge Composite `+0.127 [-0.071, +0.314]`. Composite wet `REV_hi`: `-0.318` (`0.10`), `-0.288` (`0.15`), `-0.182` (`0.20`), `-0.091` (`0.30`), `-0.033` (`0.35`).
  - *5,000-draw block-bootstrap dry REV CIs (USGS 3-Gauge Composite DJF ONI+Soil):* Statistically `> 0` only at `C/L = 0.30` (`+0.513 [+0.07, +0.76]`), `0.35` (`+0.680 [+0.29, +0.88]`), and `0.40` (`+0.641 [+0.22, +0.88]`)—NOT `0.15--0.55` (`0.15`: `+0.090 [-0.45, +0.42]`; `0.20`: `+0.154 [-0.42, +0.52]`; `0.25`: `+0.385 [-0.09, +0.67]`; `0.45`: `+0.427 [-0.01, +0.75]`; `0.50`: `+0.308 [-0.25, +0.69]`; `0.55`: `+0.026 [-0.63, +0.42]`).
  - *Null peak-REV inflation & Table 2 mismatches (`.tex` L218--228):* ERA5 DJF Precip L4 (`RPSS = +0.005 [-0.020, +0.028]`) prints `REV_max = +0.37` from a single spike at `alpha = 0.35`. Table 2 prints `+0.30/+0.19` (DJF L1 Frz), `+0.30/+0.20` (DJF L1 Det), `+0.57/+0.18` (DJF L2 Det), `+0.32/+0.14` (DJF L3 Det), `+0.18/+0.00` (JJA Temp L1 Det) vs. ERA5 JSON (`+0.22/+0.19`, `+0.25/+0.13`, `+0.50/+0.12`, `+0.24/+0.14`, `+0.00/+0.00`) and Daymet JSON (`+0.17/+0.33`, `+0.30/+0.27`, `+0.52/+0.16`, `+0.06/+0.07`, `+0.04/+0.00`).
  - *USGS 3-Gauge Composite dry Murphy bins (`REL = 0.06316`, `RES = 0.1131`):* `[0.0--0.2]` `n=14, p=0.122, o=0.143`; `[0.2--0.4]` `n=10, p=0.275, o=0.000`; `[0.4--0.6]` `n=8, p=0.459, o=0.875`; `[0.6--0.8]` `n=4, p=0.665, o=0.500`; `[0.8--1.0]` `n=3, p=0.928, o=0.667`.
- **Minimum Decisive Evidence to Resolve (CPU-Local Revision):**
  1. Add 5,000-draw block-bootstrap 95% CIs to all REV curves, plot **both dry (`c = 0`) and wet (`c = 2`)** REV panels in Fig. 3c, and report integrated positive REV (area under positive REV) alongside `REV_max`.
  2. Supplement binary tercile REV with a 3-category asymmetric flood-spill vs. refill-deficit utility matrix, extreme-tail checks (`Q15`/`Q20` low-flow and `Q80`/`Q85` high-flow), and a compound JJA (`low-Q, high-T`) exceedance check.
  3. Explicitly label and reconcile Table 2 `REV_max` against ERA5 and Daymet JSON outputs, decouple dry-inflow budgeting from unsupported wet-flood-pool recommendations in Practical Implications and Table 6, and harmonize all numeric ranges across Abstract, Practical Implications, Results, Discussion, and Conclusions.

---

### 9. `C6` — Ensemble-Size Heterogeneity (3 vs. 6--10 Members) Breaks Homoscedastic EMOS, Biases Empirical Terciles, and Omits Weigel/Ferro Finite-Ensemble RPSS Debiasing

- **Elo Score:** `1468.00` (0W--2L; lost to `C5` in Round 1 and `C3` in Round 2)
- **Severity:** `Major`
- **Classification:** `Dynamical Calibration & Ensemble-Size Heterogeneity`
- **Exact Location:** Section 2.3 (`.tex` L147; PDF p. 7), Section 3.2 (`.tex` L170; PDF p. 8), Section 3.3 (Eq. 1, `.tex` L175; PDF p. 8), Section 4.4 (Table 4 & footnote `‡`, `.tex` L313--348; Fig. 4b; PDF pp. 13--14)
- **Technical Critique:**
  Strong ensemble-size heterogeneity across the E3SMv3 S2S2D hindcast record (3 members in 1981--1996 vs. 6--10 members in 1998--2018) introduces four unacknowledged calibration and verification biases into Table 4 and Fig. 4b:
  1. **Homoscedastic, spread-blind EMOS inverts uncertainty across ensemble-size eras:** Despite citing Gneiting et al. (2005), the implemented Normal-Quantile EMOS omits both ensemble spread `S_i^2` and ensemble size `M_i`, applying a constant slope `b` (with untuned hardcoded `lambda = 3`, unlike inner-CV-tuned statistical baselines) and constant residual variance `sigma^2` to standardized ensemble-mean anomalies `f_z`. Because a 3-member mean carries much larger atmospheric sampling noise (`Var(f_bar_i) = sigma_sig^2 + sigma_noise^2 / M_i`) than a 6--10 member mean, pooling `M_i ∈ {3..10}` maps noisy 3-member fluctuations onto large `|f_z|`, issuing `2.3x--4.5x` sharper, overconfident probabilities in the noisy 3-member era (negative RPSS) and under-confident probabilities in the modern 6--10 member era.
  2. **Unweighted empirical member pooling and missing Weigel/Ferro finite-ensemble debiasing:** In `verify_seasonal_suite.py` (L887--896), E3SM empirical tercile edges concatenate all training members without equal-year weighting, granting post-1997 years ~75% of the climatological weight. Moreover, although Eq. (1) cites Weigel et al. (2007), empirical 3--10 member counts are scored with the biased standard RPSS rather than Weigel's debiased `RPSS_D` or Ferro's (2014) fair RPSS—conflating finite-ensemble scoring bias with forecast overconfidence (`.tex` L347).
  3. **Inconsistent forecast detrending and undocumented `M_i` exceptions:** ERA5 rows in Table 4 linearly detrend E3SM's ensemble mean `X` inside each fold (directly triggering the Fold-0 `-0.843` collapse noted in footnote `‡`), whereas USGS rows, matched-period DJF precip head-to-head, and CFSv2 leave dynamical `X` undetrended. Additionally, Section 2.3's simplified summary omits multiple `M_i` exceptions and never documents the missing years causing Table 4 sample sizes to vary from `N = 33` to `38`.
- **Verified Audit Evidence:**
  - *Variance & sharpness inversion (`M = 3`, 1982--1997 `n = 16` vs. `M >= 6`, 1999--2019 `n = 18`):* Nov->DJF L1 precip ensemble-mean SD is `0.490` vs. `0.219 mm d^-1` (`5.0x` variance ratio), yielding `4.45x` higher frozen EMOS sharpness (`max_c |p_c - 1/3|`) in `M = 3` (`0.1261`, `RPSS = -0.123`) than `M >= 6` (`0.0283`, `RPSS = +0.050`). For Nov->DJF L1 `R_tot`, SD is `0.487` vs. `0.329` and sharpness is `2.34x` higher in `M = 3` (`0.1880`, `RPSS = -0.159`) than `M >= 6` (`0.0803`, `RPSS = +0.174`).
  - *Fixed-3-member Monte Carlo subsampling (2,000 draws on 1998--2018):* Subsampling 1998--2018 to `M = 3` reduces Nov->DJF `r` from `+0.464` to median `+0.280` (`5--95% [-0.138, +0.679]`, P), `+0.582` to `+0.472` (`R_tot`), and `+0.623` to `+0.514` (USGS `Q`), while 1981--1996 raw `r` is near zero (`+0.021` P, `-0.036` `R_tot`, `+0.045` USGS `Q`)—separating ensemble-size noise from pre-1997 degradation.
  - *Unweighted member quantiles & detrending inconsistency:* Pre-1997 years carry only `24.8%--25.1%` of member-year weight vs. `74.9%--75.2%` post-1997. Leaving `X` undetrended shifts detrended ERA5 Nov->DJF `R_tot` EMOS RPSS from `-0.096` to `-0.045`. Init-year `M` exceptions include `1980-11` (`M = 8--9`), `1997-11` (`M = 9`), `2002-11` (`M = 3`), `2007-11` (`M = 5`), `2004-05`/`2006-05` (`M = 1` silently dropped), and missing `qdrai`/`qover` in `1982--1983` and `2004--2006`.
- **Minimum Decisive Evidence to Resolve (CPU-Local Revision):**
  Upgrade EMOS to an `M_i`- and spread-aware specification (e.g., `sigma_i^2 = c + d S_i^2 / M_i` or `M_i`-dependent signal-to-noise shrinkage with inner-CV `lambda` and a uniform forecast-detrending policy across ERA5, USGS, and CFSv2); compute equal-year-weighted empirical quantiles alongside Weigel et al. (2007) `RPSS_D` / Ferro (2014) fair RPSS; report era-stratified skill with fixed-3-member subsampling on 1998--2018; and document all `M_i` exceptions and missing years behind `N = 33--38`.

---

### 10. `C10` — Thin Seasonal-Hydrology, Non-Stationary-Normals, and *Climate Services* Literature Positioning Overstates Novelty and Leaves 14 Uncited Bibliography Entries

- **Elo Score:** `1468.00` (0W--2L; lost to `C9` in Round 1 and `C8` in Round 2)
- **Severity:** `Moderate`
- **Classification:** `Literature Positioning, Overstated Novelty, & Bibliography Integrity`
- **Exact Location:** Section 1 (`\label{sec:intro}`, `.tex` L81--87; PDF p. 4), Section 2.1 (`.tex` L112; PDF p. 6), Sections 3.2--3.3 (`.tex` L170--189; PDF p. 8), Section 4.2 (`.tex` L289; PDF p. 11), Section 4.4 (`.tex` L311, L356; PDF pp. 12--13), Sections 5.1--5.3 (`.tex` L406--441; PDF pp. 16--17), `references.bib` (L1--210, L385--393)
- **Technical Critique:**
  The bibliography and literature framing do not reflect the mature seasonal hydrological forecasting, reanalysis-vs.-gauge evaluation, non-stationary climate normals, and water--energy climate-services literatures expected by *Climate Services*:
  1. **Bibliography hygiene and zero *Climate Services* citations:** Only `27` unique keys are cited while `14` unused entries remain in `references.bib`—`13` AI/ML/S2S weather entries (`references.bib` L11--170) left over from an earlier draft plus `brier1950` (L202--210), which sits uncited despite defining BSS in Section 3.3. Zero *Climate Services* articles are cited, only a single water--energy reference (`vanvliet2016`) supports the entire sector framing, the NOAA PSL NAO index (`.tex` L140) lacks a citation, and `xie2025e3smv3` (L385--393) omits its article locator/page field.
  2. **Overstated novelty in seasonal hydrology and reanalysis-vs.-gauge auditing:** Seasonal hydrological predictability cites only `koster2010streamflow`, omitting four decades of Ensemble Streamflow Prediction (ESP), initial-hydrologic-condition vs. climate-forcing attribution, and dynamical--statistical bridging—which directly predate Gap 2 (`.tex` L85) and Section 5.3's hybrid proposal (`.tex` L441). Both `"ECMWF HTESSEL"` (`.tex` L112, L289) and `"HCDN-2009"` (`.tex` L112) are invoked without citations, and North American ERA5-vs.-gauge hydrology evaluations are absent.
  3. **Overstated novelty of dual-reference normals and missing verification/coupled-hindcast foundations:** Section 5.2 (`.tex` L436) presents `"dual-reference reporting"` citing only `arguez2011normals`, overlooking that WMO formally codified a dual-normal standard nearly a decade ago (WMO-No. 1203, 2017) and that NOAA CPC has operated Optimal Climate Normals for three decades. Section 3.2--3.3 omits Epstein (1969) for RPS and hydrological Normal Quantile Transform foundations, while `yeager2022smyle` (CESM2 SMYLE, matching E3SMv3 S2S2D's semi-annual 24-month design) appears once in passing (`.tex` L83) with zero quantitative comparison in Sections 4.4 or 5.3.
- **Verified Audit Evidence:**
  - `27` cited keys vs. `41` entries in `references.bib` (`14` unused: `13` AI/ML/S2S keys in L11--170 + `brier1950` in L202--210).
  - `0` *Climate Services* citations; `1` hydrological forecasting citation (`koster2010streamflow`); `1` water--energy citation (`vanvliet2016`); `1` normals citation (`arguez2011normals`); uncited `"ECMWF HTESSEL"`, `"HCDN-2009"`, and NOAA PSL NAO data source; passing single mention of `yeager2022smyle`.
- **Minimum Decisive Evidence to Resolve (Revision):**
  Purge the 13 uncited AI/ML entries from `references.bib`, cite `brier1950` and independently verified references spanning the six literature gaps in Section 3 below, quantitatively benchmark E3SMv3 S2S2D ENSO/watershed results against CESM2 SMYLE (`yeager2022smyle`), and focus the manuscript's novelty claim tightly on quantifying probabilistic RPSS/REV inflation and secular drift divergence between ERA5 hydrology and unimpaired gauges alongside watershed-scale E3SMv3 S2S2D diagnostics.

---

## 2. Vulnerable Claims in Abstract & Highlights

### Highlights (`.tex` L38--42; `Highlights.txt` L1--5; PDF p. 1; Elsevier limit <= 85 chars)

1. **Highlight 2 (`.tex` L39; 82 chars):**
   > *"Soil moisture and ENSO deliver significant winter streamflow skill on USGS gauges."*
   - **Why Vulnerable (`C2`, `C5`, `C4`, `C3`):** Holds only under non-causal two-sided fold-detrended blocked CV with unadjusted 95% CIs; 0/4 USGS targets remain significant under frozen blocked CV, 0/12 survive two-sided BH-FDR, equal-weight 3-gauge composite CI spans zero (`[-0.04, +0.37]`), prospective 2009--2023 ONI+Soil collapses to negative RPSS on Clinch and French Broad due to opposite-sign ERA5-vs.-USGS drift, and `ONI + ERA5 soil` does not beat local-gauge `ONI + lagged Q`.
   - **Calibrated Replacement Guidance (<= 85 chars):** Qualify retrospective vs. operational drift and gauge baselines—e.g., *"Winter storage-ENSO skill holds retrospectively; opposing drift limits live use."* (80 chars).

2. **Highlight 3 (`.tex` L40; 82 chars):**
   > *"Reanalysis soil-to-runoff checks inflate summer baseflow skill relative to gauges."*
   - **Why Vulnerable (`C2`, `C3`):** While directionally sound and one of the manuscript's most durable findings, it omits that (a) ERA5 also diverges in secular *winter* trend sign from observed USGS gauges, and (b) 7-day midpoint bucketing inflates ERA5 JJA `ssro` (`+0.496` vs. `+0.210` without the boundary month).
   - **Calibrated Replacement Guidance (<= 85 chars):** Re-verify on exact calendar-month ERA5 and broaden to both summer skill inflation and winter trend divergence—e.g., *"Reanalysis runoff checks inflate summer skill and diverge from USGS winter trends."* (82 chars).

3. **Highlight 4 (`.tex` L41; 82 chars):**
   > *"E3SMv3 predicts ENSO to 15 months, yet weak winter coupling caps basin rain skill."*
   - **Why Vulnerable (`C8`, `C6`, `C7`):** Blurs the sharp contrast between November-start (weak atmospheric coupling; runoff skill inherited from Nov-1 soil initialization) and May-start Lead-3 (genuine coupled atmospheric forcing that outperforms May-causal statistical baselines on USGS winter flow, though single-member coupling remains weaker than ERA5).
   - **Calibrated Replacement Guidance (<= 85 chars):** Distinguish initialization-inherited Nov-L1 runoff skill from genuine May-L3 dynamical coupling—e.g., *"E3SMv3 predicts ENSO to 15 mo; Nov runoff skill reflects land memory, not rain."* (79 chars).

4. **Highlight 5 (`.tex` L42; 84 chars):**
   > *"Causal 25-year rolling normals restore winter temperature calibration under warming."*
   - **Why Vulnerable (`C1`):** Omits that this refers to a **contemporaneous (Lead-0)** NAO diagnostic (whereas causal Lead-1 NAO skill is strictly negative), misattributes a multinomial non-monotonicity and simultaneous model-retraining artifact to rolling normal updating, and hides a 13-year lag bias (51.7% of 2009--2023 ERA5 seasons still classified as hot).
   - **Calibrated Replacement Guidance (<= 85 chars):** Explicitly tag Lead-0 and reflect the revised ordinal + trend-aware normal comparison—e.g., *"Ordinal calibration and trend-aware normals resolve Lead-0 winter NAO drift."* (76 chars).

### Abstract (`.tex` L46; PDF p. 2)

1. **Domain & Gauge Characterization:**
   > *"Over the Tennessee Valley ($34.0^\circ$--$37.8^\circ$N, $90.5^\circ$--$81.0^\circ$W; 1983--2024), we evaluate 1--4 season tercile probabilities of temperature, precipitation, partitioned ERA5 runoff, and unregulated streamflow at three U.S.\ Geological Survey (USGS) gauges under 5-fold 1-year-purged blocked cross-validation."*
   - **Why Vulnerable (`C4`, `C3`, `C5`):** The bounding box covers `3.41x` the Tennessee River watershed (`~71%` outside TVA), the three gauges cover `9.2%` of TVA (`2.7%` of the box), French Broad (`03455000`) is non-HCDN (`hcdn=False`) with minor upstream impoundments, ERA5 hydrology uses 7-day midpoint bucketing leaking across seasonal boundaries, and inner LOO-CV lacks the 1-year purge.
   - **Calibrated Guidance:** State watershed-masked (HUC-06) domain and expanded HCDN-2009 gauge coverage after revision (or explicitly distinguish the regional box from the gauged tributary sub-basins and qualify French Broad's minimally regulated, non-HCDN status).

2. **Atmospheric Teleconnection Skill & Unbootstrapped REV:**
   > *"Strictly causal teleconnection baselines show modest atmospheric skill only for winter precipitation (Daymet Lead-1 $\mathrm{RPSS}=+0.079$, dry $\mathrm{REV}_{\max}=+0.30$), with no skill in other seasons or temperature."*
   - **Why Vulnerable (`C9`, `C7`):** Omits that Daymet Lead-1 RPSS (`+0.079 [-0.021, +0.174]`) spans zero, cites an unbootstrapped peak `REV_max` that conflicts with Table 2's JSON reconciliation, and overlooks CPC ONI's centered 30-year base-period look-ahead.
   - **Calibrated Guidance:** Pair `+0.079` with its 95% CI, state explicitly that winter precipitation skill is statistically non-significant against climatology, report bootstrapped REV (or integrated REV) verified on trailing-window Niño-3.4 anomalies, and align Table 2 values exactly to JSON outputs.

3. **Headline Winter & Summer Hydrological Claims:**
   > *"By contrast, autumn soil moisture combined with ENSO yields statistically positive winter runoff skill on ERA5 ($\mathrm{RPSS}=+0.377$, $\mathrm{REV}_{\max}=+0.74$) and all three unimpaired USGS gauges ($\mathrm{RPSS}=+0.107$ to $+0.225$, $\mathrm{REV}_{\max}=+0.31$--$+0.68$), whereas ERA5-on-ERA5 summer baseflow skill ($+0.496$) substantially overstates gauged USGS summer skill ($+0.099$--$+0.213$)."*
   - **Why Vulnerable (`C2`, `C5`, `C3`, `C4`, `C9`):** (a) Winter USGS significance holds only under non-causal two-sided fold-detrending without BH-FDR control and collapses under frozen/prospective 2009--2023 verification due to opposite-sign ERA5 drying vs. USGS wetting drift; (b) `ONI + ERA5 soil` is statistically indistinguishable from real-time gauge-only `ONI + lagged Q`; (c) summer USGS range `+0.099--+0.213` selectively conflates 3-gauge composite Soil-only (`+0.099`) with French Broad Persistence (`+0.213`) while omitting null Clinch (`-0.029`/`-0.003`) and Buffalo (`+0.032`/`+0.061`); and (d) `REV_max` values are unbootstrapped dry-tail peaks only.
   - **Calibrated Guidance:** Report exact-calendar-month ERA5 results, explicitly distinguish retrospective detrended skill from causal prospective skill under opposite-sign reanalysis/gauge drift, benchmark directly against `ONI + lagged USGS Q`, report the full gauge range (including null summer gauges) cleanly separated by predictor family, and attach bootstrap uncertainty and BH-FDR context.

4. **Dynamical Benchmarks & Internal Coupling:**
   > *"Under non-negative Normal-Quantile EMOS, illustrative October-initialized NOAA~CFSv2 precipitation shows near-zero skill, while 77 initialized E3SMv3~S2S2D hindcasts predict Ni\~{n}o-3.4 out to 15~months ($r=0.964$ to $0.594$) and correlate significantly with winter USGS streamflow ($r=+0.410$ Lead~1; $+0.393$ Lead~3) despite weak November-start precipitation coupling ($r=+0.14$ internal vs.\ $+0.39$ observed)."*
   - **Why Vulnerable (`C7`, `C5`, `C8`, `C6`):** Omits that E3SMv3 EMOS RPSS CIs span zero on USGS (`+0.107`, `+0.143`) and 0/53 E3SM correlations survive BH-FDR; masks that Nov-L1 USGS correlation is driven by initialized November land storage (`partial r = +0.040`) whereas May-L3 is the genuine coupled signal (and actually beats May-causal statistical baselines on matched years, `p = 0.036`); leaves CFSv2's wrong-sign ENSO and 2011/2012 shift undiagnosed; and uses homoscedastic spread-blind EMOS across 3 vs. 6--10 member eras.
   - **Calibrated Guidance:** Report issue-date-matched, common-period probabilistic comparisons using `M_i`/spread-aware EMOS with exact `(1/3, 1/3, 1/3)` reference invariance, explicitly contrast Nov-L1 land-initialization memory against May-L3 coupled atmospheric forcing (including the matched Lead-3 USGS win over May-causal baselines), and summarize the CFSv2 ENSO-sign diagnosis.

5. **Non-Stationarity & Rolling Normal Claim:**
   > *"Finally, secular warming shifts 9--11 of 15 recent seasons (2009--2023) into frozen upper-tercile heat; adopting a causal 25-year rolling normal restores winter NAO temperature calibration ($\mathrm{RPSS}=+0.159$, $\mathrm{BSS}=+0.079$)."*
   - **Why Vulnerable (`C1`, `C2`):** Contradicts the Abstract's earlier "no skill in ... temperature" statement unless clearly labeled as a **contemporaneous (Lead-0)** diagnostic; attributes an unconstrained multinomial + model-retraining artifact to rolling normal updating; ignores the 13-year lag bias and precipitation skill degradation; and omits the opposite-sign ERA5-vs.-USGS winter runoff drift over 2009--2023.
   - **Calibrated Guidance:** State explicitly that the NAO calibration diagnostic is **contemporaneous (Lead-0)**, report the 2x2 factorial ordinal-model results comparing trailing moving windows (`W = 10--30 yr`) against causal annually updated trend-adaptive normals across both temperature and precipitation, and highlight the concurrent ERA5-vs.-USGS hydrological drift.

### Related High-Visibility Frontmatter: Practical Implications (`.tex` L71--74; PDF p. 3)

- **Item 1 (`.tex` L71):** *"Combining autumn root-zone and deep soil moisture with the causal Oceanic Niño Index (ONI) delivers statistically reliable winter streamflow tercile probabilities across independent unregulated USGS tributaries ($\mathrm{RPSS} = +0.11$ to $+0.23$; dry-winter $\mathrm{REV}_{\max} = +0.60$--$+0.68$), supporting winter flood-control and spring refill decisions across a broad range of utility cost--loss ratios ($0.15 \le C/L \le 0.55$)."*
  - **Calibrated Guidance (`C2`, `C9`, `C4`):** Remove `"winter flood-control"` from claims grounded in dry-tercile REV (wet-tercile `BSS_hi` spans zero on every gauge and composite `REV_hi < 0` across `0.10 <= C/L <= 0.35`), replace `+0.60--+0.68` with the full gauge range (`+0.31--+0.68` if Buffalo is included) and bootstrapped significant `C/L` band (`0.30--0.40` on the current composite), and center operational winter guidance on local-gauge `ONI + lagged Q` unless ERA5 soil proves robust under prospective drift.

---

## 3. Literature Gaps to Independently Verify

> **Verification Requirement:** Every candidate citation below is flagged for topical relevance only. Authors must programmatically verify exact authorship, full title, journal, volume/issue/pages, year, and DOI via authoritative databases (CrossRef / OpenAlex / publisher records) before adding any entry to `references.bib`.

1. **Water--Energy *Climate Services* Uptake & Reservoir Decision-Value Realism** *(currently 0 *Climate Services* citations; only `vanvliet2016`)*:
   - Bruno Soares et al. (2018), *Climate Services* — seasonal climate forecast adoption and decision barriers in European water and energy sectors.
   - Goodess et al. (2019), *Climate Services* — co-production and decision-value frameworks for energy-sector seasonal climate services.
   - Anghileri et al. (2016), *Water Resour. Res.* — nonlinear, constraint-dependent mapping from seasonal inflow forecast skill to hydropower/reservoir economic value.
   - Turner et al. (2017), *Hydrol. Earth Syst. Sci.* — multipurpose reservoir operating trade-offs under seasonal streamflow forecasts (contextualizing limitations of static binary REV).

2. **Seasonal Hydrological Forecasting, ESP, & Dynamical--Statistical Hybridization** *(currently only `koster2010streamflow`; needed to calibrate Gap 2 and Section 5.3 novelty)*:
   - Day (1985), *J. Water Resour. Plan. Manag.* — foundational Ensemble Streamflow Prediction (ESP) framework.
   - Wood & Lettenmaier (2008), *Geophys. Res. Lett.* — attribution of seasonal streamflow predictability to initial hydrologic conditions (IHC) vs. meteorological forcing.
   - Shukla & Lettenmaier (2011), *Hydrol. Earth Syst. Sci.* — CONUS-scale attribution of soil-moisture/snow vs. climate-forcing seasonal hydrologic skill.

3. **ERA5 / HTESSEL Land-Surface Hydrology & HCDN-2009 Unimpaired Gauge Benchmarks** *(both terms invoked uncited at `.tex` L112, L289)*:
   - Balsamo et al. (2009), *J. Hydrometeorol.* — ECMWF HTESSEL revised land-surface hydrology formulation.
   - Lins (2012), *USGS Fact Sheet 2012--3047* — official definition and screening criteria of the USGS HCDN-2009 unimpaired reference gauge network.
   - Tarek et al. (2020), *Hydrol. Earth Syst. Sci.* — evaluation of ERA5 reanalysis hydrology against observed North American river gauges.

4. **Non-Stationary Climate Normals, Optimal Climate Normals, & WMO Dual-Normal Standards** *(currently only `arguez2011normals`; needed to calibrate Section 5.2 novelty)*:
   - World Meteorological Organization (2017), *WMO Guidelines on the Calculation of Climate Normals* (WMO-No. 1203) — formal codification of dual-normal reporting.
   - Huang et al. (1996), *J. Climate* & O'Lenic et al. (2008), *Wea. Forecasting* — NOAA CPC operational Optimal Climate Normals (variable-specific trailing windows).
   - Livezey et al. (2007), *J. Appl. Meteor. Climatol.*; Wilks (2013), *J. Appl. Meteor. Climatol.*; Risbey et al. (2021), *Nature Commun.* — lag-bias vs. sampling-variance trade-offs of trailing unweighted normals vs. trend-adaptive normals.

5. **Probabilistic Verification, Fair Finite-Ensemble Scoring, NQT, Multiple Testing, & Signal-to-Noise Diagnostics**:
   - **Brier (1950)** (`brier1950`, *Mon. Wea. Rev.* 78, 1--3) — **already in `references.bib` (L202--210) but uncited**; add `\citep{brier1950}` at `.tex` L182.
   - Epstein (1969), *J. Appl. Meteor.* — original Ranked Probability Score definition (missing at Eq. 1, `.tex` L175).
   - Kelly & Krzysztofowicz (1997), *Stoch. Hydrol. Hydraul.* & Bogner et al. (2012), *Hydrol. Earth Syst. Sci.* — Normal Quantile Transform (NQT) foundations for hydrological post-processing (missing at Section 3.2, `.tex` L170).
   - Ferro (2014), *Quart. J. Roy. Meteor. Soc.* — fair proper skill scores (`fair RPSS`) for finite, varying-size ensembles (complementary to `weigel2007rpss` `RPSS_D`).
   - Benjamini & Hochberg (1995), *J. Roy. Stat. Soc. B* — Benjamini--Hochberg FDR control for multi-way skill matrices.
   - Scaife & Smith (2018), *npj Climate Atmos. Sci.* — signal-to-noise paradox and ensemble-mean vs. single-member correlation inflation (directly grounding Section 4.4 / Fig. 4c).
   - **Yeager et al. (2022)** (`yeager2022smyle`) — already cited once in passing (`.tex` L83); add quantitative benchmarking of E3SMv3 S2S2D ENSO and regional skill against CESM2 SMYLE in Sections 4.4 and 5.3.

6. **Bibliography Hygiene & Missing Data Metadata (Directly Verified in `references.bib`):**
   - Purge the 13 uncited AI/ML/S2S entries left over in `references.bib` L11--170 (`vitart2017s2s`, `vitart2022s2sai`, `vaswani2017attention`, `lam2023graphcast`, `bi2023pangu`, `nguyen2023climax`, `rasp2024wb2`, `nathaniel2024chaosbench`, `chen2024fuxis2s`, `kochkov2024neuralgcm`, `price2025gencast`, `wang2024orbit`, `wang2025orbit2`).
   - Add an authoritative citation/URL entry for the monthly NOAA Physical Sciences Laboratory NAO index referenced at `.tex` L140.
   - Verify whether `xie2025e3smv3` (`references.bib` L385--393) requires an article locator in `pages` for Elsevier reference formatting.

---

## 4. Machine-Readable Triage JSON Block

```json
[
  {
    "id": "C2",
    "title": "Opposite-Sign ERA5 vs. USGS Secular Runoff Drift, Non-Causal Fold-Detrending, and Omitted Real-Time Local-Gauge Baselines Undermine Operational Winter Streamflow Claims",
    "severity": "Fatal",
    "classification": "Hydrological Non-Stationarity, Predictor Attribution, & Baseline Completeness",
    "location": "Sec. 4.2 & 4.5, Tables 3 & 6, Abstract (.tex L46, L71, L156-168, L249-290, L361, L421)",
    "summary": "ERA5 autumn soil moisture and DJF subsurface drainage drifted drier over 1983-2024 while observed unimpaired USGS winter discharge shifted strongly wetter, causing prospective 2009-2023 ONI+Soil skill to collapse to negative RPSS on Clinch (-0.233/-0.582) and French Broad (-0.149/-0.156). Table 3 relies on non-causal two-sided fold-detrending (0/4 USGS targets are significant under frozen blocked CV), omits the zero-reanalysis ONI + lagged USGS Q baseline (which matches or beats ONI + ERA5 soil), masks ONI degradation on Clinch (p = 0.0064), and omits negative USGS MAM/SON seasons.",
    "recommended_action": "Add USGS gauges to the Sec. 4.5/Fig. 5 non-stationarity audit and revise the ERA5-only drying interpretation; report frozen, symmetrically (X, y)-detrended, and causal rolling/expanding CV across all 4 seasons in Table 3; add ONI + lagged Q, ONI + Q + ERA5 soil, sw23-only, and sw4-only ablations with paired tests and recalibrate Table 6 tiers."
  },
  {
    "id": "C7",
    "title": "Asymmetric Issue-Date Timing, Mixed Periods in Fig. 3b, Omitted Matched Hydrological Head-to-Head Tests, and Undiagnosed CFSv2 Pathologies Compromise Benchmark Fairness",
    "severity": "Major",
    "classification": "Dynamical Benchmark Fairness, Issue-Date Alignment, & CFSv2 Diagnostics",
    "location": "Sec. 4.3-4.4, Fig. 3b, Tables 4 & 6 (.tex L90, L140-147, L300-305, L313-345, L421-422)",
    "summary": "Evaluating Oct-1 CFSv2 and Nov-1 E3SMv3 solely against Dec-1 SON statistical baselines grants a 1-2 month information handicap (switching to JAS/ASO cuts DJF runoff RPSS sharply). Fig. 3b mixes 1981-2019, 1983-2019, and 1983-2023 periods under a 'Matched-period RPSS' caption, omits a common-period May-L3 USGS head-to-head where E3SM actually beats May-causal baselines (p = 0.036), leaves CFSv2's wrong-sign ENSO teleconnection (r = -0.280) and 2011/2012 regime shift undiagnosed, and uses non-causal centered 30-yr CPC ONI normals.",
    "recommended_action": "Add strictly issue-date-matched statistical baselines (JAS for Oct-1 CFSv2; ASO for Nov-1 E3SM; FMA/MAM for May-1 E3SM L3) alongside Dec-1 updates; add a common-period matched L1/L3 hydrological head-to-head table and corrected Fig. 3b; report the CFSv2 ENSO-sign and 1983-2011 vs. 2012-2023 shift diagnostic; verify ONI robustness with trailing-window Nino-3.4 anomalies."
  },
  {
    "id": "C1",
    "title": "\"Winter NAO Paradox\" and Causal 25-Year Rolling Normal Claims Are Confounded by Multinomial Non-Monotonicity, Simultaneous Retraining, 13-Year Lag Bias, and Unqualified Lead-0 Framing",
    "severity": "Fatal",
    "classification": "Non-Stationarity, Model Specification, & Reference-Normal Confounding",
    "location": "Highlights #5, Abstract, Sec. 4.5, Table 5, Fig. 5d (.tex L42, L46, L74, L158-163, L361-397, L433-437)",
    "summary": "The frozen winter NAO collapse is driven primarily by unconstrained multinomial logistic regression fitting inverted slopes on n_tr = 25 (0/15 hot predictions), which disappears under frozen ordinal Normal-Quantile EMOS (+0.157 ERA5, +0.123 Daymet). Regime 3 confounds normal updating with unpurged model retraining (FrozenNorm+RollingModel beats RollingNorm+RollingModel on every ERA5 metric; Daymet REL_hi worsens +63%), leaves a 13-yr lag bias (51.7% hot ERA5 seasons) while hurting DJF ONI->P (+0.061 to +0.008), omits Lead-0 qualification in Highlights/Abstract, and misprints Table 5 HSS.",
    "recommended_action": "Replace unconstrained multinomial softmax with an ordinal specification (proportional-odds logistic or Normal-Quantile EMOS), run the 2x2 factorial ablation (Frozen vs. Rolling normal x model) with consistent 1-yr purge [t-26, t-2], benchmark W in {10, 15, 20, 25, 30} vs. causal annually updated expanding linear-trend normals, explicitly label Lead-0 NAO in Highlights/Abstract, and fix Table 5 HSS."
  },
  {
    "id": "C3",
    "title": "7-Day Midpoint-Bucketed ERA5 Archive Violates Strict Zero-Overlap Causality, Transfers Boundary Storms Across Seasons, and Flips 14% of Winter/Autumn Terciles",
    "severity": "Major",
    "classification": "Temporal Aggregation & Causal Boundary Leakage",
    "location": "Sec. 2.1-2.2, Table 1, Tables 3 & 4 (.tex L110, L140, L249-290, L329-336)",
    "summary": "Bucketing contiguous 7-day ERA5 accumulations by midpoint leaks 1-3 days across SON/DJF and MAM/JJA boundaries (directly violating Sec. 2.2's zero-overlap causality guarantee), spills storms into 5-week Dec/Jun months (r = +0.363/+0.492 vs. -0.025/-0.068 in 4-week months), creates 35-day Februaries, flips 14.3% (6/42) of DJF/SON precipitation terciles vs. exact calendar-month ERA5, concentrates ERA5 skill in boundary months (JJA ssro drops +0.496 to +0.210 without May), and carries an undocumented +0.39 to +2.18 C T_2m offset.",
    "recommended_action": "Replace the 7-day midpoint-bucketed archive with exact calendar-month ERA5 monthly-averaged land/runoff fields (ro, sro, ssro, swvl2-4 from Copernicus CDS on the identical spatial/temporal convention as exact ERA5), recompute Tables 3-4, and report a boundary-free seasonal sensitivity check (Sep-Oct / Mar-Apr soil predictors vs. exact SON/MAM)."
  },
  {
    "id": "C4",
    "title": "Oversized Bounding Box (3.4x Watershed), <10% 3-Gauge Coverage, Non-HCDN Mislabeling, Equal-Weighting Bias, and Unnecessary DJF 1997 Deletion Distort Regional Verification",
    "severity": "Major",
    "classification": "Spatial Scale Mismatch, Gauge Representativeness, & Composite Aggregation",
    "location": "Sec. 2.1 & 4.2, Fig. 1a, Tables 1, 3, 4, 6 (.tex L101, L112-113, L271-290, L338-340, L421, L424, L447)",
    "summary": "The rectangular box covers 3.41x the actual TVA watershed (70.7% outside TVA) while 3 gauges cover 9.2% of TVA (2.7% of the box), leaving central/southern provinces unrepresented and weak east-west coupling (r = 0.36-0.38). Table 3 omits null JJA rows for Clinch (-0.029) and Buffalo (+0.032), mislabels French Broad (49.2% area, hcdn=False) as 'zero dam regulation', overweights Buffalo 2.8x via equal weighting (area-weighting flips DJF ONI+Soil and E3SM L3 to significant while halving JJA soil RPSS), and needlessly deletes observed DJF 1997 (swinging DJF ONI+Soil +0.185 to +0.260).",
    "recommended_action": "Mask predictors to the HUC-06 Tennessee River watershed split into Upper/Eastern vs. Middle/Lower sub-basins; expand public USGS NWIS validation with additional HCDN-2009 gauges (e.g., Emory 03540500, Sequatchie 03571000, Powell 03531500, Little River 03497300); report all gauges across all seasons with both area-weighted and equal-weight composites plus N=40/42 sensitivity; qualify French Broad's non-HCDN status."
  },
  {
    "id": "C5",
    "title": "Statistical Inference & Pipeline Flaws: Zero Multiple-Testing Control (BH-FDR), Broken EMOS b = 0 Invariance, Unpurged Inner CV, and Gap-Wrapping Circular Block Bootstrap",
    "severity": "Major",
    "classification": "Statistical Inference, Multiple Testing, & Verification Pipeline Rigor",
    "location": "Sec. 3.1-3.3, Eq. 1, Tables 2-4 & 6 (.tex L156-197, L205-290, L313-348, L410-431)",
    "summary": "Zero BH-FDR control is applied across large evaluated matrices (0/53 E3SM correlations, 0/50 E3SM EMOS RPSS, 0/48 ERA5 p_vs_Pers, ERA5 DJF ssro L2, and 0/12 USGS Soil-only/Persistence/two-sided ONI+Soil survive BH-FDR q < 0.05). Scoring EMOS against imbalanced empirical p_ref breaks b = 0 invariance (anti-correlated E3SM May->JJA_Y2 Precip r = -0.275 earns significant RPSS = +0.0093). Inner LOO-CV lacks a 1-yr purge despite sw4 ACF_1 up to 0.394, and fixed L = 2 circular OOF blocking wraps 2024 onto 1983, bridges multi-year missing gaps, flips borderline significance across L = 1..4 and K = 4..7, and mis-resamples pooled E3SM members.",
    "recommended_action": "Publish full verification matrices (in Supplementary Information) with per-family BH-FDR q-values and recalibrate Table 6 tiers; align EMOS and p_ref to exact (1/3, 1/3, 1/3) so b = 0 gives RPSS = 0 identically; add 1-yr purging and fold-internal scaling to inner CV; replace circular OOF blocking with gap-respecting moving/stationary block bootstrap (with L = 1..5, K = 4..7, and year-clustered E3SM checks)."
  },
  {
    "id": "C8",
    "title": "Confounded E3SMv3 Internal Teleconnection Diagnostic: Apparent Nov-L1 Runoff Coupling Is an Initialized Soil-Memory Artifact, and Ensemble-Mean Correlations Inflate May-L3 Fidelity",
    "severity": "Major",
    "classification": "Dynamical Process Attribution & Teleconnection Diagnostics",
    "location": "Sec. 4.4, Fig. 4c, Fig. 1a, Sec. 2.3 & 5.3, Highlights #4, Abstract (.tex L41, L46, L106, L147, L352, L356, L441, L449)",
    "summary": "Conditioning on E3SM's own staged November (lead_month=1) ELM soil water collapses Nov-L1 internal r(Nino-3.4, QRUNOFF) from +0.341 to +0.040, proving apparent Nov-L1 runoff coupling is an initialization-inherited land-memory confound rather than dynamical ENSO forcing (whereas May-L3 partial r remains +0.678). Comparing ensemble-mean May-L3 coupling (+0.601/+0.646) against single-realization ERA5 inflates fidelity via 1/M noise averaging (single-member r and physical slopes trail ERA5 by 23-28%), while already-staged Gulf SST (gulf_C) explains the Nov-L1 vs. May-L3 coupling gap.",
    "recommended_action": "Update Fig. 4c and Sec. 4.4 to report partial correlations r(Nino-3.4_DJF, QRUNOFF_DJF | Land_init), equal-year-weighted single-member correlations, physical slopes (mm d^-1 C^-1), unbiased ANOVA RPC/SNR, era-stratified (1981-1996 vs. 1998-2018) coupling, and the staged Gulf SST (gulf_C) and external-coupling pathway diagnostics."
  },
  {
    "id": "C9",
    "title": "Binary Dry-Tercile REV Misrepresents Flood-Control and Thermal-Derating Operations, Masks Wet-Tail Failure, Reports Unbootstrapped Peak-REV Inflation, and Conflicts with Table 2 JSON Outputs",
    "severity": "Major",
    "classification": "Decision-Utility Translation, Metric Validity, & Practitioner Claim Calibration",
    "location": "Practical Implications #1-2, Sec. 3.3, 4.1-4.3, 5.1, Fig. 3, Tables 2, 3, 6 (.tex L46, L71-72, L191-196, L216-229, L272-277, L295-306, L406-424, L449)",
    "summary": "Dry-tercile REV (+0.60-+0.68) is misapplied to winter flood control while wet-tercile flood skill (BSS_hi) spans zero on every USGS gauge and composite wet REV_hi is negative across low C/L (0.10-0.35). Static binary tercile REV misrepresents coupled flood/refill storage trade-offs and compound JJA (low-Q, high-T) thermal compliance; unbootstrapped peak REV inflates null models (DJF Precip L4 REV_max = +0.37) and overstates useful C/L (USGS dry REV > 0 only at 0.30-0.40, not 0.15-0.55); Table 2 REV_max conflicts with both ERA5 and Daymet JSON outputs; USGS dry REL is 21x ERA5 with non-monotonic bins; numeric ranges conflict across sections.",
    "recommended_action": "Add 5,000-draw block-bootstrap 95% CIs to all REV curves, plot both dry (c = 0) and wet (c = 2) REV in Fig. 3c with integrated positive REV, add a 3-category asymmetric flood/refill utility matrix plus Q15/Q20, Q80/Q85, and compound JJA (low-Q, high-T) checks, reconcile Table 2 REV_max against ERA5/Daymet JSONs, decouple flood-control claims from dry REV, and harmonize numeric ranges."
  },
  {
    "id": "C6",
    "title": "Ensemble-Size Heterogeneity (3 vs. 6-10 Members) Breaks Homoscedastic EMOS, Biases Empirical Terciles, and Omits Weigel/Ferro Finite-Ensemble RPSS Debiasing",
    "severity": "Major",
    "classification": "Dynamical Calibration & Ensemble-Size Heterogeneity",
    "location": "Sec. 2.3, 3.2-3.3, 4.4, Table 4 & fn. ddagger, Fig. 4b (.tex L147, L170, L175, L313-348)",
    "summary": "Homoscedastic spread-blind EMOS (hardcoded lambda = 3, ignoring M_i and S_i^2) pools 3-member (1981-1996) and 6-10 member (1998-2018) E3SMv3 means into one standardization, issuing 2.3x-4.5x sharper overconfident probabilities in noisy M = 3 years (RPSS -0.123 to -0.159 vs. +0.050 to +0.174 in M >= 6). Unweighted empirical member pooling gives post-1997 years ~75% weight; empirical counts omit Weigel et al. (2007) RPSS_D / Ferro (2014) fair RPSS; ERA5 Table 4 rows inconsistently detrend X (triggering Fold-0 -0.843); and M_i exceptions/missing years behind N = 33-38 go undocumented.",
    "recommended_action": "Upgrade EMOS to an M_i- and spread-aware form with inner-CV lambda and a uniform forecast-detrending policy across ERA5, USGS, and CFSv2; compute equal-year-weighted empirical member quantiles alongside Weigel RPSS_D / Ferro fair RPSS; report era-stratified skill with fixed-3-member subsampling on 1998-2018; document all M_i exceptions and missing years."
  },
  {
    "id": "C10",
    "title": "Thin Seasonal-Hydrology, Non-Stationary-Normals, and Climate Services Literature Positioning Overstates Novelty and Leaves 14 Uncited Bibliography Entries",
    "severity": "Moderate",
    "classification": "Literature Positioning, Overstated Novelty, & Bibliography Integrity",
    "location": "Sec. 1, 2.1, 3.2-3.3, 4.2, 4.4, 5.1-5.3, references.bib (.tex L81-87, L112, L170-189, L289, L311, L356, L406-441; .bib L1-210)",
    "summary": "Only 27 unique sources are cited while 14 entries remain unused in references.bib (13 leftover AI/ML/S2S keys plus uncited brier1950), with zero Climate Services citations and minimal grounding in ESP/seasonal hydrology, ERA5-vs.-gauge evaluations, WMO/CPC dual and Optimal Climate Normals, NQT/RPS foundations, or quantitative comparison with CESM2 SMYLE (yeager2022smyle); HTESSEL, HCDN-2009, and the NOAA PSL NAO index are invoked without citations.",
    "recommended_action": "Purge the 13 uncited AI/ML entries from references.bib, cite brier1950 and independently verified foundational references across seasonal hydrology, ERA5-vs.-gauge validation, non-stationary normals, probabilistic verification, and Climate Services decision-value literature, benchmark E3SMv3 against CESM2 SMYLE, and sharpen novelty claims around ERA5-vs.-gauge probabilistic inflation/drift and watershed-scale E3SMv3 diagnostics."
  }
]
```

