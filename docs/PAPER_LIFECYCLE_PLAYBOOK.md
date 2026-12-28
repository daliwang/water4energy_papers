# Scientific Paper Lifecycle & Review Playbook

> **Canonical Standard Operating Procedure (SOP)** for developing, hardening, reviewing, revising, and packaging scientific manuscripts in `water4energy_papers`—from initial concept or rejection letter (`v0`) to a verified, camera-ready journal submission bundle (`vN`).

**Companions & Tooling:**
- **Empirical Benchmark (`v0` AIES Rejection → `v7` *Climate Services*):** [`CASE_STUDY_AIES_TO_CLIMATE_SERVICES_V7.md`](CASE_STUDY_AIES_TO_CLIMATE_SERVICES_V7.md)
- **Unified Pipeline Orchestrator CLI:** `python3 -m tools.paper_pipeline {init,status,gate,bib-verify,promote,package,sync-skills}`
- **Top-Level Antigravity Meta-Skill:** [`../.agents/skills/paper-lifecycle-pipeline/SKILL.md`](../.agents/skills/paper-lifecycle-pipeline/SKILL.md)
- **Reference Active Manifest:** [`../odds_ladder_aies/climate_services_paper/paper_manifest.json`](../odds_ladder_aies/climate_services_paper/paper_manifest.json)

---

## 1. Design Philosophy & System Architecture

AI-assisted manuscript revision fails in two opposite ways:
1. **Unchecked Co-Scientist Bloat:** Treating every technical critique as mandatory main-text expansion causes page counts, acronym counts, numeric density, and defensive "revision scar tissue" (`C1`–`C10`, straw-man baselines, narrated fixes) to spiral out of control—making a paper read like an internal audit memo rather than a natural journal article.
2. **Unverified Shortcuts:** Relying on memory for bibliography metadata, hand-copying metrics into LaTeX, or packaging source zips without isolated compilation leads to fabricated DOIs, cross-reference mismatches, embargo leaks, and desk rejections.

This pipeline resolves both failure modes by pairing **strict deterministic release gates** (`tools/paper_pipeline/`) with **two explicit human-in-the-loop governance gates** and **three specialized, loosely coupled agent engines**:

```mermaid
flowchart LR
    M["paper_manifest.json\n& SCOPE_CONTRACT.md"] --> O["tools/paper_pipeline\n(init, status, gate, bib-verify,\npromote, package, sync-skills)"]
    O --> E1["1. Author-Side Review\ntools/coscientist_reviewer\n(Pass 1-2 + Local Audit)"]
    O --> E2["2. Natural Prose & De-Scar\nacademic-natural-prose\n(audit_prose.py --strict)"]
    O --> E3["3. Strictly Blind Journal Review\ntools/journal_reviewer\n(OpenAlex/CrossRef + 3 Reviewers + AE)"]
    E1 --> G1{"Human Gate 1\n4-Bucket Triage"}
    G1 --> E2
    E2 --> D6["6 Deterministic Release Gates\npipeline_gate_report.json"]
    D6 --> E3
    E3 --> G2{"Human Gate 2\nRevision Scope Guard\n(Honor AE Waivers,\nMax 2 Blind Rounds)"}
    G2 --> P7["Phase 7: submission_package_vN\n+ Isolated Flat-Zip Compile"]
```

