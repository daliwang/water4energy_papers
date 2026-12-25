# Repository Agent Guidelines (`water4energy_papers`)

## Co-Scientist Paper Review Agent

This repository includes a portable, cross-platform **Co-Scientist Paper Review Agent** usable on **OLCF Lux**, **macOS**, **Linux**, and inside **Antigravity**:

- **Agent Specification:** [`tools/coscientist_reviewer/AGENT_SPEC.md`](tools/coscientist_reviewer/AGENT_SPEC.md)
- **Cross-Platform Setup & Testing (Lux / Mac / Linux):** [`tools/coscientist_reviewer/SETUP_AND_TESTING.md`](tools/coscientist_reviewer/SETUP_AND_TESTING.md)
- **Standalone CLI:** `python3 -m tools.coscientist_reviewer {doctor,pull,audit,probe-enterprise,run,ingest}`
- **Antigravity Workspace Skill:** [`.agents/skills/coscientist-paper-review/SKILL.md`](.agents/skills/coscientist-paper-review/SKILL.md)
- **Active Paper Config (*Climate Services*):** [`odds_ladder_aies/climate_services_paper/co_scientist_review/review_config.json`](odds_ladder_aies/climate_services_paper/co_scientist_review/review_config.json)

## Academic Natural-Prose & Journal-Alignment Writing Skill

All manuscript drafting, revision, and cover-letter passes should apply the workspace **Academic Natural-Prose** skill before finalizing PDFs:

- **Antigravity Workspace Skill:** [`.agents/skills/academic-natural-prose/SKILL.md`](.agents/skills/academic-natural-prose/SKILL.md)
- **Deterministic Prose Auditor CLI:** `python3 .agents/skills/academic-natural-prose/scripts/audit_prose.py <MANUSCRIPT.tex> --strict`
- **Empirical Journal Benchmarks:** [`.agents/skills/academic-natural-prose/references/style_benchmarks.md`](.agents/skills/academic-natural-prose/references/style_benchmarks.md)

## Mandatory Rules for All Paper Review & Revision Agents

1. **Credentials Safety:** Never commit `.env`, API keys, bearer tokens, or private keys to git, and never print secret values to terminal logs or chat. Store credentials only in `~/.env` (`chmod 600`) or gitignored `.env`.
2. **Pre-Flight Before Review:** Always run `python3 -m tools.coscientist_reviewer audit --config <CONFIG>` before launching Pass 1, Pass 2, or Pass 3.
3. **Zero Fabricated Results or Citations:** Every diagnostic number added to a manuscript must come from executing real scripts on staged data; every new or modified citation must be programmatically verified (authors, title, journal, volume/pages, year, DOI) against authoritative literature databases before submission.
4. **Scope Contracts & Prose Quality:** Respect all `hard_constraints` in `review_config.json` (e.g., strict non-overlap between *Climate Services* 3–12+ month statistical/dynamical verification and `HEADWATER-FM` Days 1–90 spatial deep learning). Never leak internal project codes (`Gate G1`, `Option A`, `Phase I/II`, `Wave`, `Slurm`) or introduce robotic *"X is not Y"* disclaimer walls.
5. **Always Persist Outputs to Files:** Every review pass, audit, triage update, or diagnostic summary MUST be written automatically to `<paper>/co_scientist_review/` (`pass1_critique.md`, `pass2_revision_plan.md`, `pass3_rereview.md`, `triage.json`, `README.md`, `local_preflight_audit.json`, and append-only `REVIEW_HISTORY.md`)—never leave review findings only in chat output.
