# Co-Scientist Paper Review Agent — Status Report & Common-Service Roadmap

**Date:** `2026-12-22`  
**Paper:** *Seasonal-to-Annual Probabilistic Outlooks for Regional Water--Energy Planning* (*Climate Services*, Elsevier)  
**Repository / Branch:** `daliwang/water4energy_papers` (`feat/dali/climate-services-s2s2d-extract`)  
**Manuscript Audited:** `../manuscript/climate_services_main.pdf` (20 pages, 61,025 chars, commit `45509cb`, `0` pre-flight errors / `0` warnings)

---

## 1. Executive Summary & Verified Capabilities (Ground Truth)

We built, tested, and pushed a portable **Co-Scientist Paper Review Agent** (`tools/coscientist_reviewer/` + `.agents/skills/coscientist-paper-review/`) and probed Google Cloud Gemini Enterprise connectivity on project **`503261255890`**.

| Execution Path | Status Today | Calls Genuine DeepMind Co-Scientist? | Operational Role (Mac / Lux / Linux) |
|---|---|---|---|
| **1. `science.cloud.google` Web Workbench + Repo `ingest`** | **Working** | **Yes** (genuine DeepMind Co-Scientist) | Upload `manuscript/climate_services_main.pdf` + paste `pass1_research_goal_for_web_ui.txt`, export output, and import via `python3 -m tools.coscientist_reviewer ingest`. |
| **2. Antigravity 4-Stage Multi-Agent Workflow** | **Working** | Replicates Co-Scientist 4-stage loop (*Generation -> Reflection -> Elo Ranking -> Meta-Review*) | 100% automated inside Antigravity (`.agents/skills/coscientist-paper-review/scripts/antigravity_review_workflow.py`); zero external API keys needed. |
| **3. Gemini Enterprise `:streamAssist` API** (`us`, `wtr4ener-0246-gemini_1796240677635`) | **Working (`HTTP 200`)** | **No** — routes to `root_agent` (`file_and_coding_agent`, `docgen_agent`, `imagen_agent`, `videogen_agent`), *not* Co-Scientist | 100% automated CLI on Mac, Lux, and Linux via `gcloud` OAuth + native PDF upload (`:addContextFile`). Ideal for fast independent reviews and PDF/code verification. |
| **4. Direct Programmatic Co-Scientist API** | **Pending Admin Enablement** | Requires Google Cloud / ORNL project admin to enable & share a dedicated Co-Scientist `agentId` or REST/Reasoning Engine endpoint | Pre-wired in `tools/coscientist_reviewer/backends.py`; activating later requires only 1–2 env lines in `~/.env` with zero code changes. |

---

## 2. Verified Institutional API Diagnostics (Project `503261255890`)

Live read-only and ping checks conducted via `python3 -m tools.coscientist_reviewer probe-enterprise`:

1. **`--location global` (`https://discoveryengine.googleapis.com`):** Returned `HTTP 200` with **`0` engines** (confirming valid `gcloud` auth, but the Water4Energy app is not hosted in `global`).
2. **`--location us` (`https://us-discoveryengine.googleapis.com`):** Returned `HTTP 200` and discovered engine:
   - `ENGINE_ID`: **`wtr4ener-0246-gemini_1796240677635`** (`displayName: wtr4ener-0246-gemini`, `type: APP_TYPE_INTRANET`).
3. **Agent enumeration (`v1alpha/.../agents`):** Returned `HTTP 403` (`discoveryengine.agents.manage` denied — admin-only listing permission; does not block user `:streamAssist`).
4. **Live `:streamAssist` ping (`default_assistant`):** Returned `HTTP 200`. When queried directly, `root_agent` confirmed it delegates only to `imagen_agent`, `videogen_agent`, `docgen_agent`, and `file_and_coding_agent`, and **does not have access to "Co-Scientist" or "Deep Research"**.
5. **Native PDF upload support:** `GeminiEnterpriseBackend` automatically creates a Discovery Engine session and uploads the compiled PDF via `:addContextFile` + `fileIds` (falling back cleanly to inline extracted text if upload is restricted).

---

## 3. Assets Deployed for This Paper