### Five Non-Negotiable Invariants
1. **Non-Destructive Versioning:** Prior manuscript folders (`manuscript_v1..v(N-1)`), figure folders (`figures_v*`), and submission bundles (`submission_package_v*`) are immutable once promoted. Every major revision begins with `python3 -m tools.paper_pipeline promote`.
2. **Zero Fabricated Numbers or Citations:** Every quantitative claim traces to an executed local verification script writing deterministic JSON under `results_vN/`; every added BibTeX entry is fetched or verified against CrossRef (with automatic OpenAlex fallback) via `bib-verify`.
3. **Explicit Portfolio & Embargo Isolation:** Sibling manuscripts and restricted datasets are separated in `SCOPE_CONTRACT.md` and enforced automatically by split case-insensitive / case-sensitive regex scanning.
4. **Fresh-Reader Discipline:** Every submission must read as a calm, self-contained paper written natively for its target journal—zero internal review labels, zero narrated revision history, and all secondary sensitivity checks routed cleanly to `Supplementary_Material.pdf`.
5. **Bounded Review Loops:** Blind simulated journal peer review is hard-capped at `max_blind_review_rounds = 2` (Initial + R1 verification). Once a revision reaches `Minor Revision` or `Accept` with all 6 deterministic gates passing, stop polishing and submit.

---

## 2. Standard Workspace Layout

Every paper managed by the pipeline lives in its own directory (e.g., `odds_ladder_aies/climate_services_paper/`) with the following canonical layout:

```text
<paper_dir>/
├── paper_manifest.json              # Single source of truth (paths, caps, embargo, history)
├── SCOPE_CONTRACT.md                # Portfolio boundary vs. sibling papers & datasets
├── pipeline_gate_report.json        # Latest deterministic 6-gate audit report
├── scripts/                         # Deterministic local analysis & plotting scripts
├── results_v<N>/                    # Frozen JSON/CSV metrics backing v<N> claims
├── figures_v<N>/                    # Publication figures (PDF + 300-dpi PNG/TIFF)
├── manuscript_v1/ ... manuscript_v<N>/
│   ├── <slug>_main_v<N>.tex / .pdf
│   ├── <slug>_supplement_v<N>.tex / Supplementary_Material.pdf
│   ├── references_v<N>.bib
│   ├── Response_to_Reviewers.{md,docx,pdf}   # For R1/R2 revisions
│   └── <slug>_v<N-1>_to_v<N>_diff.pdf        # Generated via latexdiff
├── co_scientist_review/             # Author-side review config, Pass 1-3 critiques, triage
├── journal_blind_review_v<N>/       # Strictly blind PDF-only review packets & scorecards
└── submission_package_v<N>/         # Numbered portal bundle + flat LaTeX_Source.zip
```

---

## 3. End-to-End 8-Phase Operating Procedure

### Phase 0 — Intake, Portfolio Split & Journal Contract
**Goal:** Lock scientific scope, data availability, sibling-paper boundaries, and target-journal rules before drafting or rescoping.

1. **Triage the starting material:**
   - If rescuing a rejected paper (`v0`), extract every structural weakness from the rejection letter (e.g., scope mismatch, missing uncertainty quantification, insufficient hydrological depth, embargoed model dependencies) and decide whether the paper needs a new target journal or a portfolio split.
   - If starting a new deliverable (e.g., a Project Phase 1 Report or a flagship deep-learning manuscript), write down the exact lead-time window, spatial domain, public vs. restricted archives, and primary contribution.
2. **Initialize the workspace and manifest:**
   ```bash
   python3 -m tools.paper_pipeline init \
     --dir <paper_dir> \
     --paper-id <slug> \
     --title "<Working Paper Title>" \
     --journal <journal_slug> \
     --journal-name "<Journal Display Name>"
   ```
3. **Complete `SCOPE_CONTRACT.md` and `paper_manifest.json`:**
   - Record all `sibling_contracts` (e.g., *Climate Services* 3–12 month public-archive verification vs. `HEADWATER-FM` Days 1–90 spatial deep-learning foundation model vs. Project Phase 1 Report).
   - Configure `embargo_policy` with **split-case rules**:
     - `case_insensitive_terms`: restricted model/system identifiers (e.g., `E3SM`, `S2S2D`, `Lustre`, `elf52`, `52-dam`).
     - `case_sensitive_terms`: acronyms that collide with ordinary English or domain words (e.g., `\\bHEADWATER\\b` so lowercase hydrology `headwater` never triggers a false positive).
     - `forbidden_filename_substrings`: blocks leaked internal file names inside scripts or bundles.
   - Configure `prose_policy` and `cover_letter_policy` (verified salutation, allowed/forbidden dataset DOIs, 1-page maximum).
