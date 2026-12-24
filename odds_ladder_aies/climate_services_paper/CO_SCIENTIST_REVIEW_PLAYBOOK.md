# Using Google DeepMind AI Co-Scientist to Review & Revise This Manuscript

**Target Manuscript:** `manuscript/climate_services_main.pdf` ([`climate_services_main.tex`](manuscript/climate_services_main.tex))  
**Working Title:** *Seasonal-to-Annual Probabilistic Outlooks for Regional Water--Energy Planning: Teleconnection Baselines, Land-Memory Hydrology, Dynamical Benchmarks, and Non-Stationarity in the Tennessee Valley*  
**Target Journal:** *Climate Services* (Elsevier)  
**Scope Contract:** [`../revision_package/OPTION_A_CLIMATE_SERVICES_PLAN.md`](../revision_package/OPTION_A_CLIMATE_SERVICES_PLAN.md)  
**Prior Audit Lessons:** [`../revision_package/CRITICAL_REVIEW_AIES_REJECTION.md`](../revision_package/CRITICAL_REVIEW_AIES_REJECTION.md)

---

## 1. Core Mental Model: How to Get Real Value from AI Co-Scientist

Google DeepMind's **AI Co-Scientist** is a **multi-agent research system** (Supervisor, Generation, Reflection, Ranking/Tournament, Proximity, Evolution, and Meta-Review agents) designed to spend extended test-time compute generating, critiquing, debating, and ranking scientific hypotheses against a structured **Research Goal**.

Do **not** use Co-Scientist like a single-turn copyeditor ("proofread my LaTeX"). Instead, split the workflow cleanly between Co-Scientist and your local repo:

| Task | Use **AI Co-Scientist** | Do **Locally in This Repo** |
|---|---|---|
| Adversarial stress-testing (statistical validity, causal leakage, reanalysis circularity, fair baselines, physical mechanisms, decision-utility assumptions) | **Best fit** (Reflection + Ranking tournament) | Secondary |
| Designing & ranking high-leverage sensitivity tests and reframing strategies to resolve tough reviewer objections | **Best fit** (Evolution + Meta-Review) | Implement & execute in `scripts/` |
| Literature positioning & identifying missing prior work or overstated novelty | **Strong** | Programmatically verify every DOI, author list, and claim against `manuscript/references.bib` |
| Direct `.tex` rewriting, equation/figure polishing, exact numerical verification against `results/*.json` | Weak / risky | **Best fit** (direct access to code, data, and LaTeX) |

---

## 2. Pre-Flight Checklist & Input Bundle

Before launching a run in your Co-Scientist portal (Workbench / Gemini Enterprise / institutional DOE tenant):

1. **Confirm institutional / data policy:** Ensure you are inside your authorized institutional tenant (with no training on uploaded unpublished drafts) before uploading pre-publication manuscripts or internal results.
2. **Prepare the upload bundle:**
   - **Required:** Compiled manuscript PDF — `manuscript/climate_services_main.pdf` (gives Co-Scientist access to rendered figures, captions, and tables together).
   - **Optional (recommended if multi-file upload is available):** 3–6 key benchmark papers your *Climate Services* reviewers will compare against (e.g., Weigel et al. 2007 on RPSS, Richardson 2000 on REV, Koster et al. 2010 on soil-moisture/streamflow memory, Becker/Kirtman NMME verification, Arguez & Vose 2011 on rolling normals).
   - **Optional for Pass 2 only:** Keep `results/usgs_independent_validation.json` and `../revision_package/CRITICAL_REVIEW_AIES_REJECTION.md` handy locally—you can either hold back the USGS validation in Pass 1 to see whether Co-Scientist independently flags ERA5-to-ERA5 hydrological circularity, then bring USGS in during Pass 2, or explicitly mention it as an available asset in Pass 2.
