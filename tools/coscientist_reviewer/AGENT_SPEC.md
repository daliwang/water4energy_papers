# Co-Scientist Paper Review Agent Specification

This document defines the portable architecture of the **Co-Scientist Paper Review Agent** stored in this repository so it can be run identically on **OLCF Lux**, **macOS**, **Linux workstations**, **CI**, or inside **Antigravity**.

---

## 1. Agent Purpose & Scope

Automate rigorous, reproducible, scientist-in-the-loop pre-submission peer review and revision planning for scientific manuscripts tracked in GitHub:

1. **Pull & Verify:** Safely fast-forward pull pushed manuscript commits (`git pull --ff-only`) without clobbering uncommitted local work.
2. **Pre-Flight Deterministic Audit:** Run zero-hallucination checks on `.tex`, `.bib`, and rendered `.pdf` before spending any LLM/Co-Scientist compute (Highlights length/count, unresolved `\ref{}`, missing/unused BibTeX entries, forbidden internal project codes, unfilled placeholders, defensive LLM prose density).
3. **3-Pass Co-Scientist Review Lifecycle:**
   - **Pass 1 — Adversarial Peer Review & Vulnerability Tournament:** Multi-agent *Generation -> Adversarial Reflection -> Elo Pairwise Ranking Tournament -> Evolution & Meta-Review*, producing `pass1_critique.md` + machine-readable `triage.json` + human triage table in `README.md`.
   - **Pass 2 — Scientist-in-the-Loop Revision & Sensitivity-Test Plan:** Reads human-triaged critiques (`Fix` / `Diagnostic` / `Reframe` / `Drop`) + staged local validation assets and ranks CPU-feasible diagnostic experiments and narrative edits -> `pass2_revision_plan.md`.
   - **Pass 3 — Pre-Submission Re-Review & Consistency Audit:** Evaluates the revised PDF + changelog against Pass 1 critiques for internal consistency and remaining deal-breakers -> `pass3_rereview.md`.
4. **Local Verification & Execution Guardrails:**
   - Never fabricate quantitative results (every proposed diagnostic must be executed in local `scripts/` against real data).
   - Programmatically verify every new or modified citation (DOI, authors, title, venue, claim support) before adding to `references.bib`.
   - Preserve authentic human domain prose (avoid staccato *"X is not Y"* disclaimer walls).
   - Enforce per-paper `hard_constraints` (e.g., strict scope non-overlap with `HEADWATER-FM`).

---

## 2. Two Execution Surfaces (Shared Config & Output Contract)

Both execution surfaces read the exact same per-paper `review_config.json` and write identical artifacts under `<paper>/co_scientist_review/`:

| Surface | Entrypoint | Best For |
|---|---|---|
| **Standalone Python CLI Agent** | `python3 -m tools.coscientist_reviewer {doctor,pull,audit,probe-enterprise,run,ingest}` | Running on **Lux**, **macOS**, **Linux**, or **CI** against any hosted Co-Scientist API (`http-rest`, `vertex-reasoning-engine`, `genai-interactions`, `gemini-enterprise`), `local-multiagent`, or `dry-run` + Web UI `ingest`. |
| **Antigravity Native Skill & Workflow** | [`.agents/skills/coscientist-paper-review/SKILL.md`](../../.agents/skills/coscientist-paper-review/SKILL.md) + [`antigravity_review_workflow.py`](../../.agents/skills/coscientist-paper-review/scripts/antigravity_review_workflow.py) | Interactive Antigravity sessions with parallel multi-agent Generation, Reflection, Elo Tournament, citation checking (`citation-checker`), and direct `.tex`/code revision execution. |

---

## 3. Repository File Map

```text
.
├── AGENTS.md                                                    # Repo-level agent instructions (auto-discovered)
├── .agents/skills/coscientist-paper-review/
│   ├── SKILL.md                                                 # Antigravity workspace skill
│   └── scripts/antigravity_review_workflow.py                   # 4-stage run_workflow multi-agent script
├── tools/coscientist_reviewer/
│   ├── AGENT_SPEC.md                                            # This specification
│   ├── SETUP_AND_TESTING.md                                     # Lux / macOS / Linux setup & test runbook
│   ├── README.md                                                # CLI quickstart
│   ├── requirements.txt                                         # Minimal Python dependencies
│   ├── .env.example                                             # Non-secret env variable template
│   ├── config.py                                                # Pydantic config + safe ~/.env loader
│   ├── git_sync.py                                              # Safe git fetch & --ff-only pull
│   ├── manuscript.py                                            # PDF/TeX/BibTeX/JSON bundler
│   ├── auditor.py                                               # Deterministic pre-flight auditor + triage writer
│   ├── prompts.py                                               # Pass 1 / Pass 2 / Pass 3 Research Goal builders
│   ├── backends.py                                              # Pluggable hosted + local multi-agent backends
│   ├── cli.py / __main__.py                                     # CLI entrypoint
│   └── tests/test_reviewer.py                                   # Unit & end-to-end dry-run test suite
└── odds_ladder_aies/climate_services_paper/
    ├── CO_SCIENTIST_REVIEW_PLAYBOOK.md                          # Tailored *Climate Services* playbook
    └── co_scientist_review/
        ├── review_config.json                                   # Paper-specific probe axes & constraints
        ├── local_preflight_audit.json                           # Latest deterministic audit
        ├── pass1_research_goal_for_web_ui.txt                   # Copy-paste Pass 1 prompt for science.cloud.google
        ├── pass1_critique.md / triage.json / README.md          # Pass 1 outputs & triage sheet
        ├── pass2_revision_plan.md                               # Pass 2 ranked revision plan
        ├── pass3_rereview.md                                    # Pass 3 pre-submission re-review
        └── runs/<timestamp>_pass<N>_<backend>/                  # Immutable run archives & traces
```

---

## 4. Onboarding a New Paper (e.g., `HEADWATER-FM`)

To onboard any new manuscript in this repo or another repository:
1. Create `<paper_dir>/co_scientist_review/review_config.json` following [`odds_ladder_aies/climate_services_paper/co_scientist_review/review_config.json`](../../odds_ladder_aies/climate_services_paper/co_scientist_review/review_config.json).
2. Set `paper_id`, `paper_title`, `target_journal`, `git.branch`, `manuscript.*` paths, 4–6 domain-specific `probe_axes`, and explicit `hard_constraints`.
3. Run `doctor`, `audit`, and `run --pass 1 --pull --config <new_config.json>`.