4. **Ensure the target journal profile exists in `tools/journal_reviewer/journals/`:**
   ```bash
   python3 -m tools.journal_reviewer list-journals
   # If onboarding a new journal (e.g., Nature Computational Science later):
   python3 -m tools.journal_reviewer onboard --journal "<Journal Name>" --slug <slug> --issn <ISSN>
   ```
   *(Note: After onboarding a new journal profile, mirror `tools/journal_reviewer/journals/` into `.agents/skills/journal-peer-reviewer/journals/` and run `paper_pipeline sync-skills`.)*

**Exit Artifact:** Populated `paper_manifest.json`, signed-off `SCOPE_CONTRACT.md`, and verified journal profile.

---

### Phase 1 — Staged-Data Verification & Versioned Draft (`v1`)
**Goal:** Establish a 100% reproducible, locally verifiable baseline draft on clean archives.

1. **Stage analysis datasets** locally (preferably public, zero-embargo archives with persistent DOIs) and write deterministic Python verification scripts under `scripts/` that save all tables and summary statistics to `results_v1/*.json`.
2. **Generate clean publication figures** into `figures_v1/` (vector PDF + 300-dpi PNG/TIFF). Inspect every figure visually (`read_file` on the PNG) for font readability, legend collisions, panel alignment, and colorblind safety.
3. **Draft `manuscript_v1/`** matching the target journal's required section architecture (for Elsevier *Climate Services*: Title, Abstract ≤260w, Practical Implications ≤400w, Introduction, Data/Methods, Results, Discussion, Conclusions, Data/Code Availability, Acknowledgements, Author Contributions, Competing Interests).
4. **Verify every reference** with `bib-verify` before adding it to `references_v1.bib`:
   ```bash
   python3 -m tools.paper_pipeline bib-verify --fetch-doi "key2025=10.xxxx/..." --bib <paper_dir>/manuscript_v1/references_v1.bib --append
   python3 -m tools.paper_pipeline bib-verify --bib <paper_dir>/manuscript_v1/references_v1.bib
   ```

**Exit Artifact:** Compiling `manuscript_v1/*.pdf` backed by `results_v1/*.json` and clean `figures_v1/`.

---

### Phase 2 — Author-Side Co-Scientist Review & Human Gate 1 (4-Bucket Triage)
**Goal:** Surface mathematical, statistical, hydrological, and logical blind spots *before* spending blind journal-review rounds—without surrendering manuscript conciseness to reviewer sprawl.

1. **Configure and run `coscientist_reviewer`:**
   ```bash
   python3 -m tools.coscientist_reviewer audit --config <paper_dir>/co_scientist_review/review_config.json
   python3 -m tools.coscientist_reviewer run --config <paper_dir>/co_scientist_review/review_config.json --pass 1
   ```
   *(Or invoke the `coscientist-paper-review` Antigravity skill via `run_workflow` for multi-specialist parallel critique.)*
2. **Mandatory Human Gate 1 — 4-Bucket Triage:**
   Before writing a single line of code or LaTeX, classify every critique into exactly one of four buckets and obtain PI sign-off:

   | Bucket | Rule & Budget | Examples |
   |---|---|---|
   | **1. `Fix-Silent`** | Fix directly without adding meta-commentary or defensive prose | Typo, equation notation consistency, missing BibTeX DOI, figure font overlap, citation alignment |
   | **2. `Main-Text`** | Core scientific upgrades essential to primary claims (strictly budgeted against `prose_policy` caps) | Replacing an embargoed model with public NMME, adding a core verification metric (Fair RPSS, Reliability, REV), sharpening Discussion governance |
   | **3. `Supplement-SI`** | **Route ≥50% of secondary checks here!** Preserves main-text flow while making the paper bulletproof | Alternate baselines, sensitivity to sample split or block length, sub-basin/gauge breakdown tables, leave-one-model-out checks, auxiliary figures |
   | **4. `Drop`** | Reject cleanly with a 1-line rationale | Out-of-scope expansion violating `SCOPE_CONTRACT.md`, massive HPC re-runs outside paper scope, redundant diagnostics |

