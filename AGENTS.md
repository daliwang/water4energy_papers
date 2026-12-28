# Repository Agent Guidelines (`water4energy_papers`)

## Unified 8-Phase Scientific Paper Lifecycle & Review Pipeline

All manuscripts in this repository follow our documented **8-Phase Scientific Paper Lifecycle Pipeline** to produce papers that are **scientifically watertight, strictly reproducible, calm in natural academic prose, and free of review-driven bloat**:

- **Canonical Playbook & SOP:** [`docs/PAPER_LIFECYCLE_PLAYBOOK.md`](docs/PAPER_LIFECYCLE_PLAYBOOK.md)
- **Empirical Reference Case Study (`v0 AIES Rejection → v7 Climate Services`):** [`docs/CASE_STUDY_AIES_TO_CLIMATE_SERVICES_V7.md`](docs/CASE_STUDY_AIES_TO_CLIMATE_SERVICES_V7.md)
- **Unified Orchestrator CLI:** `python3 -m tools.paper_pipeline {init,status,gate,bib-verify,promote,package,sync-skills}`
- **Top-Level Antigravity Meta-Skill:** [`.agents/skills/paper-lifecycle-pipeline/SKILL.md`](.agents/skills/paper-lifecycle-pipeline/SKILL.md)
- **Active Reference Manifest (*Climate Services* `v7`):** [`odds_ladder_aies/climate_services_paper/paper_manifest.json`](odds_ladder_aies/climate_services_paper/paper_manifest.json)

### Lifecycle Phases at a Glance
0. **Intake, Portfolio Split & Journal Contract** — Define `SCOPE_CONTRACT.md` & `paper_manifest.json` (explicit non-overlap vs. sibling papers, split-case embargo rules, target-journal profile & complexity caps).
1. **Staged Verification & Versioned Draft (`v1`)** — Generate deterministic JSON outputs from local scripts; write non-destructive `manuscript_v1/` + `figures_v1/`.
2. **Author-Side Co-Scientist Review & Human Gate 1 (4-Bucket Triage)** — Run `coscientist_reviewer` Pass 1–2; assign every critique to `Fix-Silent`, `Main-Text`, `Supplement-SI` (≥50% of secondary checks), or `Drop`.
3. **Bounded Execution, Verified DOIs & Parallel `main + SI` Split** — Execute CPU-feasible diagnostics, verify every DOI via `bib-verify` (CrossRef → OpenAlex fallback), and split `main.tex` + `Supplementary_Material.pdf`.
4. **Fresh-Reader De-Scar, Journal Alignment & 6-Gate Release Check** — Strip prior-draft scar tissue (`C1`–`C10`, straw-man models, narrated fixes) and pass `python3 -m tools.paper_pipeline gate`.
5. **Strictly Blind Simulated Journal Peer Review & Human Gate 2** — Run `journal-peer-reviewer` (`mode=initial`) on sanitized PDF-only submission with live OpenAlex/CrossRef literature grounding; honor Associate Editor waivers and bound R1 scope.
6. **Bounded R1/R2 Revision, `latexdiff` & Response Letter** — Non-destructively `promote` to `v(N)`, execute lightweight local fixes, generate `Response_to_Reviewers.{md,docx,pdf}` and `latexdiff`, and optionally verify score jump via `journal-peer-reviewer` (`mode=revision`, max 2 blind rounds).
7. **Automated Submission Package & Final Release Gate** — Run `python3 -m tools.paper_pipeline package` (builds numbered portal files, flat `LaTeX_Source.zip` with isolated `/tmp` compile check, 1-page Cover Letter verification, and production figures) + final `gate`.

## Underlying Modular Engines & Skills

### 1. Co-Scientist Paper Review Agent (Author-Side)
- **Specification & Setup:** [`tools/coscientist_reviewer/AGENT_SPEC.md`](tools/coscientist_reviewer/AGENT_SPEC.md) | [`SETUP_AND_TESTING.md`](tools/coscientist_reviewer/SETUP_AND_TESTING.md)
- **Standalone CLI:** `python3 -m tools.coscientist_reviewer {doctor,pull,audit,probe-enterprise,run,ingest}`
- **Skill:** [`.agents/skills/coscientist-paper-review/SKILL.md`](.agents/skills/coscientist-paper-review/SKILL.md)

### 2. Journal-Affiliated Blind Peer-Review & Meta-Review Agent
- **Specification:** [`tools/journal_reviewer/AGENT_SPEC.md`](tools/journal_reviewer/AGENT_SPEC.md)
- **Standalone CLI:** `python3 -m tools.journal_reviewer {list-journals,show-journal,onboard,refresh-journal,screen,literature,review}`
- **Skill (Workspace & Global):** [`.agents/skills/journal-peer-reviewer/SKILL.md`](.agents/skills/journal-peer-reviewer/SKILL.md)
- **Journal Registry:** [`tools/journal_reviewer/journals/climate_services/profile.json`](tools/journal_reviewer/journals/climate_services/profile.json)

### 3. Academic Natural-Prose, De-Scar & Journal-Alignment Skill
- **Skill & Benchmarks:** [`.agents/skills/academic-natural-prose/SKILL.md`](.agents/skills/academic-natural-prose/SKILL.md) | [`style_benchmarks.md`](.agents/skills/academic-natural-prose/references/style_benchmarks.md)
- **Auditor CLI:** `python3 .agents/skills/academic-natural-prose/scripts/audit_prose.py <MANUSCRIPT.tex> --strict`

## Mandatory Rules for All Paper Development & Review Agents

1. **Credentials Safety:** Never commit `.env`, API keys, bearer tokens, or private keys to git, and never print secret values to terminal logs or chat. Store credentials only in `~/.env` (`chmod 600`) or gitignored `.env`.
2. **Always Gate Before Review & Submission:** Run `python3 -m tools.paper_pipeline gate --manifest <MANIFEST>` before launching blind peer review or finalizing a submission package.
3. **Zero Fabricated Results or Citations:** Every quantitative result must come from executing real scripts on staged data; every added or edited citation must pass `bib-verify` (CrossRef/OpenAlex) before entering `references.bib`.
4. **Scope Contracts, Non-Destructive Versioning & Embargo Hygiene:** Respect all sibling-paper boundaries and `embargo_policy` rules in `paper_manifest.json` (e.g., strict separation between *Climate Services* public 3–12 month verification and `HEADWATER-FM` Days 1–90 deep learning). Never edit prior version folders (`manuscript_v1..v(N-1)`), never leak internal project or review tags (`C1`–`C10`, `Gate G1`, `Pass 1`), and always pass `audit_prose.py --strict`.
5. **Always Persist Outputs to Files:** Persist every review pass, blind decision letter, gate report, and triage sheet under the manuscript directory—never leave review outputs only in chat.
6. **Keep Workspace & Global Skills Synced:** After updating any skill in `.agents/skills/`, run `python3 -m tools.paper_pipeline sync-skills` so `~/.gemini/config/skills/` stays identical.
