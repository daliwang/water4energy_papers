---
name: paper-lifecycle-pipeline
description: >-
  End-to-end 8-phase Scientific Paper Lifecycle & Review Pipeline orchestrating
  portfolio rescoping, reproducible versioned drafting, author-side Co-Scientist
  review & 4-bucket triage, parallel Main+SI splitting, fresh-reader de-scar &
  natural-prose gating, strictly blind journal-affiliated simulated peer review
  (OpenAlex/CrossRef-grounded), bounded R1/R2 revisions, and automated
  submission packaging. Use when starting a new paper, rescoping a rejected
  manuscript, running release gates, promoting a manuscript version, or
  assembling a verified journal submission package.
---

# Scientific Paper Lifecycle & Review Pipeline (`paper-lifecycle-pipeline`)

Use this top-level meta-skill to guide any scientific manuscript cleanly from **initial concept or rejection letter (`v0`)** through **camera-ready journal submission package (`vN`)** while preventing review-driven bloat, embargo leaks, AI prose artifacts, and unverified citations.

Full SOP & empirical `v0 → v7` benchmark: [`docs/PAPER_LIFECYCLE_PLAYBOOK.md`](../../../docs/PAPER_LIFECYCLE_PLAYBOOK.md) and [`docs/CASE_STUDY_AIES_TO_CLIMATE_SERVICES_V7.md`](../../../docs/CASE_STUDY_AIES_TO_CLIMATE_SERVICES_V7.md).

---

## 8-Phase Lifecycle Contract

| Phase | Goal | Primary Tool / Skill | Exit Artifact / Gate |
|---|---|---|---|
| **0. Intake & Scope Contract** | Analyze rejection letter or concept; split scope vs. sibling papers; onboard target journal | `python3 -m tools.paper_pipeline init` + `journal_reviewer onboard` | `paper_manifest.json`, `SCOPE_CONTRACT.md`, journal profile |
| **1. Staged Data & Draft (`v1`)** | Run deterministic local verification scripts on staged archives; draft non-destructive `v1` | Local `scripts/` + `bib-verify` | `results_v1/*.json`, `manuscript_v1/`, `figures_v1/` |
| **2. Author-Side Co-Scientist Review** | Surface technical vulnerabilities before external review | `coscientist-paper-review` (Pass 1–2) | `pass1_critique.md`, `triage.json`, **Human Gate 1** |
| **3. Bounded Execution & Main/SI Split** | Execute CPU-feasible diagnostics; route ≥50% of secondary checks to SI; verify all DOIs | `paper_pipeline promote` + `bib-verify` | `manuscript_v(k)/main.tex` + `Supplementary_Material.pdf` |
| **4. De-Scar, Style & Prose Gate** | Strip revision scar tissue; align journal sections/caps; pass all 6 deterministic gates | `academic-natural-prose` + `paper_pipeline gate` | `pipeline_gate_report.json` (`ALL GATES PASSED`) |
| **5. Blind Simulated Journal Review** | Cold PDF-only review by 3 dynamic specialists + AE meta-review grounded in OpenAlex/CrossRef | `journal-peer-reviewer` (`mode=initial`) | `decision_letter_and_metareview.md`, **Human Gate 2** |
| **6. Bounded R1/R2 Revision Loop** | Honor AE waivers; run lightweight local checks; generate `latexdiff` & Response Letter | `paper_pipeline promote` + optional `journal-peer-reviewer` (`mode=revision`) | `manuscript_v(N)/`, `Response_to_Reviewers.pdf`, `diff.pdf` |
| **7. Submission Packager & Release** | Build numbered portal bundle, flat `LaTeX_Source.zip` (+ isolated compile test), re-run gates | `python3 -m tools.paper_pipeline package` + `gate` | `submission_package_v(N)/` + `SUBMISSION_CHECKLIST.md` |

---

## Core CLI Commands (Run from `Papers/` Root)

```bash
# 1. Initialize a new manuscript workspace
python3 -m tools.paper_pipeline init \
  --dir <paper_dir> --paper-id <slug> --title "<Title>" --journal <journal_slug>

# 2. Check lifecycle progress, blind-review rounds & human gates
python3 -m tools.paper_pipeline status --manifest <paper_dir>/paper_manifest.json

# 3. Run all 6 deterministic gates (prose, preflight/bib, split-case embargo, highlights, cover letter, non-destructive git)
python3 -m tools.paper_pipeline gate --manifest <paper_dir>/paper_manifest.json

# 4. Verify a .bib file or fetch a verified DOI via CrossRef -> OpenAlex fallback
python3 -m tools.paper_pipeline bib-verify --bib <path/to/refs.bib>
python3 -m tools.paper_pipeline bib-verify --fetch-doi "key2025=10.xxxx/..." --bib <refs.bib> --append

# 5. Non-destructively promote vN -> v(N+1) (locks vN in protected dirs)
python3 -m tools.paper_pipeline promote --manifest <paper_dir>/paper_manifest.json --reason "R1 major revision"

# 6. Build complete submission package + standalone flat-zip compile check
python3 -m tools.paper_pipeline package --manifest <paper_dir>/paper_manifest.json

# 7. Keep workspace .agents/skills/* and ~/.gemini/config/skills/* synchronized
python3 -m tools.paper_pipeline sync-skills --check
```

---

## Mandatory Guardrails & Stop Rules
1. **Non-Destructive Versioning:** Never edit prior version directories (`manuscript_v1..v(N-1)`, `figures_v*`, `submission_package_v*`). Always call `promote` before major passes.
2. **Human-in-the-Loop Gates:** Never start major new experiments without explicit human approval at **Human Gate 1** (4-bucket triage) and **Human Gate 2** (blind-review scope guard honoring Associate Editor waivers).
3. **Anti-Infinite-Loop Stop Rule:** Cap blind simulated review at **`max_blind_review_rounds = 2`** (Initial + R1 re-check). Once a submission reaches `Minor Revision` or `Accept` with all 6 deterministic gates green, proceed directly to Phase 7 submission.
4. **Zero Fabricated Numbers or Citations:** Every added number must trace to an executed local script; every added citation must pass `bib-verify` (CrossRef/OpenAlex).
5. **Split-Case Embargo Isolation:** Maintain distinct `case_insensitive_terms` and `case_sensitive_terms` in `paper_manifest.json` so restricted project acronyms never leak while normal domain vocabulary passes cleanly.