3. **Always include the Hard Constraints block** in every Research Goal. Without explicit constraints, Co-Scientist's Generation and Evolution agents will propose deep-learning baselines, sub-seasonal Days 1–90 tasks, or new coupled ESM simulations that violate the non-overlap contract with `HEADWATER-FM` and your local-CPU budget.

---

## 3. Experiment 1 (Pass 1) — Adversarial Peer Review & Vulnerability Tournament

**Goal:** Use Co-Scientist's Generation, Reflection, and Ranking agents to discover, debate, and Elo-rank the most dangerous scientific and methodological objections a strict *Climate Services* reviewer or editor would raise.

**Input to attach:** `manuscript/climate_services_main.pdf`

**Copy-paste Research Goal:**

```text
Research Goal:
Conduct a rigorous, adversarial pre-submission peer review of the attached
manuscript targeting the Elsevier journal *Climate Services*.

Objective:
Identify, stress-test, debate, and rank the most consequential scientific,
statistical, hydrological, dynamical-benchmarking, and decision-utility
weaknesses that could trigger rejection or major revision.

Priority technical areas to probe deeply:
1. Hydrological land-memory circularity & observational truth:
   The headline finding uses antecedent ERA5 soil moisture (sw23/sw4) to predict
   ERA5 total and subsurface runoff (RPSS = +0.377 to +0.496, REV_max = +0.71 to
   +0.74), aggregated from a 7-day block-midpoint-bucketed ERA5 hydrological
   archive. Probe potential reanalysis land-model autocorrelation/circularity,
   7-day midpoint bucketing artifacts near season boundaries, and the lack of
   independent stream-gauge validation in the current text.
2. Experimental design & statistical inference:
   Audit the 5-fold, 1-year-purged blocked cross-validation (1983-2024), strict
   causal lag alignment of ONI/NAO/soil-moisture predictors, 5,000-draw circular
   block-bootstrap intervals (block length & serial correlation), and multiple
   testing / false discovery across the season x lead x variable matrix.
3. Fairness and completeness of dynamical benchmarks:
   Audit the non-negative Normal-Quantile EMOS calibration applied to NOAA CFSv2
   (October-initialized precipitation only) and E3SMv3 S2S2D (77 May/Nov cases,
   1980-2018, 3-10 members). Identify any remaining apples-to-oranges asymmetries
   (e.g., ensemble size, period mismatch 1980-2018 vs. 1983-2024, missing CFSv2
   temperature or other start months, internal vs. external teleconnection test).
4. Non-stationarity & the three climatological reference regimes:
   Scrutinize frozen historical normals vs. fold-detrended anomalies vs. causal
   25-year rolling normals, including the winter NAO paradox resolution and
   whether rolling normals introduce their own sampling variance or lag bias.
5. Decision-utility translation (Climate Services audience fit):
   Audit Richardson Relative Economic Value (REV) assumptions (static binary
   cost-loss ratio C/L vs. real multipurpose reservoir / thermal-derating
   operations), bounding-box averaging over mountainous vs. flat sub-basins, and
   whether operational claims outrun the evidence in the figures and tables.
6. Literature positioning & novelty:
   Identify critical missing literature in seasonal hydrological forecasting,
   probabilistic verification, non-stationary normals, or water-energy climate
   services, and flag any overstated novelty claims.

Evaluation criteria for the Reflection and Ranking agents:
Rank critiques by:
  (a) Severity to the paper's core scientific conclusions,
  (b) Probability that a senior hydrometeorology / climate-services reviewer
      raises the point, and
  (c) Concrete verifiability against specific sections, tables, or figures in
      the attached manuscript.
Exclude purely stylistic copyedits.

Hard constraints (DO NOT propose any of the following):
- Do NOT propose adding deep learning or machine-learning foundation models
  (this manuscript intentionally evaluates transparent statistical baselines and
  dynamical ensembles only).
- Do NOT propose adding subseasonal Days 1-90 or weekly/monthly spatial rungs
  (the scope is strictly seasonal-to-annual 1-4+ seasons / 3-15 months).
- Do NOT propose running new coupled Earth-system model simulations or GPU jobs;
  any suggested diagnostic or validation must be feasible on local CPU using
  existing staged observational/reanalysis/hindcast/public-gauge archives.

Requested output structure:
1. Ranked Top 10 Substantive Critiques (highest severity first), each with:
   - Exact section / figure / table reference,
   - Classification: [Potential Error/Leakage to Verify] | [Missing Diagnostic /
     Validation] | [Benchmark Asymmetry] | [Claim/Framing Overreach],
   - Why a senior *Climate Services* reviewer will care, and
   - Minimum decisive evidence needed to resolve it.
2. Separate section listing "Claims in the Abstract & Highlights Most Vulnerable
   to Pushback" with exact recommended calibration if needed.
3. Missing foundational or recent references worth checking (with exact topic
   relevance; authors will independently verify all DOIs).
```

