# Critical Post-Mortem: Using AI Co-Scientist + Gemini to Rescue a Rejected Manuscript (`AIES` → *Climate Services* `v1`–`v5`)

**Date:** December 25, 2026  
**Scope:** Critical evaluation of the end-to-end AI-assisted paper rescue, adversarial review (`Co-Scientist`), experimental expansion, and editorial polishing pipeline across six manuscript stages (`AIES` rejection → `v1` → `v2` → `v3` → `v4` → `v5`), with concrete recommendations for both **this manuscript** and **future academic writing/review agent workflows**.

---

## 1. Quantitative Evolution Across All Six Stages

| Stage | Prose Words | Abstract Words | Tables / Figs | Refs | Unique ALL-CAPS Acronyms | Prose Numbers | What Actually Changed |
|---|---:|---:|---:|---:|---:|---:|---|
| **AIES (rejected)** | 5,132 | — | 9 / 4 | 23 | **16** | 198 | Desk-rejected before review: *"appears to be largely LLM generated... often does not make scientific sense."* |
| **`v1` (*Clim. Serv.*)** | 5,673 | 235 | 6 / 5 | 27 | 49 | 850 | Reframed for *Climate Services* (TVA, ERA5, Daymet, 3 USGS gauges, CFSv2, E3SMv3). |
| **`v2` (Co-Scientist)** | 7,900 | 372 | 6 / 5 | 52 | 63 | 1,457 | Executed all 10 Co-Scientist critiques (`C1`–`C10`) directly into the main text. |
| **`v3` (Zero-E3SM)** | **8,852** | **475** | 6 / 5 | 58 | **77** | **1,770** | Replaced embargoed E3SMv3 with 7-model NMME + NOAA CPC + exact HUC-06 ERA5. |
| **`v4` (Journal style)** | 6,755 | 238 | 6 / 5 | 58 | 73 | 858 | Aligned Abstract/Practical Implications lengths; removed `\textbf`/`\texttt` clutter. |
| **`v5` (Natural prose)** | 6,785 | 250 | 6 / 5 | 58 | **72** | 840 | Fixed sentence rhythm (35.2 → 26.3 words), em-dashes (20 → 0), hype verbs (29 → 0), italic lists (17 → 0). |

*(Note: `v5` fixed the surface prose voice completely, **yet the underlying structural complexity—72 unique acronyms/codes and 10+ defensive diagnostics inside the main text—remained nearly unchanged from `v3`.**)*

---

## 2. What Co-Scientist + Gemini Genuinely Got Right

Before criticizing over-complication, it is essential to acknowledge that the adversarial Co-Scientist pass prevented **serious, genuine scientific errors** that would have damaged credibility in peer review:

1. **Catching opposite-sign ERA5 vs. USGS secular drift (`C2`, Fatal):** `v1` promoted ERA5 soil moisture as `"Actionable"` for winter operations while overlooking that ERA5 dried over 1983–2024 as USGS winter flows wetted by >20%. Adding gauge-forced NOAA CPC turned an embarrassing vulnerability into the paper's strongest genuine scientific discovery (both winter drift attribution and summer low-flow predictability).
2. **Catching the unordered-multinomial winter NAO artifact (`C1`, Fatal):** `v1`'s headline "frozen-normal paradox" was partly an artifact of fitting unordered softmax to $n_{\mathrm{tr}}=25$. Switching to ordinal proportional-odds regression and testing causal linear-trend normals fixed a genuinely wrong conclusion.
3. **Fixing real verification pipeline bugs (`C5`, `C6`, `C9`, Major):** Enforcing exact $(1/3, 1/3, 1/3)$ reference scoring (fixing $b=0$ invariance), purging inner CV, using a gap-respecting block bootstrap, adding $M_i$-aware EMOS, and separating dry-winter refill value from unsupported wet-winter flood drawdowns all made the science truly solid.
4. **Eliminating embargo risk (`v3`) and publishing a standalone Zenodo archive (`10.5281/zenodo.25589822`):** Replacing unreleased E3SMv3 with the public 7-model NMME + NOAA CPC archive actually strengthened external validity and operational transferability.

---

## 3. Honest Critical Verdict: Yes, the Main Text Became Over-Complicated

Your intuition is right. Even though **`v5` now reads smoothly at the sentence level**, a critical *Climate Services* editor or applied hydrologist reading `v5` from scratch would still feel **cognitive overload** for **five specific reasons**:

