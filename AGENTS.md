# Repository Agent Guidelines (`water4energy_papers`)

## 6-Stage Disciplined Paper Review & Academic Writing Pipeline

All manuscript review, revision, and submission passes follow our 6-stage editorial pipeline to keep papers both **scientifically rigorous** and **calm, readable, and un-bloated**:
1. **Target-Journal & Complexity Contract** — Benchmark 2–3 recent articles from the target journal (`≤ 35–40` unique acronyms in main prose, `2–3` primary metrics, `≤ 120` numbers/1k prose words).
2. **Adversarial Co-Scientist Pass 1 (with Destination Tags)** — Tag every critique `Fix-Silent`, `Main-Text`, or `Supplement-SI`.
3. **Human 4-Bucket Triage** — Assign `Fix-Silent`, `Main-Text`, `Supplement-SI`, or `Drop` (route ≥ 50–60% of sensitivity checks out of main text).
4. **Parallel `main.tex` + `supplement.tex` Split** — Keep full sensitivity sweeps, legacy subsets, and secondary metrics in Supplementary Material.
5. **Fresh-Reader "De-Scar" Pruning Pass** — Delete narrated prior-draft bugs, obsolete straw-man models, redundant composites, and leaked critique tags (`C1`–`C10`) from text, tables, and figure artwork.
6. **Natural-Prose & Complexity Gate** — Pass `audit_prose.py --strict` before final PDF compilation.

## Co-Scientist Paper Review Agent

This repository includes a portable, cross-platform **Co-Scientist Paper Review Agent** usable on **OLCF Lux**, **macOS**, **Linux**, and inside **Antigravity**:

- **Agent Specification:** [`tools/coscientist_reviewer/AGENT_SPEC.md`](tools/coscientist_reviewer/AGENT_SPEC.md)
- **Cross-Platform Setup & Testing (Lux / Mac / Linux):** [`tools/coscientist_reviewer/SETUP_AND_TESTING.md`](tools/coscientist_reviewer/SETUP_AND_TESTING.md)
- **Standalone CLI:** `python3 -m tools.coscientist_reviewer {doctor,pull,audit,probe-enterprise,run,ingest}`
- **Antigravity Workspace Skill:** [`.agents/skills/coscientist-paper-review/SKILL.md`](.agents/skills/coscientist-paper-review/SKILL.md)
- **Active Paper Config (*Climate Services*):** [`odds_ladder_aies/climate_services_paper/co_scientist_review/review_config.json`](odds_ladder_aies/climate_services_paper/co_scientist_review/review_config.json)

## Academic Natural-Prose, De-Scar & Journal-Alignment Skill

All manuscript drafting, revision, and cover-letter passes should apply the workspace **Academic Natural-Prose** skill before finalizing PDFs:

- **Antigravity Workspace Skill:** [`.agents/skills/academic-natural-prose/SKILL.md`](.agents/skills/academic-natural-prose/SKILL.md)
- **Deterministic Prose & Complexity Auditor CLI:** `python3 .agents/skills/academic-natural-prose/scripts/audit_prose.py <MANUSCRIPT.tex> --strict`
- **Empirical Journal Benchmarks:** [`.agents/skills/academic-natural-prose/references/style_benchmarks.md`](.agents/skills/academic-natural-prose/references/style_benchmarks.md)

## Mandatory Rules for All Paper Review & Revision Agents

1. **Credentials Safety:** Never commit `.env`, API keys, bearer tokens, or private keys to git, and never print secret values to terminal logs or chat. Store credentials only in `~/.env` (`chmod 600`) or gitignored `.env`.
2. **Pre-Flight Before Review:** Always run `python3 -m tools.coscientist_reviewer audit --config <CONFIG>` before launching Pass 1, Pass 2, or Pass 3.
3. **Zero Fabricated Results or Citations:** Every diagnostic number added to a manuscript or Supplementary Material must come from executing real scripts on staged data; every new or modified citation must be programmatically verified (authors, title, journal, volume/pages, year, DOI) against authoritative literature databases before submission.
4. **Scope Contracts, Anti-Bloat & Prose Quality:** Respect all `hard_constraints` in `review_config.json` (e.g., strict non-overlap between *Climate Services* 3–12+ month statistical/dynamical verification and `HEADWATER-FM` Days 1–90 spatial deep learning). Never leak internal project or review codes (`Gate G1`, `Option A`, `Phase I/II`, `Wave`, `Slurm`, `C1`–`C10`, `Pass 1`) into prose, tables, or figure artwork, and always pass `audit_prose.py --strict`.
5. **Always Persist Outputs to Files:** Every review pass, audit, triage update, post-mortem, or diagnostic summary MUST be written automatically to `<paper>/co_scientist_review/` (`pass1_critique.md`, `pass2_revision_plan.md`, `pass3_rereview.md`, `triage.json`, `README.md`, `local_preflight_audit.json`, and append-only `REVIEW_HISTORY.md`)—never leave review findings only in chat output.
