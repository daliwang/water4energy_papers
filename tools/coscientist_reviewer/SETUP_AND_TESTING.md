# Cross-Platform Co-Scientist API Configuration & Testing Guide (Lux, macOS, Linux)

This guide documents how to configure, verify, and test the **Co-Scientist Paper Review Agent** (`tools.coscientist_reviewer`) across **OLCF Lux**, **macOS**, and other Linux workstations from a single GitHub repository (`daliwang/water4energy_papers`).

---

## 1. Prerequisites & Fresh-Machine Setup (Lux, macOS, Linux)

### 1.1 Clone / Pull the Repository
```bash
git clone git@github.com:daliwang/water4energy_papers.git
cd water4energy_papers
git checkout feat/dali/climate-services-s2s2d-extract
git pull --ff-only
```

### 1.2 Python Environment (`Python >= 3.10`)
```bash
python3 -m venv .venv-coscientist
source .venv-coscientist/bin/activate
pip install --upgrade pip
pip install -r tools/coscientist_reviewer/requirements.txt
```
*(On Lux / HPC login nodes, load your site Python/conda module first if system `python3` is older than 3.10, and avoid putting `.venv-coscientist/` under git tracking.)*

### 1.3 Google Cloud CLI (`gcloud`)
Required when authenticating via Google Cloud OAuth / Application Default Credentials (ADC):
- **macOS:** `brew install --cask gcloud-cli`
- **Linux / Lux (no root needed):** install the user-space Google Cloud CLI tarball into `$HOME/google-cloud-sdk` and add `$HOME/google-cloud-sdk/bin` to `PATH`.

Authenticate with the institutional Google account that has access to your GCP project / Co-Scientist tenant:
```bash
# On macOS (opens local browser):
gcloud auth login
gcloud auth application-default login

# On headless Linux / Lux login nodes (copy-paste OAuth link):
gcloud auth login --no-launch-browser
gcloud auth application-default login --no-launch-browser
```

---

## 2. Verified Institutional Findings (Project `503261255890`)

Live verification conducted on `2026-12-22` against the Water4Energy Gemini Enterprise tenant (`science.cloud.google/us/.../science/enterprise/?project=503261255890`):

| Check | Endpoint / Command | Observed Result | Takeaway |
|---|---|---|---|
| Discovery Engine `global` | `probe-enterprise --project 503261255890 --location global` | `HTTP 200`, `0` engines | Auth works, but Water4Energy engine is **not** in `global`. |
| Discovery Engine `us` | `probe-enterprise --project 503261255890 --location us` | `HTTP 200`, found engine `wtr4ener-0246-gemini_1796240677635` (`APP_TYPE_INTRANET`) | Engine lives in **`us`** (`https://us-discoveryengine.googleapis.com`). |
| List agents (`v1alpha/.../agents`) | `probe-enterprise --project 503261255890 --location us` | `HTTP 403` (`discoveryengine.agents.manage` denied) | Admin-only listing permission; does **not** block user `:streamAssist`. |
| Live `:streamAssist` ping | `probe-enterprise --project 503261255890 --location us --engine-id wtr4ener-0246-gemini_1796240677635 --ping` | `HTTP 200` (`root_agent`) | Programmatic `:streamAssist` works; `root_agent` delegates to `imagen_agent`, `videogen_agent`, `docgen_agent`, and `file_and_coding_agent`, **not** Co-Scientist. |
| Native Co-Scientist Web UI | `science.cloud.google/us/cid/.../science/enterprise/` | Browser Workbench active | Use `dry-run` -> paste `research_goal.txt` + PDF -> `ingest`, **or** wire the Lux Co-Scientist API below. |

---

## 3. Configuring the Co-Scientist API Across Machines (`~/.env`)

**Security Rule:** Store all endpoints, IDs, and tokens in **`$HOME/.env`** (or gitignored repo-root `.env`). Never commit `.env` or paste secret tokens into chat/logs. Set strict permissions on `~/.env`:
```bash
touch "$HOME/.env" && chmod 600 "$HOME/.env"
```

Choose the backend matching your verified Lux Co-Scientist API and add its variables to `~/.env` on **Lux**, **macOS**, and any other workstation:

### Option A — Hosted Co-Scientist REST Endpoint (`http-rest`)
Use when Lux calls a dedicated REST URL (e.g., DOE Genesis / Google Cloud Co-Scientist API gateway):
```bash
printf "Enter COSCIENTIST_ENDPOINT: " && read -r val && echo "COSCIENTIST_ENDPOINT=$val" >> "$HOME/.env"
# Optional async polling template (supports {job_id}, {run_id}, {name}):
# echo 'COSCIENTIST_POLL_ENDPOINT=https://.../runs/{job_id}' >> "$HOME/.env"
# If using an API key / bearer token (typing hidden); skip if authenticating via gcloud ADC:
printf "Enter COSCIENTIST_API_KEY (hidden): " && read -s val && echo && echo "COSCIENTIST_API_KEY=$val" >> "$HOME/.env"
```

### Option B — Vertex AI Reasoning / Agent Engine (`vertex-reasoning-engine`)
Use when Lux invokes a deployed Vertex AI Reasoning/Agent Engine resource:
```bash
printf "Enter VERTEX_REASONING_ENGINE: " && read -r val && echo "VERTEX_REASONING_ENGINE=$val" >> "$HOME/.env"
printf "Enter GOOGLE_CLOUD_PROJECT: " && read -r val && echo "GOOGLE_CLOUD_PROJECT=$val" >> "$HOME/.env"
```

