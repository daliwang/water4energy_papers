---
name: journal-peer-reviewer
description: >-
  Runs a strictly blind, journal-affiliated academic peer-review and Associate
  Editor meta-review panel for a submitted manuscript PDF (starting with
  Elsevier Climate Services, extensible to any scholarly journal via automated
  OpenAlex + CrossRef onboarding). Uses zero pre-defined paper knowledge,
  enforces strict blind submission isolation, grounds novelty in live OpenAlex
  and CrossRef community literature, applies first-principles scientific and
  statistical reasoning across 3 dynamically assigned specialist reviewers, and
  produces a calibrated Journal Decision Letter, Meta-Review, weighted rubric
  scorecard, and individual anonymous reports. Use when the user asks to review
  or meta-review a submitted paper from a specific journal's editorial
  perspective, simulate journal peer review blindly, conduct an R1/R2 revision
  re-review, or onboard a new target journal profile.
---

# Journal-Affiliated Blind Peer-Review & Meta-Review Skill

Use this skill whenever the user wants an **independent, blind, journal-affiliated review or meta-review** of a submitted manuscript PDF—with **zero pre-defined knowledge** of the paper, grounded in the target journal's objectives, editorial preferences, and live community literature.

> **Blind Editorial Isolation Guarantee:** Unlike author-side review configs (`coscientist-paper-review`), this agent NEVER reads `review_config.json`, author `.tex`/`.bib` sources, git history, earlier draft folders (`v1..v4`), or internal triage notes. It stages sanitized copies (`submitted_manuscript.pdf`) into an isolated `intake_submission/` directory and evaluates the submission cold—just like an external journal editorial board.

---

## Supported Modes

| Mode | When to Use | Inputs |
|---|---|---|
| `initial` (default) | First-time blind peer review & editorial decision for a submitted PDF | `--journal`, `--pdf` (+ optional `--supplement`, `--highlights`, `--cover-letter`) |
| `revision` | Round 1 / Round 2 re-review after author revision | Same + `--prior-decision` + `--response-letter` |
| `metareview` | Associate Editor meta-review synthesizing external human/AI reviews (or paper + external reviews) | `--journal`, `--pdf`, `--external-review <R1> ...` |

---

## End-to-End Procedure

### Step 1: Confirm or Onboard the Target Journal Profile
1. List available journal profiles:
   ```bash
   python3 -m tools.journal_reviewer list-journals
   ```
   *(Pre-built: `climate_services` — Elsevier Climate Services, ISSN `2405-8807`, OpenAlex `S2898315726`.)*
2. If the requested journal is not yet registered, onboard it automatically from OpenAlex + CrossRef (and optionally enrich `aims_and_scope` / `structural_requirements` via web search of the journal's official Guide for Authors):
   ```bash
   python3 -m tools.journal_reviewer onboard --name "<Journal Name>" --issn "<ISSN>" --slug "<slug>"
   ```
3. To update bibliometrics and recent 2024–2026 articles for an existing journal:
   ```bash
   python3 -m tools.journal_reviewer refresh-journal --journal <slug>
   ```

### Step 2: Choose Execution Surface

#### Path A — Antigravity-Native Multi-Agent Blind Editorial Panel (Recommended; Zero External LLM Key Needed)
Run [`scripts/journal_panel_workflow.py`](./scripts/journal_panel_workflow.py) with `run_workflow`:

```text
run_workflow(
  ScriptPath="<SKILL_DIR>/scripts/journal_panel_workflow.py",
  Args={
    "journal": "climate_services",
    "pdf_path": "<ABSOLUTE_PATH_TO_SUBMITTED_PDF>",
    "output_dir": "<ABSOLUTE_OUTPUT_DIR>",
    "mode": "initial",
    "supplement_path": "",
    "highlights_path": "",
    "cover_letter_path": "",
    "response_letter_path": "",
    "prior_decision_path": "",
    "external_review_paths": [],
    "skip_literature": false
  },
  Description="Blind journal editorial panel review & meta-review"
)
```

What the workflow executes automatically:
1. **Stage 0 — Blind Intake & Managing-Editor Screening:** Stages sanitized copies (`submitted_manuscript.pdf`) into `<output_dir>/intake_submission/` and runs deterministic journal compliance & complexity checks (`screening_report.json`).
2. **Stage 1 — Handling Editor Desk Triage:** Cold-reads the staged submission against the Journal Profile, verifies Aims & Scope fit, derives 4–5 scholarly search queries, and dynamically assigns **3 complementary blind specialist reviewers** tailored purely to what the paper claims and does (`desk_triage.json`).
3. **Stage 2 — Live Community Literature Grounding:** Queries **OpenAlex** (both inside the target journal's corpus and across the broader scholarly field since 2018) and verifies a sample of manuscript DOIs via OpenAlex + **CrossRef** (`community_literature.md` & `.json`).
4. **Stage 3 — Three Independent Parallel Blind Specialist Reviews:** Each specialist reads ONLY `intake_submission/` + the Journal Profile + the verified Community Literature Brief (inspecting text and PDF figures/tables), applies first-principles scientific/statistical reasoning, and returns structured Major/Minor critiques with `Main-Text` vs. `Supplement-SI` vs. `Trim/Simplify` guidance (`reviews/reviewer_{1,2,3}.md`).
5. **Stage 4 — Senior Associate Editor / Meta-Reviewer Synthesis:** Fact-checks all 3 reviewer reports directly against the staged PDF, adjudicates disagreements, explicitly waives ungrounded or scope-creeping reviewer demands, and writes the calibrated **Formal Decision Letter, Meta-Review & Weighted Scorecard** (`decision_letter_and_metareview.md` + `editorial_summary.json`).

#### Path B — Standalone Portable Python CLI (macOS / Linux / OLCF Lux / CI)
Run from the `Papers/` repository root (supports `local-gemini`, `gemini-enterprise`, or `dry-run`):
```bash
python3 -m tools.journal_reviewer review \
  --journal climate_services \
  --pdf <MANUSCRIPT.pdf> \
  --highlights <HIGHLIGHTS.txt> \
  --out <OUTPUT_DIR>
```

### Step 3: Present Persisted Editorial Packet
All outputs are persisted automatically under `<output_dir>/`:
- `decision_letter_and_metareview.md` — Complete journal decision letter, meta-review, weighted rubric scorecard, screening summary, literature grounding, and all 3 anonymous reviews.
- `editorial_summary.json` — Machine-readable decision, rubric scores, and binding priorities.
- `community_literature.md` — Verified OpenAlex & CrossRef citations (with real DOIs and URLs).
- `reviews/reviewer_{1,2,3}.md` — Individual anonymous specialist reports.
- `REVIEW_LOG.md` — Append-only editorial audit log.

When summarizing results to the user, link directly to `decision_letter_and_metareview.md` and `community_literature.md`, and note that OpenAlex data was used (per https://help.openalex.org/ terms).

---

## Guardrails
- **Never violate blind isolation:** Reviewer and editor agents must NEVER read any file outside `<output_dir>/intake_submission/` (no author `.tex`, no earlier versions, no local code/data, no `co_scientist_review/`).
- **Never fabricate citations or DOIs:** Cite only papers verified in `community_literature.md` or canonical works certain to exist.
- **Never print secrets:** Keep `OPENALEX_API_KEY`, `GEMINI_API_KEY`, or cloud credentials strictly inside `~/.env`.
- **Keep recommendations proportional:** Distinguish binding scientific/utility deal-breakers from optional or SI-routable checks; avoid driving defensive manuscript bloat.
