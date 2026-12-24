# Co-Scientist Paper Review Agent

Standalone Python CLI and Antigravity skill wrapper for running structured, multi-pass scientific paper reviews with Google DeepMind's **AI Co-Scientist** (hosted API/SDK) or a local Co-Scientist-architecture multi-agent loop.

- **Cross-Platform Setup & Testing (Lux, macOS, Linux):** [SETUP_AND_TESTING.md](SETUP_AND_TESTING.md)
- **Full Agent Architecture & Onboarding Spec:** [AGENT_SPEC.md](AGENT_SPEC.md)
- **Python Dependencies:** [requirements.txt](requirements.txt)

## Architecture

1. **GitHub Sync (`git_sync.py`)** — Safely fetches and fast-forward pulls (`git pull --ff-only`) the latest pushed manuscript from GitHub before starting a review run.
2. **Manuscript Bundler (`manuscript.py`)** — Extracts page-indexed PDF text (`pypdf`), LaTeX metadata (title, abstract, highlights, sections, figure/table labels, citations), BibTeX keys, and compact summaries of staged JSON validation results.
3. **Deterministic Local Pre-Flight Auditor (`auditor.py`)** — Checks Elsevier Highlights length/count (`<= 85` chars), missing BibTeX keys, unresolved `\ref{}`, forbidden internal project codes, unfilled placeholders (`[specify ...]`, `TODO`), and defensive LLM negation cadence.
4. **Pluggable Co-Scientist Backends (`backends.py`)**:
   - `gemini-enterprise` — Official Google Cloud Discovery Engine `:streamAssist` API (`science.cloud.google` / `vertexaisearch.cloud.google`, authenticated via `gcloud` / Google ADC).
   - `http-rest` — Hosted Co-Scientist REST endpoint (Bearer API key or Google ADC, sync or async job polling).
   - `vertex-reasoning-engine` — Deployed Vertex AI Reasoning / Agent Engine (`:query` via Google ADC).
   - `genai-interactions` — Hosted agent via `google-genai` `client.interactions.create(agent=..., background=True)` + polling.
   - `local-multiagent` — Built-in 4-stage Co-Scientist loop (`Generation` -> `Adversarial Reflection` -> `Elo Pairwise Ranking Tournament` -> `Evolution & Meta-Review`) over `google-genai`.
   - `dry-run` — Offline packaging & payload preview (zero network calls) + `ingest` command for smooth Web UI handoff.

## Quick Start

From the repository root (`/Users/7xw/Documents/Work/Water4Energy/Papers`):

```bash
CONFIG="odds_ladder_aies/climate_services_paper/co_scientist_review/review_config.json"

# 0. Test whether your Gemini Enterprise project exposes programmatic streamAssist agents
python3 -m tools.coscientist_reviewer probe-enterprise --project 503261255890

# 1. Verify git branch, files, and credential/endpoint presence
python3 -m tools.coscientist_reviewer doctor --config "$CONFIG"

# 2. Pull newly pushed manuscript changes from GitHub
python3 -m tools.coscientist_reviewer pull --config "$CONFIG"

# 3. Run deterministic local pre-flight audit
python3 -m tools.coscientist_reviewer audit --config "$CONFIG"

# 4. Dry-run Pass 1 (inspect/copy prompt for science.cloud.google Web UI if API is restricted)
python3 -m tools.coscientist_reviewer run --pass 1 --backend dry-run --config "$CONFIG"

# 4b. If using the Web UI, import the exported report into triage.json + README.md:
python3 -m tools.coscientist_reviewer ingest --pass 1 --file path/to/exported_review.md --config "$CONFIG"

# 5. Live Pass 1 review (auto-selects Gemini Enterprise / hosted Co-Scientist API if configured)
python3 -m tools.coscientist_reviewer run --pass 1 --pull --config "$CONFIG"

# 6. Edit triage.json (set triage to Fix / Diagnostic / Reframe / Drop), then run Pass 2
python3 -m tools.coscientist_reviewer run --pass 2 --config "$CONFIG"

# 7. After local code/LaTeX revisions & PDF rebuild, run Pass 3 re-review
python3 -m tools.coscientist_reviewer run --pass 3 --config "$CONFIG"
```

## Safe Credentials Setup

See [`.env.example`](.env.example). Store credentials in `~/.env` (or gitignored repo `.env`) using hidden input (`read -s`), never commit secrets, and never echo keys into chat logs.

## Running Unit Tests

```bash
python3 -m unittest discover -s tools/coscientist_reviewer/tests -v
```
