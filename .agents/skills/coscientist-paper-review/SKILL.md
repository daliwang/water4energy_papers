---
name: coscientist-paper-review
description: >-
  Orchestrates end-to-end scientific paper reviews using Google DeepMind's
  hosted AI Co-Scientist API (or an Antigravity-native multi-agent Co-Scientist
  workflow fallback), including GitHub pull sync, deterministic LaTeX/BibTeX
  pre-flight auditing, Pass 1/2/3 tournament critiques, citation verification,
  and triage logging. Use when the user asks to pull a pushed paper from GitHub
  and run a Co-Scientist paper review or revision cycle.
---

# Co-Scientist Paper Review Skill

Use this skill whenever the user pushes an updated manuscript to GitHub and asks to pull, review, audit, or revise it using the Co-Scientist paper review agent.

## Default Paper Config

For the active *Climate Services* manuscript:
- Config: `odds_ladder_aies/climate_services_paper/co_scientist_review/review_config.json`
- Archive dir: `odds_ladder_aies/climate_services_paper/co_scientist_review/`

## End-to-End Procedure

### Step 1: Pull Latest Manuscript & Run Doctor
1. Pull the latest pushed commits safely from GitHub:
   ```bash
   python3 -m tools.coscientist_reviewer pull --config <CONFIG_PATH>
   ```
   *(If sandbox blocks SSH/HTTPS network to GitHub, re-run only the `pull` step with `BypassSandbox: true`.)*
2. Run `doctor` to inspect git state, manuscript files, and credential/endpoint presence without leaking secrets:
   ```bash
   python3 -m tools.coscientist_reviewer doctor --config <CONFIG_PATH>
   ```

### Step 2: Run Deterministic Local Pre-Flight Audit
Always run the local pre-flight check before launching any LLM/Co-Scientist pass:
```bash
python3 -m tools.coscientist_reviewer audit --config <CONFIG_PATH>
```
Review `local_preflight_audit.json` for broken `\ref{}`, missing BibTeX keys, Highlights exceeding 85 characters, unfilled placeholders, or leaked internal project codes.

### Step 3: Execute Review Pass (Choose Execution Path)

- **Path A — Hosted Co-Scientist API / Standalone CLI (Preferred when credentials are present):**
  Verify at least one hosted endpoint or API key is configured in `~/.env` or repo `.env` (per the `credentials` skill: check presence only, never print secret values!). If missing and the user wants the hosted endpoint, prompt them with a hidden `read -s` terminal command. Then execute:
  ```bash
  python3 -m tools.coscientist_reviewer run --pass 1 --config <CONFIG_PATH>
  ```
  *(Re-run with `BypassSandbox: true` only if network access to the hosted endpoint is blocked inside the sandbox.)*

- **Path B — Antigravity-Native Multi-Agent Co-Scientist Workflow (Zero external API key needed):**
  When no external Co-Scientist API endpoint is configured yet, or when the user wants immediate multi-agent adversarial review right inside Antigravity, launch [scripts/antigravity_review_workflow.py](./scripts/antigravity_review_workflow.py) using `run_workflow`:
  ```text
  run_workflow(
    ScriptPath="<REPO_ROOT>/.agents/skills/coscientist-paper-review/scripts/antigravity_review_workflow.py",
    Args={"config_path": "<CONFIG_PATH>", "pass_num": 1},
    Description="Co-Scientist style multi-agent adversarial paper review (Pass 1)"
  )
  ```
  This fans out parallel Generation agents across every configured `probe_axes`, runs an Adversarial Reflection agent, runs a pairwise Elo Ranking Tournament, and synthesizes a Meta-Review saved directly to `pass1_critique.md`, `triage.json`, and `README.md`.

### Step 4: Citation Audit & Human Triage
1. If any new references are suggested or bibliography accuracy is in question, run the `citation-checker` skill on the manuscript PDF / `references.bib` before adding citations.
2. Present the ranked top critiques from `pass1_critique.md` and `triage.json` concisely to the user so they can mark each item `Fix`, `Diagnostic`, `Reframe`, or `Drop`.
3. Once triaged, execute Pass 2 (`--pass 2` or workflow with `"pass_num": 2`) to rank concrete local-CPU sensitivity tests and manuscript edits.
4. After executing approved local scripts (`scripts/`) and revising the `.tex` + rebuilding the PDF, optionally run Pass 3 (`--pass 3`) for pre-submission consistency verification.

## Guardrails
- Never commit `.env` or print secret values into terminal output or chat.
- Always persist every audit, review pass, triage update, and history log entry to files inside `<paper>/co_scientist_review/` (`pass1_critique.md`, `pass2_revision_plan.md`, `pass3_rereview.md`, `triage.json`, `README.md`, `REVIEW_HISTORY.md`).
- Never invent quantitative results; every proposed sensitivity test must be executed on real local data before entering `.tex`.
- Preserve natural scientific prose and enforce all `hard_constraints` in `review_config.json`.