### How to Read Pass 1 Output
- Save the exported Meta-Review **and** any key Reflection / Ranking debate notes into `co_scientist_review/pass1_critique.md`.
- Do **not** read only the #1 ranked summary—inspect the Reflection critiques and pairwise tournament comparisons too, as sharp technical edge cases often surface there.
- Triage every critique in `co_scientist_review/README.md` into four buckets before launching Pass 2:
  1. **Fix in code/data** (real bug, alignment check, or missing metric),
  2. **Add diagnostic / validation** (high-value CPU check, e.g., integrating independent USGS unimpaired streamflow validation already staged in `results/usgs_independent_validation.json`, or adding a sensitivity table),
  3. **Tighten framing / claims** (calibrate Abstract, Discussion, or Limitations),
  4. **Reject / out of scope** (false alarm or violates scope constraints).

---

## 4. Experiment 2 (Pass 2) — Scientist-in-the-Loop Revision & Sensitivity-Test Design

**Goal:** Feed your triaged list of real weaknesses back into Co-Scientist (either as scientist-in-the-loop feedback in the same session or as a follow-up Research Goal) so the **Evolution** and **Ranking** agents design and prioritize the highest-value, lowest-effort revision experiments and manuscript edits.

**Copy-paste Steering Prompt / Research Goal:**

```text
Research Goal (Pass 2 — Revision & Sensitivity-Analysis Plan):
Based on Pass 1 review of the attached *Climate Services* manuscript, we have
triaged the critiques as follows:

- KEEP & RESOLVE: [List the critique numbers/titles you accepted, e.g., #1 ERA5
  hydrological circularity, #2 multiple-testing / FDR reporting, #4 CFSv2
  coverage / asymmetry framing, #6 REV operational caveats]
- DROP (out of scope or verified non-issue): [List dropped numbers + 1-line reason]
- ADDITIONAL SEED ASSETS ALREADY AVAILABLE LOCALLY:
  [e.g., We already staged independent USGS unimpaired monthly streamflow data
  for the Tennessee Valley (1980-2024) and ran an initial independent validation
  check; we have full ERA5, Daymet V4, CFSv2, and E3SMv3 S2S2D regional tables
  locally on CPU.]

Objective:
Generate, debate, and rank concrete, reviewer-proof revision actions for each
kept critique. Optimize for maximum scientific defensibility per unit effort
within a ~1-week local-CPU revision window.

For each kept critique, propose and rank:
1. Exact diagnostic or sensitivity experiment to run on existing local data
   (specify exact inputs, null/control comparison, statistical test, and what
   pass/fail outcome looks like).
2. Whether it warrants a main-text figure/table update or a concise
   Supplementary Information / sensitivity-paragraph addition.
3. Exact claim-calibration or structural revision needed in Abstract, Methods,
   Results, Discussion, or Limitations—without introducing defensive, repetitive
   disclaimers.

Hard constraints:
- All proposed computations must run in <10 minutes on a laptop CPU using
  existing regional monthly/seasonal CSV/NPZ/JSON data (or fast public gauge/
  index pulls).
- Maintain strict scope separation: 3-12+ month tercile outlooks only, zero
  deep learning, zero Days 1-90 tasks.
- Output a prioritized execution table ordered by Impact-to-Effort ratio.
```