**Exit Artifact:** `co_scientist_review/triage.json` + PI approval (`human_gate_1_triage: "passed"` in `paper_manifest.json`).

---

### Phase 3 — Bounded Execution, DOI Verification & Parallel Main/SI Split
**Goal:** Execute approved `Main-Text` and `Supplement-SI` diagnostics cleanly on a new version directory without mutating prior drafts.

1. **Promote non-destructively:**
   ```bash
   python3 -m tools.paper_pipeline promote --manifest <paper_dir>/paper_manifest.json --reason "Execute Human Gate 1 triage and split Main + SI"
   ```
2. **Run bounded local verification scripts** (`scripts/verify_v<N>_*.py` → `results_v<N>/*.json`) and regenerate updated plots (`scripts/plot_v<N>_figures.py` → `figures_v<N>/`).
3. **Author `main.tex` and `supplement.tex` in parallel:**
   - Every main-text citation to a supplementary result (`Table S1`, `Fig. S1`, `Section S2`) must have a verified target in `Supplementary_Material.pdf`.
   - Never leave orphan BibTeX keys or unverified citations; fetch every new reference via `bib-verify --fetch-doi` (CrossRef polite pool with automatic OpenAlex fallback, compound-surname bracing, and journal title-case normalization).
4. **Compile both PDFs cleanly** (`pdflatex → bibtex → pdflatex → pdflatex`) and visually inspect every updated figure.

**Exit Artifact:** Cleanly compiled `manuscript_v<N>/*_main_v<N>.pdf` and `Supplementary_Material.pdf`, zero broken cross-references, 100% verified `.bib`.

---

### Phase 4 — Fresh-Reader De-Scar, Journal Style Alignment & 6-Gate Release Check
**Goal:** Eliminate AI prose patterns and multi-round revision scar tissue, align tightly with recent published articles in the target journal, and pass all 6 deterministic gates.

1. **Apply the `academic-natural-prose` skill (`audit_prose.py --strict`):**
   - Strip all **revision scar tissue**: internal tracking tags (`C1`–`C10`, `Gate G1`, `Pass 1`), defensive "we addressed/fixed" narration, and obsolete straw-man baselines kept only to explain why an earlier draft failed.
   - Replace AI-sounding structures: **zero em-dashes** in main prose, **zero hype verbs** (`unlock`, `leverage`, `delve`, `seamlessly`, `transformative`, `paradigm`), **zero inline bold/monospace clutter**, and flowing narrative paragraphs instead of italic-headline bullet lists.
   - Enforce complexity budgets calibrated to the target journal (for *Climate Services*: Abstract ≤260 words, Practical Implications ≤400 words, unique prose acronyms ≤40, prose numbers/1k words ≤120, average sentence length ≤27 words, long sentences ≥35 words ≤25%).
2. **Run the unified 6-Gate Deterministic Release Check:**
   ```bash
   python3 -m tools.paper_pipeline gate --manifest <paper_dir>/paper_manifest.json
   ```
   All six gates must report **`[PASS]`**:
   1. `prose_complexity` — `audit_prose.py --strict` against `manifest.prose_policy`.
   2. `preflight_bib` — `coscientist_reviewer` local audit (0 issues, 100% cited/bib match, 0 unused keys) + `bib_verify` hygiene (0 duplicate keys, 0 missing author/year/title, 0 TeX-unsafe characters).
   3. `embargo_hygiene` — split case-insensitive + case-sensitive regex scan across all active TeX, BibTeX, Markdown, Highlights, scripts, and JSON files (0 hits).
   4. `highlights` — exact line count (e.g., 5 bullets) and strict character ceiling per line (≤85 chars including spaces for Elsevier).
   5. `cover_letter` — verified salutation (`Editor-in-Chief and Editorial Board`), forbidden outdated names blocked, required/forbidden DOI placement enforced, and exact PDF page count ≤1 via `pypdf.PdfReader`.
   6. `non_destructive_git` — verifies `0` modified files across every protected prior-version directory in `git status --porcelain`.

