# Journal-Affiliated Blind Peer-Review & Meta-Review Agent Specification

This document defines the architecture and blind-review contract of the **Journal-Affiliated Peer-Review & Meta-Review Agent** (`tools.journal_reviewer` + Antigravity `journal-peer-reviewer` skill).

---

## 1. How This Agent Differs from Author-Side `coscientist_reviewer`

| Dimension | Author-Side `coscientist_reviewer` | Journal-Affiliated `journal_reviewer` |
|---|---|---|
| **Perspective** | Author's internal pre-submission vulnerability hunter | Affiliated Journal Editorial Board (Handling Editor + 3 Blind Specialists + Associate Editor / Meta-Reviewer) |
| **Prior Paper Knowledge** | Requires hand-authored `review_config.json` (`probe_axes`, `hard_constraints`, `seed_assets`, `.tex` paths) | **Zero pre-defined paper knowledge.** Accepts ONLY the submitted PDF (+ optional Supplement / Highlights / Cover Letter / Response Letter) |
| **Isolation Contract** | Reads repo `.tex`, `.bib`, and local validation JSONs | **Strict Blind Isolation:** stages sanitized copies (`submitted_manuscript.pdf`) into `intake_submission/` and forbids inspecting any author repo files, earlier drafts, or git history |
| **Journal Knowledge** | Target journal string only | Modular, verified **Journal Profile** (`journals/<slug>/profile.json` + `EDITORIAL_CHARTER.md`): Aims & Scope, Objectives, Desk-Reject Triggers, Editorial Preferences, Weighted Rubric, Decision Calibration, Canonical & Recent Articles |
| **Community Grounding** | Static manuscript context | **Live OpenAlex + CrossRef Literature Grounding:** retrieves closest in-journal articles, competing broader-field papers, and verifies a sample of manuscript DOIs dynamically after reading the submission |
| **Editorial Output** | Elo-ranked critique list + author triage table | Authentic **Journal Decision Letter**, **Associate Editor Meta-Review** (adjudicating reviewer disagreements and waiving over-demanding scope creep), **Weighted Scorecard**, and **3 Appended Anonymous Specialist Reports** |

---

## 2. Five-Stage Blind Editorial Panel Architecture

1. **Stage 0 — Strict Blind Submission Intake & Managing-Editor Screening (`blind_intake.py`, `screening.py`):**
   - Copies submitted artifacts into `<out>/intake_submission/` with sanitized filenames (`submitted_manuscript.pdf`, `submitted_supplement.pdf`, etc.) so version tags (`v5`) or directory names never leak to reviewers.
   - Runs purely journal-profile-driven technical checks: required sections (*Practical Implications*, *Highlights*, *Data Availability*, *Competing Interests*, *AI Disclosure*), abstract length, highlight character limits, acronym & numeric density, and draft/code artifact hygiene.
2. **Stage 1 — Handling Editor Desk Triage & Dynamic Panel Assignment:**
   - Cold-reads the submission against the Journal Profile.
   - Produces a concise Paper Understanding Memo, Desk-Triage Verdict (`Send to Review` / `Borderline` / `Desk Reject Candidate`), 4–5 targeted scholarly search queries, and **3 dynamically customized specialist reviewer assignments** tailored strictly to what the submission actually claims and does.
3. **Stage 2 — Live Community Literature Grounding (`literature.py`):**
   - Executes the Handling Editor's search queries against **OpenAlex** (scoped both to the affiliated journal's `openalex_source_id` and across the broader scholarly field since 2018) and verifies a sample of manuscript DOIs via OpenAlex + **CrossRef**.
   - Produces `community_literature.md` & `.json` with verified DOIs and abstract snippets so reviewers never hallucinate references.
4. **Stage 3 — Three Independent Blind Specialist Reviews (Parallel):**
   - Three independent reviewers (unable to see each other's reports) evaluate the manuscript from first principles:
     - Mathematical/statistical soundness (causality, data leakage, autocorrelation, circularity, baseline symmetry, uncertainty intervals, internal numerical consistency across Abstract/Text/Tables/Figures).
     - Physical/domain plausibility and generalizability.
     - Explicit journal objectives & real-world utility (e.g., *Climate Services*' "useful, usable, and used" standard and *Practical Implications* clarity).
     - Anti-bloat proportionality (separating truly decision-changing *Major Comments* from *Minor Comments*, advising `Main-Text` vs. `Supplement-SI` vs. `Trim/Simplify`).
5. **Stage 4 — Senior Associate Editor / Meta-Reviewer Synthesis & Formal Decision Letter:**
   - Fact-checks every major reviewer claim directly against the submitted PDF.
   - Synthesizes verified consensus strengths, adjudicates disagreements between reviewers, explicitly **waives or softens** ungrounded or scope-creeping reviewer demands, and issues a calibrated decision (`Accept`, `Minor Revision`, `Major Revision`, `Reject & Resubmit`, or `Reject`).
   - Supports three modes:
     - `initial`: standard blind peer review of a new submission.
     - `revision`: R1/R2 re-review given revised PDF + prior decision letter + authors' point-by-point response letter.
     - `metareview`: Associate Editor meta-review synthesizing external human/AI reviewer reports (+ optional fresh internal panel).

---

## 3. Modular Journal Profile Registry (`journals/<slug>/`)

Each journal lives in its own self-contained folder:
- `profile.json` — Pydantic-validated `JournalProfile` (identity, OpenAlex bibliometrics, Aims & Scope, Editorial Preferences, Structural Requirements, Weighted Rubric, Decision Calibration, Reviewer Archetype Pool, Foundational/Editorial/Recent Literature).
- `EDITORIAL_CHARTER.md` — Concise editorial charter read by all panel members.

### Adding Any New Journal
```bash
python3 -m tools.journal_reviewer onboard \
  --name "Water Resources Research" \
  --issn "0043-1397" \
  --slug wrr
```
Then optionally refine `aims_and_scope` and `structural_requirements` in `journals/wrr/profile.json` against the journal's official Guide for Authors. Refresh bibliometrics and recent published snapshots anytime via:
```bash
python3 -m tools.journal_reviewer refresh-journal --journal climate_services
```

---

## 4. Two Execution Surfaces (Identical Output Contract)

| Surface | Entrypoint | Requirements |
|---|---|---|
| **Antigravity Native Skill & Multi-Agent Workflow** | `.agents/skills/journal-peer-reviewer/SKILL.md` (and global `~/.gemini/config/skills/journal-peer-reviewer/`) + `scripts/journal_panel_workflow.py` | Zero external LLM API keys required; reviewers visually inspect staged PDF figures/tables via `read_file` while strictly isolated to `intake_submission/`. |
| **Standalone Portable Python CLI** | `python3 -m tools.journal_reviewer {list-journals,show-journal,onboard,refresh-journal,screen,literature,review}` | Runs on macOS, Linux, OLCF Lux, or CI with `local-gemini` (`GEMINI_API_KEY` or Vertex AI), `gemini-enterprise` (Discovery Engine), or `dry-run`. |

Both surfaces write identical artifacts under `<output_dir>/`:
- `decision_letter_and_metareview.md`
- `editorial_summary.json`
- `desk_triage.json`
- `screening_report.json`
- `community_literature.md` & `community_literature.json`
- `reviews/reviewer_{1,2,3}.md` & `.json`
- `intake_submission/` (isolated copy + SHA-256 `intake_manifest.json`)
- `REVIEW_LOG.md`