Save the exported output into `co_scientist_review/pass2_revision_plan.md`.

---

## 5. Experiment 3 (Pass 3, Optional) — Pre-Submission Re-Review & Rebuttal Check

After running the approved scripts locally and updating `manuscript/climate_services_main.tex` / `manuscript/climate_services_main.pdf`, run one final short Co-Scientist check:

- **Upload:** Revised `manuscript/climate_services_main.pdf` + a brief bullet list of changes made since Pass 1.
- **Research Goal:**
  ```text
  Act as the same strict *Climate Services* reviewer re-evaluating this revised
  manuscript against our Pass 1 critique list: [paste the kept Pass 1 critiques
  and 1-line summaries of what was changed].
  Verify whether each major concern is now rigorously resolved, flag any newly
  introduced inconsistencies between Abstract, Highlights, Tables, Figures, and
  Main Text, and identify any remaining deal-breaker before journal submission.
  ```
- Save output into `co_scientist_review/pass3_rereview.md`.

---

## 6. Local Execution, Verification & Compliance Checklist

Before accepting any Co-Scientist suggestion into `manuscript/climate_services_main.tex`:

- [ ] **Run every diagnostic on real data:** Never copy AI-estimated numbers or projected p-values; execute changes in `scripts/` (e.g., `scripts/verify_seasonal_suite.py`, `scripts/plot_all_climate_services_figures.py`) and verify against `results/*.json`.
- [ ] **100% programmatic citation verification:** Verify every newly suggested paper (authors, exact title, journal, volume/pages, year, DOI, and whether the paper actually supports the attributed claim) before adding it to `manuscript/references.bib`. *(Prevents any repeat of the corrupted references flagged in `../revision_package/CRITICAL_REVIEW_AIES_REJECTION.md`.)*
- [ ] **Protect authentic human scientific voice:** Integrate revisions as cohesive 4–6 sentence domain paragraphs (physical mechanism -> quantitative evidence with 95% CIs -> operational implication). Do **not** let iterative critique loops turn prose into staccato *"X is not Y"* disclaimer walls or leak internal project codes (`Gate G1`, `Option A`, `Phase I/II`, `Wave`, etc.).
- [ ] **Cross-check Highlights, Abstract, Tables, and Figures:** Ensure every updated number, period (`1983–2024`, `1980–2018`, etc.), and figure panel caption matches the final compiled PDF (`manuscript/climate_services_main.pdf`) and `manuscript/Highlights.txt`.
- [ ] **Complete Elsevier AI Disclosure:** Fill in the exact tool name/version in the `\section*{Declaration of generative AI and AI-assisted technologies in the writing process}` block at `manuscript/climate_services_main.tex` (around line 406) in accordance with Elsevier / *Climate Services* policy.

---

## 7. Reusable Quick-Template for Future Papers (e.g., `HEADWATER-FM`)

For any future manuscript, reuse the same 3-pass pattern:
1. **Pass 1 (Vulnerability Tournament):** Attach compiled PDF -> define target venue, 4–6 domain-specific technical probe axes, severity-based ranking rubric, and hard out-of-scope / compute constraints.
2. **Pass 2 (Scientist-in-the-Loop Revision Plan):** Triage Pass 1 into *Fix / Test / Reframe / Drop* -> feed back accepted items + available local assets -> ask Co-Scientist to evolve and rank concrete sensitivity tests and narrative updates.
3. **Pass 3 (Local Execution + Final Re-Review):** Run verified code & citation checks locally -> re-run a targeted consistency & deal-breaker check on the revised PDF.
