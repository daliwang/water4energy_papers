---
name: coscientist-paper-review
description: >-
  Orchestrates end-to-end scientific paper reviews using Google DeepMind's
  hosted AI Co-Scientist API (or an Antigravity-native multi-agent Co-Scientist
  workflow fallback), including GitHub pull sync, deterministic LaTeX/BibTeX
  pre-flight auditing, Pass 1/2/3 tournament critiques with Main-Text vs.
  Supplement-SI routing, 4-bucket human triage, Fresh-Reader De-Scar pruning,
  citation verification, and triage logging. Use when the user asks to pull a
  pushed paper from GitHub and run a Co-Scientist paper review or revision cycle.
---

# Co-Scientist Paper Review Skill (6-Stage Disciplined Editorial Pipeline)

Use this skill whenever the user pushes an updated manuscript to GitHub and asks to pull, review, audit, or revise it using the Co-Scientist paper review agent.

> **Core Lesson Learned (Anti-Bloat Principle):** Adversarial LLM reviewers are rewarded for finding more edge cases and proposing more ablations, while paying zero penalty for cognitive overload. Never dump every critique response into main-text paragraphs. Route **50–60%+** of defensive sensitivity checks to `Fix-Silent` or `Supplement-SI`, and always run a **Fresh-Reader De-Scar Pruning Pass** before final prose polishing.

## Default Paper Config

For the active *Climate Services* manuscript:
- Config: `odds_ladder_aies/climate_services_paper/co_scientist_review/review_config.json`
- Archive dir: `odds_ladder_aies/climate_services_paper/co_scientist_review/`

---

## End-to-End 6-Stage Procedure

### Stage 1: Target-Journal Complexity Contract & Pre-Flight Audit
1. Pull the latest pushed commits safely from GitHub:
   ```bash
   python3 -m tools.coscientist_reviewer pull --config <CONFIG_PATH>
   ```
   *(If sandbox blocks SSH/HTTPS network to GitHub, re-run only `pull` with network access.)*
2. Run `doctor` to inspect git state, manuscript files, and credential/endpoint presence without leaking secrets:
   ```bash
   python3 -m tools.coscientist_reviewer doctor --config <CONFIG_PATH>
   ```
3. Run the deterministic local pre-flight check **before** launching any LLM/Co-Scientist pass:
   ```bash
   python3 -m tools.coscientist_reviewer audit --config <CONFIG_PATH>
   ```
   Review `local_preflight_audit.json` for broken `\ref{}`, missing BibTeX keys, Highlights exceeding 85 characters, unfilled placeholders, leaked internal project codes, or revision scar-tissue tags (`C1`–`C10`, `Pass 1`, `previous draft`).
4. Confirm the target journal's **Main-Text Complexity Budget** (benchmarked against 2–3 recent published articles from the target journal):
   - **Core scientific stories in main text:** 3–4 tightly linked findings.
   - **Unique ALL-CAPS acronyms/codes in main prose:** ≤ 35–40 (typical published *Climate Services* articles use ~25–35).
   - **Primary verification metrics in main tables/prose:** 2–3 (secondary/redundant metrics go to Supplementary Information).

### Stage 2: Adversarial Co-Scientist Review (Pass 1 — with Destination Tags)
Choose the execution path:

- **Path A — Hosted Co-Scientist API / Standalone CLI (Preferred when credentials are present):**
  Verify at least one hosted endpoint or API key is configured in `~/.env` or repo `.env` (check presence only, never print secret values). Then run:
  ```bash
  python3 -m tools.coscientist_reviewer run --pass 1 --config <CONFIG_PATH>
  ```

- **Path B — Antigravity-Native Multi-Agent Co-Scientist Workflow (Zero external API key needed):**
  Launch [scripts/antigravity_review_workflow.py](./scripts/antigravity_review_workflow.py) using `run_workflow`:
  ```text
  run_workflow(
    ScriptPath="<REPO_ROOT>/.agents/skills/coscientist-paper-review/scripts/antigravity_review_workflow.py",
    Args={"config_path": "<CONFIG_PATH>", "pass_num": 1},
    Description="Co-Scientist style multi-agent adversarial paper review (Pass 1)"
  )
  ```
  Every Pass 1 critique must tag a `suggested_destination`:
  - `Fix-Silent` — Fix the data/code/statistical bug cleanly; **do not** narrate the broken draft in the main paper.
  - `Main-Text` — Substantively changes a headline scientific claim, core table, or primary figure.
  - `Supplement-SI` — Defensive robustness, window/block/fold sweep, alternative composite, or secondary metric for reviewers.