**Exit Artifact:** `pipeline_gate_report.json` with `"all_passed": true`.

---

### Phase 5 — Strictly Blind Simulated Journal Peer Review & Human Gate 2
**Goal:** Stress-test the clean submission PDF from a cold external editor/reviewer perspective grounded in live community literature—catching blind spots that author-side review systematically misses.

1. **Launch `journal-peer-reviewer` (`mode="initial"`)** on the submission PDF (and Supplementary Material PDF if present):
   - Stage 0 performs **blind intake isolation**: copies only the PDF(s) to a neutral intake folder under an anonymous submission ID (`SUB-<timestamp>-<hash>.pdf`), with zero access to git history, prior drafts, scripts, or Co-Scientist notes.
   - Stage 1 performs **Handling Editor desk triage** and assigns 3 domain-matched specialist reviewers dynamically.
   - Stage 2 executes **live OpenAlex + CrossRef community literature queries** to ground novelty, methodological rigor, and missing recent references.
   - Stage 3–4 runs 3 independent blind specialist reviews in parallel, followed by a calibrated **Associate Editor Meta-Review, Decision Letter, and Weighted Rubric Scorecard**.
2. **Mandatory Human Gate 2 — Revision Scope Guard:**
   Inspect `decision_letter_and_metareview.md` and `editorial_summary.json` with the PI:
   - **Honor Associate Editor Waivers:** If Reviewer 2 asks for an expensive multi-basin expansion or HPC hydrological routing run, check whether the Associate Editor explicitly waived it or framed it as a bounded discussion point. Never waste weeks implementing waived suggestions.
   - **Check Feasibility Before Coding:** Confirm every mandatory priority (`P1`–`Pk`) can be verified via lightweight local-CPU scripts on already-staged archives (or explicitly approve new data/compute if truly necessary).
   - **Verify Anti-Loop Cap:** Check `blind_review_rounds_completed < max_blind_review_rounds` (default cap: `2`).

**Exit Artifact:** `journal_blind_review_v<N>/decision_letter_and_metareview.md`, `editorial_summary.json`, and PI scope sign-off (`human_gate_2_revision_scope: "passed"`).

---

### Phase 6 — Bounded R1/R2 Revision, `latexdiff` & Point-by-Point Response
**Goal:** Close every required editorial priority cleanly, document every change transparently, and optionally verify the revision with one final blind R1 re-review.

1. **Promote non-destructively to `v(N+1)`:**
   ```bash
   python3 -m tools.paper_pipeline promote --manifest <paper_dir>/paper_manifest.json --reason "R1 major revision addressing blind-review priorities"
   ```
2. **Execute bounded diagnostics and update figures/manuscript/SI:**
   - Save all R1 numerical diagnostics in `results_v(N+1)/*.json`.
   - Fetch every newly cited peer-reviewed paper through `bib-verify --fetch-doi`.
   - Re-polish prose so new R1 text never re-introduces em-dashes, hype words, or excess acronyms.
3. **Generate revision artifacts:**
   - **Tracked-changes diff PDF:** Run `latexdiff` between `v(N)` and `v(N+1)` main `.tex` files and compile `<slug>_vN_to_v(N+1)_diff.pdf`.
   - **Point-by-point Response Letter:** Draft `Response_to_Reviewers.md` (using `tools/paper_pipeline/templates/response_to_reviewers.template.md`), mapping every AE priority and reviewer comment to exact updated section numbers, tables, figures, and quantified results. Render `.docx` and `.pdf` via `packager.py` (which automatically sanitizes Unicode math `Δ`, `→`, `≤`, `≥`, `°`, `§`, `±`, `×` before `pandoc --pdf-engine=pdflatex`).