### Option C — `google-genai` Interactions API (`genai-interactions`)
Use when Lux invokes a hosted agent ID via `google-genai` `client.interactions.create(agent=..., background=True)`:
```bash
printf "Enter COSCIENTIST_AGENT_ID: " && read -r val && echo "COSCIENTIST_AGENT_ID=$val" >> "$HOME/.env"
# Either API key OR Vertex AI project (set use_vertexai=true in review_config.json):
printf "Enter GEMINI_API_KEY (hidden): " && read -s val && echo && echo "GEMINI_API_KEY=$val" >> "$HOME/.env"
```

### Option D — Gemini Enterprise Discovery Engine (`gemini-enterprise`)
Use for automated PDF/code verification or second-opinion reviews via `wtr4ener-0246-gemini_1796240677635` (native PDF upload via `:addContextFile` + `:streamAssist`):
```bash
cat <<'EOF' >> "$HOME/.env"
GEMINI_ENTERPRISE_PROJECT=503261255890
GEMINI_ENTERPRISE_LOCATION=us
GEMINI_ENTERPRISE_ENGINE_ID=wtr4ener-0246-gemini_1796240677635
EOF
```

### Option E — Local 4-Stage Co-Scientist Multi-Agent Loop (`local-multiagent`)
Runs DeepMind's 4-stage *Generation -> Reflection -> Elo Tournament -> Meta-Review* architecture using standard Gemini / Vertex AI (`GEMINI_API_KEY` or `GOOGLE_CLOUD_PROJECT`).

### Verified Tenant Parameters & Pending Admin Upgrade
- **Verified Gemini Enterprise API (works today on Mac & Lux via `gcloud` ADC):**
  - `GEMINI_ENTERPRISE_PROJECT=503261255890`
  - `GEMINI_ENTERPRISE_LOCATION=us`
  - `GEMINI_ENTERPRISE_ENGINE_ID=wtr4ener-0246-gemini_1796240677635`
  - Calls `default_assistant` (`root_agent` + `file_and_coding_agent`, with native PDF upload via `:addContextFile`).
- **Genuine DeepMind Co-Scientist (today):** Accessed via the `science.cloud.google` Web Workbench (`dry-run` -> paste `pass1_research_goal_for_web_ui.txt` + PDF -> `ingest`).
- **If an institutional/GCP admin later enables a direct programmatic Co-Scientist endpoint or `agentId`:** Add `GEMINI_ENTERPRISE_AGENT_ID`, `COSCIENTIST_ENDPOINT`, `VERTEX_REASONING_ENGINE`, or `COSCIENTIST_AGENT_ID` to `~/.env` (zero code changes needed).

---

## 4. Standardized Cross-Platform Verification & Smoke-Test Suite

Run these 5 checks on every newly configured machine (Lux, macOS, or Linux) from the repo root:

```bash
CONFIG="odds_ladder_aies/climate_services_paper/co_scientist_review/review_config.json"

# Test 1: Offline unit & integration tests (must pass 5/5 in <2s)
python3 -m unittest discover -s tools/coscientist_reviewer/tests -v

# Test 2: Environment, git branch, manuscript files, and credential presence (prints SET/missing only)
python3 -m tools.coscientist_reviewer doctor --config "$CONFIG"

# Test 3: Deterministic local LaTeX / BibTeX / Highlights pre-flight audit
python3 -m tools.coscientist_reviewer audit --config "$CONFIG"

# Test 4: Offline Pass 1 packaging dry-run (verifies PDF extraction & prompt assembly)
python3 -m tools.coscientist_reviewer run --pass 1 --backend dry-run --config "$CONFIG"

# Test 5: Live connectivity test (choose the one matching your configured backend)
#   5a. Gemini Enterprise ping:
python3 -m tools.coscientist_reviewer probe-enterprise \
  --project 503261255890 --location us \
  --engine-id wtr4ener-0246-gemini_1796240677635 --ping
#   5b. Live Pass 1 review via auto-detected hosted backend:
# python3 -m tools.coscientist_reviewer run --pass 1 --pull --config "$CONFIG"
```

---

## 5. Common Cross-Platform Pitfalls & Fixes

| Symptom | Likely Cause | Fix |
|---|---|---|
| `git fetch ... Operation not permitted` | Running inside a restricted sandbox without network | Run `pull` in a regular shell (or outside sandbox) with SSH keys loaded (`ssh-add -l`). |
| `gcloud` fails with `Operation not permitted: ~/.config/gcloud` | Sandboxed process cannot read `$HOME/.config/gcloud` | Run `gcloud` / live API CLI commands in your normal terminal or allow access to `~/.config/gcloud`. |
| `HTTP 403 discoveryengine.agents.manage` during `probe-enterprise` | Standard user role cannot list agents on `v1alpha` | Expected for non-admin accounts; test `:streamAssist` directly with `--engine-id ... --ping`. |
| `Auto-Resolved Backend: dry-run` in `doctor` | None of the hosted env vars are set in shell or `~/.env` | Add the chosen backend's env vars to `~/.env` and re-run `doctor`. |
| Headless Lux OAuth failure | No local browser on HPC login node | Use `gcloud auth login --no-launch-browser` and `gcloud auth application-default login --no-launch-browser`. |