### Stage 3: Citation Audit & Human 4-Bucket Triage
1. If any new references are suggested or bibliography accuracy is in question, run the `citation-checker` skill on the manuscript PDF / `references.bib` before adding citations.
2. Present the Elo-ranked critiques from `pass1_critique.md` and `triage.json` concisely to the user so they assign each item to one of **four triage buckets**:
   - **`Fix-Silent`** — Repair pipeline/data/methodology quietly without turning main text into a debugging log.
   - **`Main-Text`** — Revise a core claim, table, or figure in the main manuscript.
   - **`Supplement-SI`** — Run the sensitivity check and document it cleanly in `Supplementary_Material.pdf` (cited in one clause in main text).
   - **`Drop`** — Out of scope, verified non-issue, or ungrounded synthetic assumption that invites unnecessary attack.
   *(Legacy statuses `Fix`, `Diagnostic`, `Reframe` remain accepted for backward compatibility with older archives.)*
3. **Anti-Bloat Rule of Thumb:** Route at least **50–60%** of sensitivity checks to `Fix-Silent` or `Supplement-SI` rather than expanding main-text paragraphs.

### Stage 4: Parallel `main.tex` + `supplement.tex` Revision (Pass 2)
1. Execute Pass 2 (`--pass 2` or workflow with `"pass_num": 2`) to rank local-CPU experiments and map every kept critique strictly to its triaged destination (`Fix-Silent`, `Main-Text`, or `Supplement-SI`).
2. Maintain **two separate LaTeX documents** whenever defensive checks accumulate:
   - `main.tex` — Crisp narrative + core 4–5 tables + 4–5 figures.
   - `supplement.tex` (`Supplementary_Material.pdf`) — Full sensitivity matrices, block-length/fold sweeps, alternative/legacy composites, extraction QC, and secondary metrics.
3. Reference Supplementary Information in single clean clauses (e.g., *"Sensitivity to bootstrap block length, fold count, and alternative gauge composites is summarized in Supplementary Tables S1–S3."*).

### Stage 5: Fresh-Reader "De-Scar" Pruning Pass (Mandatory Before Prose Polish)
Before polishing sentences, audit every paragraph, table row, and figure panel as a **fresh journal reader who never saw `v1` or the Co-Scientist review**:
1. **Cut Revision Scar Tissue:** Delete or move to SI any comparison against an obsolete prior draft (e.g., old temporal sampling, retired straw-man models, legacy gauge subsets, or internal debugging fold-collapse anecdotes).
2. **Eliminate Internal Tag Leaks:** Verify zero leaked review IDs (`C1`–`C10`, `Pass 1`, `v1/v2`) and zero code-style underscore identifiers (`NMME_MME_ALL`, `NMME_Hydro3`) in prose, tables, captions, and **figure artwork titles/legends**.
3. **Collapse Redundant Metrics & Composites:** If two metrics differ by `< 0.01` (e.g., Weigel vs. Ferro Fair RPSS) or two subsets overlap heavily, report one primary standard in the main table and place the companion metric/subset in SI.
4. **Quarantine Ungrounded Synthetic Assumptions:** Move heuristic/illustrative penalty matrices or arbitrary thresholds to SI unless empirically derived from operational utility data.

### Stage 6: Natural-Prose + Complexity Gate & Optional Pass 3 Re-Review
1. Run the `academic-natural-prose` skill and enforce its deterministic `--strict` gate (covering sentence rhythm, 0 em-dashes, 0 hype words, 0 italic lists, acronym budget, numeric density, and 0 scar-tissue hits):
   ```bash
   python3 .agents/skills/academic-natural-prose/scripts/audit_prose.py <MAIN_TEX> --strict
   ```
2. Optionally run Pass 3 (`--pass 3` or workflow with `"pass_num": 3`) for pre-submission consistency and fresh-reader verification across `main.tex`, `supplement.tex`, Highlights, and Figures.

## Guardrails
- Never commit `.env` or print secret values into terminal output or chat.
- Always persist every audit, review pass, triage update, post-mortem, and history log entry inside `<paper>/co_scientist_review/` (`pass1_critique.md`, `pass2_revision_plan.md`, `pass3_rereview.md`, `triage.json`, `README.md`, `REVIEW_HISTORY.md`).
- Never invent quantitative results; every diagnostic number in both `main.tex` and `supplement.tex` must come directly from executed local scripts on staged data.
- Save manuscript versions **non-destructively** (`manuscript_v2/`, `manuscript_v3/`, ...) and enforce all `hard_constraints` in `review_config.json`.