4. **Re-run all 6 deterministic gates** (`python3 -m tools.paper_pipeline gate`).
5. **Optional Blind R1 Re-Review (`mode="revision"`, capped at round 2/2):**
   - Pass the clean `v(N+1)` PDF, Supplementary Material PDF, `Response_to_Reviewers.pdf`, and prior `decision_letter_and_metareview.md` to `journal-peer-reviewer` in `mode="revision"`.
   - **Stop Rule:** Once the blind R1 re-review reaches `Minor Revision` or `Accept` (or `blind_review_rounds_completed == 2`) and all 6 deterministic gates pass, **stop revising and proceed directly to Phase 7**.

**Exit Artifact:** Gate-clean `manuscript_v(N+1)/`, `Response_to_Reviewers.{md,docx,pdf}`, `*_diff.pdf`, and (optionally) `journal_blind_review_v(N+1)/`.

---

### Phase 7 — Automated Submission Package, Isolated Compile Check & Git Release
**Goal:** Produce a portal-ready upload directory verified end-to-end with zero manual zip hacking, then commit and push cleanly via a PR branch.

1. **Run the automated submission packager:**
   ```bash
   python3 -m tools.paper_pipeline package --manifest <paper_dir>/paper_manifest.json
   ```
   The packager performs all steps deterministically:
   - Assembles numbered portal artifacts (`01_Manuscript.pdf`, `02_Highlights.txt`, `03_Cover_Letter.{md,docx,pdf}`, `04_Declaration_of_Competing_Interests.{md,pdf}`, `05_Title_Page_and_Metadata.{md,pdf}`, `06_Supplementary_Material.pdf`, `07_Response_to_Reviewers.{md,docx,pdf}`, `08_Tracked_Changes_Diff.pdf`, `figures/`).
   - Builds a **flat `LaTeX_Source.zip`** (rewriting `../figures_vN/` paths to flat root filenames as required by Elsevier Editorial Manager / Springer / Nature portals).
   - Extracts `LaTeX_Source.zip` into an isolated `/tmp` directory and runs `pdflatex → bibtex → pdflatex → pdflatex`, asserting exit code `0`, `0` undefined citations, and `0` undefined references.
   - Verifies Cover Letter PDF page count via `pypdf.PdfReader` and writes `SUBMISSION_CHECKLIST.md`.
2. **Run final deterministic release gates & skill-sync check:**
   ```bash
   python3 -m tools.paper_pipeline gate --manifest <paper_dir>/paper_manifest.json
   python3 -m tools.paper_pipeline sync-skills --check
   ```
3. **Commit and push cleanly on a feature branch (never `main`):**
   - Check `git status --short` to ensure zero unrelated untracked files, zero `.env`/secrets, and zero modifications in protected `v1..v(N-1)` directories.
   - Push via SSH (`git push -u origin <branch>`) and share a **1-click pre-filled GitHub PR link** (or `Auto-PR: ready` trailer where supported).

---

## 4. Hardened Engineering Lessons Baked Into `tools/paper_pipeline/`

Every single guardrail in `tools/paper_pipeline/` was engineered directly from a real failure mode encountered during the `v0 → v7` *Climate Services* campaign:

| Real Failure Encountered | Root Cause | Permanent Fix in `tools/paper_pipeline/` |
|---|---|---|
| False-positive embargo hit on `"headwater"` | Case-insensitive search matched ordinary hydrology term `"Blue Ridge headwater gauges"` | `gates.py::scan_embargo_terms` separates `case_insensitive_terms` (`E3SM`, `S2S2D`, `Lustre`) from `case_sensitive_terms` (`\bHEADWATER\b`) |
| CrossRef HTTP 403 rate limit during BibTeX lookup | High-volume CrossRef API throttling | `bib_verify.py::fetch_doi_metadata` queries CrossRef polite pool first, then falls back seamlessly to OpenAlex API |
| Lowercase journals & broken compound surnames in OpenAlex BibTeX | OpenAlex returns `"Hydrology and earth system sciences"` and unbraced `"Sánchez García"` / `"Dalla Torre"` | `bib_verify.py` normalizes canonical journal Title Case, braces compound surnames, protects acronyms (`{ERA5-Land}`, `{NMME}`), and escapes Unicode accents |
| `pandoc --pdf-engine=pdflatex` crash on Unicode `Δ` inside Markdown backticks | `pdflatex` cannot render raw Greek/math symbols (`Δ`, `≤`, `→`, `°`, `§`) in verbatim or prose | `packager.py::sanitize_markdown_for_pdflatex` converts inline-code math to ASCII (`Delta`, `<=`) and prose symbols to LaTeX (`$\rightarrow$`, `\S`, `$^\circ$`) before invoking `pandoc` |
| Unreliable PDF page-count verification | `pdfinfo` unavailable in sandbox; raw `/Type /Page` regex returned `0` on compressed xref streams | `gates.py` and `packager.py` count pages via `len(pypdf.PdfReader(pdf).pages)` |
| Outdated Editor-in-Chief name & internal OLCF DOI in Cover Letter | Manual drafting carried stale metadata across versions | `cover_letter_policy` deterministically enforces `required_salutation_substring`, `forbidden_substrings`, `required_dois`, `forbidden_dois`, and `max_pages: 1` |
| Workspace vs. global Antigravity skill drift | Editing `.agents/skills/` without updating `~/.gemini/config/skills/` | `paper_pipeline sync-skills` and `sync-skills --check` mirror and verify all 4 skills with zero drift |

---

## 5. Quick-Start Recipes for Upcoming Deliverables

### Recipe A — Project Phase 1 Technical Report (Next Deliverable)
For an internal/sponsor technical report (e.g., DOE/ORNL Phase 1 Report), initialize a clean report manifest with relaxed prose/embargo settings tailored to sponsor reporting:
1. Run `python3 -m tools.paper_pipeline init --dir <report_dir> --paper-id phase1_report --title "<Phase 1 Report Title>" --journal technical_report`.
2. In `SCOPE_CONTRACT.md`, explicitly distinguish what belongs in the Phase 1 Report (full project milestones, including HPC/system deliverables authorized for sponsor reporting) versus what remains separated for public external journals (*Climate Services* public verification, future *Nature Computational Science* flagship manuscript).
3. Use Phases 1–4 (`results_v1/*.json`, `coscientist_reviewer` local audit for figure/table/citation consistency, `academic-natural-prose` for clear executive readability, and `bib-verify` for all references) without unnecessary journal Cover Letter or blind-review rounds.

### Recipe B — Future Journal Submission (e.g., *Nature Computational Science* `HEADWATER-FM`)
When ready to begin the flagship *Nature Computational Science* manuscript after the Phase 1 Report:
1. Onboard the journal profile via `python3 -m tools.journal_reviewer onboard --journal "Nature Computational Science" --slug nature_computational_science --issn 2662-8457`, mirror `journals/` into `.agents/skills/journal-peer-reviewer/journals/`, and run `paper_pipeline sync-skills`.
2. Run `python3 -m tools.paper_pipeline init` with `sibling_contracts` pointing back to `climate_services_tva_2026` (explicitly enforcing Days 1–90 deep-learning spatial forecasting vs. 3–12 month public-archive statistical/dynamical verification).
3. Follow Phases 1–7 sequentially, respecting Human Gate 1, Human Gate 2, and the 2-round blind-review cap.