### Problem 1: "Revision Scar Tissue" — Narrating Bugs the Reader Never Saw
When an AI revises `v1 → v2 → v3`, it tends to keep explaining *why it fixed `v1`'s mistakes*, as if the journal reader had read `v1`. Concrete examples still sitting inside `v5`'s main text:
- **7-day midpoint ERA5 vs. exact calendar-month ERA5 (`Sec. 2.1` & `Sec. 4.2`):** A fresh reader never saw `v1`'s 7-day midpoint archive. In a clean human paper, you simply **use exact calendar-month ERA5**, describe it in two sentences, and omit the entire 7-day comparison (or put 1 line in Supplementary Information).
- **The unordered multinomial "NAO paradox" (`Sec. 3.2`, `Sec. 4.5`, and half of `Table 5`):** We devote an entire paragraph, Fig. 5d, and 2 rows of Table 5 to showing that *unordered multinomial softmax* failed (`0/15` hot predictions)—even though **unordered softmax is not even our method anymore**! A fresh reviewer will ask why half of Table 5 refutes an obsolete straw-man model.
- **The "legacy 3-Gauge AW" composite (`Sec. 2.1`, `Table 3`, `Table 4`):** Showing `HCDN-6 AW`, `All-8 AW`, `3-Gauge AW`, `East AW`, and `Central–West AW` simultaneously forces the reader to juggle **five overlapping USGS composites**. `3-Gauge AW` only exists as a vestige of `v1`.
- **The homoscedastic EMOS `-0.426` fold-collapse anecdote (`Sec. 4.3`):** Another internal debugging artifact from `v1`/`v2` that does not belong in a main Results paragraph.

### Problem 2: No Main-Text vs. Supplementary-Material (SI) Boundary
Every single one of the 10 Co-Scientist critiques (`C1`–`C10`) was triaged as `Fix` or `Diagnostic` and **crammed into the main manuscript** instead of routing defensive sensitivity checks to **Supplementary Material**:
- **Should stay in Main Text (the core story):**
  1. Multi-LSM winter drift audit & live prospective winter performance (ERA5 vs. NOAA CPC vs. USGS HCDN-6/All-8 + East/CW).
  2. Summer low-flow predictability: ERA5 self-verification inflation vs. gauge-forced CPC spring soil (including the clean Mar--Apr boundary check).
  3. Seven-model operational NMME verification: spring rainfall (`NMME-MME5`), detrended summer temperature (`GFDL-SPEAR`), 3–6 month coupled winter runoff (`NMME-Hydro3` vs. failed `P2Q` and 9-month cutoff), and the concise physical explanation (CFSv2 wrong-sign outlier + soil memory vs. Gulf SST).
  4. Dry-vs.-wet economic value asymmetry + causal linear-trend normals vs. 25-year rolling windows.
- **Belongs in Supplementary Material (SI), NOT Main Text:**
  - 7-day vs. exact-month ERA5 parity (`D-1` shift, 00:00 UTC offset, 2022/2023 seam check).
  - Trailing 30-year causal ONI check (`r = 0.996` — 1 clause in Methods is plenty!).
  - Full 4-regime CV matrix (`Frozen`, `Detrended`, `Expanding`, `Prospective`) + legacy `3-Gauge AW` + individual minor gauges.
  - Both `Weigel RPSS_D` **and** `Ferro Fair RPSS` side-by-side (they differ by `≤ 0.005` on multi-model ensembles—report **one** Fair RPSS in Table 4 and put Weigel in SI!).
  - The $2 \times 2$ multinomial-vs.-ordinal `FF/FR/RF/RR` ablation & full $W \in \{10, 15, 20, 25, 30\}$ sweep details (keep just the concise Frozen vs. Rolling-25yr vs. Causal Linear-Trend comparison in Main Text!).
  - The synthetic 3-category reservoir loss matrix (its arbitrary penalty weights `1.00 / 0.55 / 0.18 / 0.95 / 0.12 / 1.30` can actually *invite* reviewer pushback in *Climate Services* unless derived from real TVA economic data—better placed in SI as an illustrative sensitivity test!).