- **Paper review config:** [`review_config.json`](review_config.json) (6 technical probe axes incl. 3-gauge USGS validation, hard non-overlap constraints with `HEADWATER-FM`, audit rules).
- **Latest deterministic pre-flight audit:** [`local_preflight_audit.json`](local_preflight_audit.json) (`0` errors, `0` warnings, `1` info on unused BibTeX entries).
- **Ready-to-paste Co-Scientist Web UI prompt:** [`pass1_research_goal_for_web_ui.txt`](pass1_research_goal_for_web_ui.txt).
- **Review playbook & triage archive:** [`../CO_SCIENTIST_REVIEW_PLAYBOOK.md`](../CO_SCIENTIST_REVIEW_PLAYBOOK.md) and [`README.md`](README.md).
- **Standalone CLI & cross-platform runbook:** [`../../../tools/coscientist_reviewer/SETUP_AND_TESTING.md`](../../../tools/coscientist_reviewer/SETUP_AND_TESTING.md) and [`../../../tools/coscientist_reviewer/AGENT_SPEC.md`](../../../tools/coscientist_reviewer/AGENT_SPEC.md).
- **Antigravity workspace skill:** [`../../../.agents/skills/coscientist-paper-review/SKILL.md`](../../../.agents/skills/coscientist-paper-review/SKILL.md).

---

## 4. End-to-End Verification Checklist (Mac, Lux, Other Linux Hosts)

Run from the repository root after pulling `feat/dali/climate-services-s2s2d-extract`:

```bash
# 1. Install minimal dependencies in a clean venv (Python >= 3.10)
python3 -m venv .venv-coscientist && source .venv-coscientist/bin/activate
pip install -r tools/coscientist_reviewer/requirements.txt

# 2. Authenticate gcloud (add --no-launch-browser on headless Lux login nodes)
gcloud auth login
gcloud auth application-default login

# 3. Run offline tests + local pre-flight audit + dry-run
CONFIG="odds_ladder_aies/climate_services_paper/co_scientist_review/review_config.json"
python3 -m unittest discover -s tools/coscientist_reviewer/tests -v
python3 -m tools.coscientist_reviewer doctor --config "$CONFIG"
python3 -m tools.coscientist_reviewer audit --config "$CONFIG"
python3 -m tools.coscientist_reviewer run --pass 1 --backend dry-run --config "$CONFIG"

# 4. Run live Gemini Enterprise ping (optional automated second-opinion backend)
python3 -m tools.coscientist_reviewer probe-enterprise \
  --project 503261255890 --location us \
  --engine-id wtr4ener-0246-gemini_1796240677635 --ping
```

---

## 5. Roadmap: Promoting to a Common Service Across Agentic Workflows

Because the exact same **Generate -> Reflect -> Elo Rank -> Evolve -> Meta-Review + Deterministic Audit** workflow applies across *Climate Services*, `HEADWATER-FM` (*Nature Computational Science*), DOE FOA proposals, and Lux experimental design, promote this capability in three lightweight stages rather than duplicating code per paper:

### Stage 1 — Installable Package & Shared Global Skill (Immediate Next Step)
- Add `pyproject.toml` to package `coscientist_reviewer` cleanly (`pip install -e .` on Mac, Lux, and Linux) with console script `coscientist-reviewer`.
- Register `.agents/skills/coscientist-paper-review` as a shared Antigravity plugin/skill (e.g., `~/.gemini/config/skills/` or a dedicated internal `water4energy-agent-tools` repo) so every paper and research repository inherits it automatically.

### Stage 2 — Common Agentic Service via Stdio MCP Server (Target Common Service)
- Wrap the core Python functions (`sync_paper_repo`, `audit_manuscript`, `probe_backend`, `run_review_pass`, `ingest_report`) in a thin **MCP server (`coscientist-mcp`)**.
- **Why MCP is the right common-service boundary:**
  - Any agentic framework (Antigravity, Google ADK, LangGraph, Lux CLI agents) invokes Co-Scientist review/audit operations via a standard tool schema with zero custom API glue.
  - Auth credentials stay safely per-user/per-host in `~/.env` (`chmod 600`) or `gcloud` ADC—no shared credential store to maintain.
  - When a direct programmatic Co-Scientist `agentId` or DOE Genesis endpoint becomes available, updating one backend adapter automatically upgrades every downstream agent.

### Stage 3 — Hosted Team / CI Service (Only When Multi-User / CI Scale Requires It)
- Wrap the same Python core in an authenticated internal **FastAPI / Cloud Run / Vertex Agent Engine** endpoint behind institutional SSO/IAM with async job queues and Cloud Logging telemetry (run duration, token attribution) so co-authors or GitHub Actions can trigger automated PR manuscript audits without local `gcloud` setup.
