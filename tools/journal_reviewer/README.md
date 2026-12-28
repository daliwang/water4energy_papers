# Journal-Affiliated Blind Peer-Review & Meta-Review Agent

A reusable, strictly blind academic peer-review and meta-review agent affiliated with a specific scholarly journal (pre-configured with **Elsevier *Climate Services*** and extensible to any journal via OpenAlex + CrossRef onboarding).

## Quickstart (Standalone CLI)

Run from the `Papers/` repository root:

```bash
# 1. Inspect available journal profiles
python3 -m tools.journal_reviewer list-journals
python3 -m tools.journal_reviewer show-journal --journal climate_services

# 2. Onboard any new journal (e.g., AMS AIES, AGU WRR, HESS, BAMS)
python3 -m tools.journal_reviewer onboard --name "Artificial Intelligence for the Earth Systems" --issn "2769-7525" --slug aies

# 3. Deterministic Managing-Editor screening only (fast, offline)
python3 -m tools.journal_reviewer screen \
  --journal climate_services \
  --pdf path/to/submitted_manuscript.pdf \
  --highlights path/to/highlights.txt

# 4. Live OpenAlex & CrossRef community literature grounding
python3 -m tools.journal_reviewer literature \
  --journal climate_services \
  --pdf path/to/submitted_manuscript.pdf

# 5. Full blind Editorial Panel review + Associate Editor meta-review
python3 -m tools.journal_reviewer review \
  --journal climate_services \
  --pdf path/to/submitted_manuscript.pdf \
  --supplement path/to/supplement.pdf \
  --highlights path/to/highlights.txt \
  --out path/to/review_output

# 6. Revision (R1/R2) re-review mode
python3 -m tools.journal_reviewer review \
  --journal climate_services \
  --mode revision \
  --pdf path/to/revised_manuscript.pdf \
  --prior-decision path/to/prior_decision_letter.md \
  --response-letter path/to/response_to_reviewers.pdf

# 7. Pure Meta-Review mode (synthesizing external human/AI reviewer reports)
python3 -m tools.journal_reviewer review \
  --journal climate_services \
  --mode metareview \
  --pdf path/to/submitted_manuscript.pdf \
  --external-review reviewer_a.md \
  --external-review reviewer_b.md
```

## Antigravity Native Usage

Simply ask Antigravity to run a blind journal review or meta-review for a target journal and PDF path — the `journal-peer-reviewer` skill (installed both in `Papers/.agents/skills/journal-peer-reviewer/` and globally in `~/.gemini/config/skills/journal-peer-reviewer/`) orchestrates the full 5-stage blind panel using `run_workflow` with zero external LLM API keys required.

## Running Unit Tests

```bash
python3 -m unittest tools/journal_reviewer/tests/test_journal_reviewer.py -v
```