### Problem 3: Acronym & Metric Overload (`72` ALL-CAPS Codes)
Even in `v5`, the reader encounters **72 distinct ALL-CAPS codes** (`HCDN-6`, `All-8`, `AW`, `GMSM`, `HTESSEL`, `HUC-06`, `NMME-MME5`, `NMME-ALL`, `NMME-Hydro3`, `NMME-Hydro2`, `P2Q`, `EMOS`, `RPSS`, `RPSS_D`, `BSS_lo`, `BSS_hi`, `HSS`, `REL`, `RES`, `RPC`, `BH-FDR`, `REV`, `iREV`, `FF`, `FR`, `RF`, `RR`, `IHC`, `ESP`, `JAS`, `ASO`, `FMA`, `ssro`, `sro`, `sw0`, `sw23`, `sw4`, ...).
- Published *Climate Services* papers typically use **~15–25 core acronyms** and **1–2 primary metrics** (e.g., `RPSS` + `REV`).
- Having **4 separate NMME subset names** (`NMME-MME5`, `NMME-ALL`, `NMME-Hydro3`, `NMME-Hydro2`), **5 USGS composites**, and **10+ scoring acronyms** makes even clean prose feel dense.

### Problem 4: Why the AI Co-Scientist Loop Structurally Causes Bloat
This is a **systemic property of LLM adversarial review loops**, not bad luck:
1. **Asymmetric incentive:** An adversarial reviewer agent is rewarded for finding *more* edge cases and proposing *more* ablations; it pays zero penalty for making the paper unreadable.
2. **Literal compliance by the revision agent:** When all 10 critiques are triaged `Fix` or `Diagnostic`, the revision agent inserts *every* check into main prose and tables to prove to the reviewer that nothing was missed.
3. **No "Editor-in-Chief Pruning" pass:** Real human co-authors pause after running 20 sensitivity tests and ask: *"Which 4 results tell the cleanest story, which 10 go into the Supplement, and which 6 checks were just internal QA that don't need to be mentioned at all?"* Our workflow lacked that pruning step.
4. **Late prose polishing cannot fix structural density:** Running a natural-prose pass at the very end (`v4 → v5`) makes every sentence read cleanly, *but* if the paper still tries to explain 25 distinct experiments in 6,500 words, the reader still feels cognitive fatigue.

### Problem 5: AI Disclosure & Journal Fit Check (Lesson from the AIES Rejection)
Notice Amy McGovern's AIES rejection letter specifically flagged:
- *"appears to be largely LLM generated"* (voice + lack of cohesive human scientific judgment), AND
- Transparent AI disclosure.
With `v5`, we have **explicit, honest Elsevier AI disclosure** and **natural human prose**—so we will not trigger a surface-level desk rejection. However, **streamlining the main paper to read like a crisp, cohesive human-led study (rather than an exhaustive checklist of 10 defensive ablations)** is the final step that makes an editor feel a human scientist is firmly in command of the narrative.

---

## 4. Recommended Improvements to the Academic Writing & Co-Scientist Procedure

To prevent defensive over-complication on every future paper, upgrade the workflow from a 2-step `Review → Implement Everything` loop into a **6-Stage Disciplined Editorial Pipeline**:

### Stage 1: Target-Journal & Complexity Contract (Before Drafting)
- Download and measure **2–3 recent open-access articles** from the exact target journal.
- Set a hard **Main-Text Complexity Budget** in `review_config.json`:
  - Max main-text research stories: **3** (or max 4 tightly linked).
  - Max main-text unique acronyms: **≤ 30–35**.
  - Max primary verification metrics in main prose/tables: **2–3** (all secondary metrics go to SI).
  - Abstract word cap, special-section tone (e.g., *Practical Implications* in continuous prose).

### Stage 2: Adversarial Co-Scientist Review (Pass 1)
- Keep Pass 1 ruthless—this is where Co-Scientist shines (catching `C1`, `C2`, `C5`, `C9` was hugely valuable).
- **New prompt constraint for Co-Scientist:** Every critique must explicitly classify its recommended fix into one of three destinations:
  1. `Fix-Silent` (fix the data/pipeline bug cleanly; **do not** narrate the broken draft in the main paper),
  2. `Main-Text` (changes a headline scientific claim or table),
  3. `Supplement-SI` (defensive robustness/sensitivity check for reviewers).

### Stage 3: Human-Led 4-Bucket Triage (Replace `Fix / Diagnostic / Reframe / Drop`)
- Update `triage.json` statuses to **`Fix-Silent`**, **`Main-Text`**, **`Supplement-SI`**, and **`Drop`**.
- **Rule of thumb:** At least **50–60%** of adversarial sensitivity checks should route to `Fix-Silent` or `Supplement-SI`, never to main-text paragraphs.

### Stage 4: Main-Text vs. Supplement-SI Architectural Split
- Maintain two LaTeX files from the start: `main.tex` (clean narrative + core 4–5 tables + 4–5 figures) and `supplement.tex` (full sensitivity matrices, bootstrap $L$/$K$ sweeps, legacy/alternative composites, technical extraction QC).
- Main text references SI cleanly in single clauses (e.g., *"Sensitivity to bootstrap block length, fold count, and alternative gauge composites is documented in Supplementary Text S1–S3."*).

### Stage 5: "Fresh-Reader De-Scar" Pass (Crucial Missing Step!)
Before prose polishing, run a dedicated **Editor-in-Chief Pruning Pass** asking three questions on every paragraph and table row:
1. *"Would a reader who NEVER saw `v1` understand why this paragraph/row exists?"* — If no, delete it or move it to SI.
2. *"Are we showing two nearly identical metrics or composites (e.g., Weigel AND Ferro; HCDN-6 AND 3-Gauge AND All-8)?"* — Pick one primary standard for main text; move the rest to SI.
3. *"Does this synthetic assumption (e.g., arbitrary loss-matrix weights) strengthen the paper or invite unnecessary attack?"* — Cut or move to SI.

### Stage 6: Natural-Prose & Complexity Gate (`audit_prose.py --strict`)
- Run `academic-natural-prose/scripts/audit_prose.py --strict` covering BOTH **prose voice** (sentence length, 0 em-dashes, 0 hype words, 0 italic-headline lists, 0 inline `\textbf`/`\texttt`) AND **structural complexity** (unique acronym count, prose numeric density, scar-tissue phrase flags).
- Always finish with **human read-aloud check** on Abstract, Practical Implications, Introduction, and Conclusions.

---

## 5. Practical Decision for *This* Paper (`v5` vs. Optional Streamlined `v6` + `Supplement`)

You have two completely viable paths right now:

- **Path A — Submit `v5` as-is (Fastest, 0 extra work):**
  - Scientifically rock-solid, 100% zero-E3SM, live Zenodo DOI (`10.5281/zenodo.25589822`), passes every prose/format gate (`250`-word Abstract, natural `26.3`-word sentences, `0` em-dashes, `0` hype words, clean Practical Implications).
  - Risk: A *Climate Services* reviewer may comment that the paper is quite dense/ambitious and ask to move several sensitivity analyses to Supplementary Information during minor/major revision—which is very manageable.

- **Path B — One Focused Simplification + Supplement Split (`v6` + `Supplementary_Material.pdf`, Recommended if you want maximum desk-acceptance polish):**
  - Keep **100% of the science, Zenodo archive, and main conclusions intact**, but execute the **Stage 5 Fresh-Reader De-Scar Pass**:
    1. **Remove `v1` scar tissue from Main Text:** Stop comparing against 7-day ERA5 (just use exact calendar-month ERA5 cleanly), drop the obsolete multinomial `FF/FR` straw-man rows from Table 5 and Fig. 5d (focus directly on Frozen vs. Rolling-25yr vs. Causal Linear-Trend normals with ordinal models), drop the legacy `3-Gauge AW` composite from main tables (keep just **HCDN-6** [unimpaired core], **All-8**, and **East vs. Central–West**), and remove the homoscedastic EMOS `-0.426` anecdote.
    2. **Slim down metrics & acronyms (`72` → `~35`):** Report **Fair RPSS** and **$M_i$-EMOS RPSS** in Table 4 (moving Weigel $\mathrm{RPSS}_D$ to SI); move the synthetic 3-category loss matrix, trailing-30yr ONI check, $L/K$ sweeps, and full 4-regime CV expansion into a clean **Supplementary Material PDF (`Tables S1–S4`, `Text S1–S4`)**.
    3. **Shorten Main Text from ~6,500 → ~4,800–5,200 words (~20–21 clean preprint pages)** so every page feels calm, focused, and unmistakably human-led.

Both paths are strong; Path B directly cures the exact "Co-Scientist over-complication" concern you raised and turns this workflow into a clean template for all future Water4Energy papers.
