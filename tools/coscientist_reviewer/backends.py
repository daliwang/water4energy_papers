"""Pluggable Co-Scientist execution backends (Hosted APIs + Local Multi-Agent + Dry-Run)."""

from __future__ import annotations

import base64
import json
import math
import os
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import google.auth
import requests
from google import genai
from google.auth.transport.requests import Request as GoogleAuthRequest

from .config import BackendName, ReviewConfig
from .manuscript import ManuscriptBundle


@dataclass
class BackendResult:
    backend_name: str
    markdown_report: str
    raw_metadata: dict[str, Any] = field(default_factory=dict)
    traces: dict[str, Any] = field(default_factory=dict)


class CoScientistBackend(Protocol):
    name: str

    def run(
        self,
        research_goal: str,
        bundle: ManuscriptBundle,
        pass_num: int,
    ) -> BackendResult:
        ...


def update_elo(
    rating_a: float,
    rating_b: float,
    score_a: float,
    k_factor: float = 32.0,
) -> tuple[float, float]:
    """Standard Elo update where score_a is 1.0 (A wins), 0.5 (draw), or 0.0 (B wins)."""
    expected_a = 1.0 / (1.0 + math.pow(10.0, (rating_b - rating_a) / 400.0))
    expected_b = 1.0 - expected_a
    new_a = rating_a + k_factor * (score_a - expected_a)
    new_b = rating_b + k_factor * ((1.0 - score_a) - expected_b)
    return round(new_a, 2), round(new_b, 2)


def _google_adc_token() -> str:
    """Obtain a Google Cloud OAuth2 access token via ADC or gcloud CLI."""
    try:
        creds, _ = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        if not creds.valid or creds.expired:
            creds.refresh(GoogleAuthRequest())
        if creds.token:
            return str(creds.token)
    except Exception:
        pass

    proc = subprocess.run(
        ["gcloud", "auth", "print-access-token"],
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0 and proc.stdout.strip():
        return proc.stdout.strip()
    raise RuntimeError(
        "Failed to obtain Google Cloud access token. Run 'gcloud auth login' "
        "and 'gcloud auth application-default login' first."
    )


def discoveryengine_base_url(location: str) -> str:
    loc = location.strip().lower()
    if loc in {"", "global"}:
        return "https://discoveryengine.googleapis.com"
    return f"https://{loc}-discoveryengine.googleapis.com"


def parse_stream_assist_body(raw_text: str) -> Any:
    """Parse Discovery Engine streamAssist response (JSON array, single JSON object, or SSE/NDJSON)."""
    text = raw_text.strip()
    if not text:
        return []
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    chunks: list[Any] = []
    for line in text.splitlines():
        ln = line.strip()
        if not ln:
            continue
        if ln.startswith("data:"):
            ln = ln[len("data:") :].strip()
        if ln in {"[DONE]", ""}:
            continue
        try:
            chunks.append(json.loads(ln))
        except json.JSONDecodeError:
            continue
    return chunks if chunks else {"raw_text": text}


def extract_stream_assist_text(data: Any) -> str:
    """Extract assistant reply text from a Discovery Engine streamAssist JSON response."""
    chunks = data if isinstance(data, list) else [data]
    parts: list[str] = []
    for chunk in chunks:
        if not isinstance(chunk, dict):
            continue
        answer = chunk.get("answer")
        if not isinstance(answer, dict):
            continue
        for reply in answer.get("replies", []) or []:
            if not isinstance(reply, dict):
                continue
            gc = reply.get("groundedContent") or {}
            content = gc.get("content") or reply.get("content") or {}
            text = content.get("text")
            if isinstance(text, str) and text and not content.get("thought"):
                parts.append(text)
    return "".join(parts).strip()


def ping_gemini_enterprise(
    project: str,
    location: str,
    engine_id: str,
    agent_id: str | None = None,
    query_text: str = "Reply with OK and briefly state your agent name and role in one sentence.",
) -> dict[str, Any]:
    """Send a minimal sanity-check query to Discovery Engine :streamAssist."""
    token = _google_adc_token()
    base = discoveryengine_base_url(location)
    url = (
        f"{base}/v1/projects/{project}/locations/{location}"
        f"/collections/default_collection/engines/{engine_id}"
        "/assistants/default_assistant:streamAssist"
    )
    payload: dict[str, Any] = {"query": {"text": query_text}}
    if agent_id:
        payload["agentsSpec"] = {"agentSpecs": [{"agentId": agent_id}]}

    resp = requests.post(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-Goog-User-Project": project,
        },
        json=payload,
        timeout=120,
    )
    parsed = parse_stream_assist_body(resp.text)
    return {
        "url": url,
        "http_status": resp.status_code,
        "reply_text": extract_stream_assist_text(parsed) if resp.status_code == 200 else "",
        "raw_preview": resp.text[:800],
    }


def probe_gemini_enterprise(
    project: str,
    location: str = "us",
    engine_id: str | None = None,
) -> dict[str, Any]:
    """Check documented Discovery Engine read-only APIs for Gemini Enterprise engines & agents."""
    token = _google_adc_token()
    base = discoveryengine_base_url(location)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "X-Goog-User-Project": project,
    }
    report: dict[str, Any] = {
        "project": project,
        "location": location,
        "base_url": base,
        "engines": [],
        "agents_by_engine": {},
        "errors": [],
    }

    engines_to_check: list[str] = [engine_id] if engine_id else []
    if not engine_id:
        eng_url = (
            f"{base}/v1/projects/{project}/locations/{location}"
            "/collections/default_collection/engines"
        )
        r = requests.get(eng_url, headers=headers, timeout=30)
        if r.status_code == 200:
            payload = r.json()
            for eng in payload.get("engines", []) or []:
                name = str(eng.get("name", ""))
                eid = name.rsplit("/", 1)[-1] if "/" in name else name
                report["engines"].append(
                    {
                        "engine_id": eid,
                        "display_name": eng.get("displayName", ""),
                        "solution_type": eng.get("solutionType", ""),
                        "app_type": eng.get("appType", ""),
                    }
                )
                if eid:
                    engines_to_check.append(eid)
        else:
            report["errors"].append(
                {
                    "step": "list_engines",
                    "http_status": r.status_code,
                    "detail": r.text[:500],
                }
            )

    for eid in engines_to_check:
        ag_url = (
            f"{base}/v1alpha/projects/{project}/locations/{location}"
            f"/collections/default_collection/engines/{eid}"
            "/assistants/default_assistant/agents"
        )
        ra = requests.get(ag_url, headers=headers, timeout=30)
        if ra.status_code == 200:
            agents_raw = ra.json().get("agents", []) or []
            report["agents_by_engine"][eid] = [
                {
                    "agent_id": str(a.get("name", "")).rsplit("/", 1)[-1],
                    "display_name": a.get("displayName", ""),
                    "state": a.get("state", ""),
                    "description": str(a.get("description", ""))[:160],
                }
                for a in agents_raw
            ]
        else:
            report["errors"].append(
                {
                    "step": f"list_agents:{eid}",
                    "http_status": ra.status_code,
                    "detail": ra.text[:500],
                }
            )

    return report


class GeminiEnterpriseBackend:
    """Official Google Cloud Discovery Engine streamAssist backend for Gemini Enterprise.

    Tries to create a session and attach the compiled manuscript PDF natively via
    `:addContextFile` (preserving rendered figures & tables and avoiding query-size
    limits), falling back cleanly to inline extracted text if session/file upload
    is unavailable on the tenant.
    """

    name = "gemini-enterprise"

    def __init__(self, cfg: ReviewConfig) -> None:
        self.cfg = cfg

    def _try_upload_pdf_context(
        self,
        base: str,
        project: str,
        location: str,
        engine_id: str,
        headers: dict[str, str],
        pdf_path: Path,
    ) -> tuple[str | None, str | None, dict[str, Any]]:
        """Create a Discovery Engine session and upload PDF via :addContextFile."""
        meta: dict[str, Any] = {}
        try:
            sess_url = (
                f"{base}/v1alpha/projects/{project}/locations/{location}"
                f"/collections/default_collection/engines/{engine_id}/sessions"
            )
            s_resp = requests.post(sess_url, headers=headers, json={}, timeout=60)
            if s_resp.status_code != 200:
                meta["session_error"] = f"HTTP {s_resp.status_code}: {s_resp.text[:300]}"
                return None, None, meta
            sess_name = str(s_resp.json().get("name", "")).strip()
            if not sess_name:
                meta["session_error"] = f"Missing session name in response: {s_resp.text[:200]}"
                return None, None, meta

            b64_pdf = base64.b64encode(pdf_path.read_bytes()).decode("ascii")
            upload_url = f"{base}/v1alpha/{sess_name}:addContextFile"
            u_resp = requests.post(
                upload_url,
                headers=headers,
                json={
                    "name": sess_name,
                    "fileName": pdf_path.name,
                    "mimeType": "application/pdf",
                    "fileContents": b64_pdf,
                },
                timeout=180,
            )
            if u_resp.status_code != 200:
                meta["upload_error"] = f"HTTP {u_resp.status_code}: {u_resp.text[:300]}"
                return None, None, meta

            u_data = u_resp.json()
            file_id = str(u_data.get("fileId", "")).strip()
            final_sess = str(u_data.get("session") or sess_name).strip()
            meta["upload_token_count"] = u_data.get("tokenCount")
            if not file_id:
                meta["upload_error"] = f"Missing fileId in response: {u_resp.text[:200]}"
                return None, None, meta
            return final_sess, file_id, meta
        except Exception as exc:
            meta["upload_exception"] = str(exc)
            return None, None, meta

    def run(
        self,
        research_goal: str,
        bundle: ManuscriptBundle,
        pass_num: int,
    ) -> BackendResult:
        project = os.environ.get(self.cfg.backend.enterprise_project_env, "").strip()
        location = (
            os.environ.get(self.cfg.backend.enterprise_location_env, "").strip()
            or self.cfg.backend.enterprise_default_location
        )
        engine_id = os.environ.get(self.cfg.backend.enterprise_engine_env, "").strip()
        agent_id = os.environ.get(self.cfg.backend.enterprise_agent_env, "").strip()

        if not project or not engine_id:
            raise RuntimeError(
                f"Set {self.cfg.backend.enterprise_project_env} and "
                f"{self.cfg.backend.enterprise_engine_env} (run 'probe-enterprise' first)."
            )

        token = _google_adc_token()
        base = discoveryengine_base_url(location)
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "X-Goog-User-Project": project,
        }
        url = (
            f"{base}/v1/projects/{project}/locations/{location}"
            f"/collections/default_collection/engines/{engine_id}"
            "/assistants/default_assistant:streamAssist"
        )

        session_name, file_id, upload_meta = self._try_upload_pdf_context(
            base=base,
            project=project,
            location=location,
            engine_id=engine_id,
            headers=headers,
            pdf_path=Path(bundle.pdf_path),
        )

        if session_name and file_id:
            payload: dict[str, Any] = {
                "session": session_name,
                "query": {"text": research_goal},
                "fileIds": [file_id],
            }
            attachment_mode = "native_pdf_context_file"
        else:
            full_query = (
                f"{research_goal}\n\n"
                "================ FULL MANUSCRIPT TEXT ================\n"
                f"{bundle.pdf_text}\n"
            )
            payload = {"query": {"text": full_query}}
            attachment_mode = "inline_extracted_text"

        if agent_id:
            payload["agentsSpec"] = {"agentSpecs": [{"agentId": agent_id}]}

        resp = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=self.cfg.backend.timeout_seconds,
        )
        resp.raise_for_status()
        data = parse_stream_assist_body(resp.text)
        md = extract_stream_assist_text(data) or _extract_text_from_json_response(data)
        return BackendResult(
            backend_name=self.name,
            markdown_report=md,
            raw_metadata={
                "project": project,
                "location": location,
                "engine_id": engine_id,
                "agent_id": agent_id or "(default_assistant)",
                "attachment_mode": attachment_mode,
                "session": session_name,
                "file_id": file_id,
                "upload_meta": upload_meta,
                "url": url,
            },
            traces={"raw_response": data},
        )


def _make_genai_client(cfg: ReviewConfig) -> genai.Client:
    if cfg.backend.use_vertexai or (
        os.environ.get(cfg.backend.gcp_project_env)
        and not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    ):
        project = os.environ.get(cfg.backend.gcp_project_env)
        if not project:
            raise RuntimeError(
                f"Vertex AI mode requested but {cfg.backend.gcp_project_env} is not set."
            )
        return genai.Client(
            vertexai=True,
            project=project,
            location=cfg.backend.gcp_location,
        )

    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError(
            "Neither GEMINI_API_KEY/GOOGLE_API_KEY nor GOOGLE_CLOUD_PROJECT is configured."
        )
    return genai.Client(api_key=api_key)


class DryRunBackend:
    """Offline dry-run backend that packages prompt + context without external calls."""

    name = "dry-run"

    def run(
        self,
        research_goal: str,
        bundle: ManuscriptBundle,
        pass_num: int,
    ) -> BackendResult:
        md = (
            f"# [DRY-RUN] Co-Scientist Pass {pass_num} Request Preview\n\n"
            f"- **Manuscript:** `{bundle.pdf_path}` ({bundle.pdf_pages} pages, "
            f"`{len(bundle.pdf_text):,}` extracted chars)\n"
            f"- **SHA256:** `{bundle.pdf_sha256[:16]}`\n"
            f"- **Target Journal:** *{bundle.target_journal}*\n\n"
            "No external API call was made. You can either configure a hosted Co-Scientist "
            "backend (`--backend genai-interactions | vertex-reasoning-engine | http-rest | "
            "local-multiagent`) or paste the Research Goal below directly into the "
            "Co-Scientist Workbench UI.\n\n"
            "---\n\n"
            "## Research Goal Payload\n\n"
            f"```text\n{research_goal.strip()}\n```\n"
        )
        return BackendResult(
            backend_name=self.name,
            markdown_report=md,
            raw_metadata={"dry_run": True, "pass_num": pass_num},
        )


class GenAIInteractionsBackend:
    """Hosted agent backend using google-genai client.interactions (async background run)."""

    name = "genai-interactions"

    def __init__(self, cfg: ReviewConfig) -> None:
        self.cfg = cfg

    def run(
        self,
        research_goal: str,
        bundle: ManuscriptBundle,
        pass_num: int,
    ) -> BackendResult:
        agent_id = (
            os.environ.get(self.cfg.backend.genai_agent_env)
            or self.cfg.backend.genai_default_agent
        )
        if not agent_id:
            raise RuntimeError(
                f"Set {self.cfg.backend.genai_agent_env} to your hosted Co-Scientist "
                "or Deep Research agent identifier before using 'genai-interactions'."
            )

        client = _make_genai_client(self.cfg)
        full_input = (
            f"{research_goal}\n\n"
            "================ FULL MANUSCRIPT TEXT ================\n"
            f"{bundle.pdf_text}\n"
        )

        interaction = client.interactions.create(
            agent=agent_id,
            input=full_input,
            background=True,
        )
        inter_id = getattr(interaction, "id", None)
        if not inter_id:
            raise RuntimeError(f"Interaction create returned no id: {interaction!r}")

        deadline = time.monotonic() + self.cfg.backend.timeout_seconds
        terminal = {"completed", "failed", "cancelled", "incomplete"}
        cur = interaction
        while str(getattr(cur, "status", "")).lower() not in terminal:
            if time.monotonic() > deadline:
                raise TimeoutError(
                    f"Co-Scientist interaction {inter_id} exceeded "
                    f"{self.cfg.backend.timeout_seconds}s timeout."
                )
            time.sleep(self.cfg.backend.poll_interval_seconds)
            cur = client.interactions.get(id=inter_id)

        status = str(getattr(cur, "status", "unknown"))
        if status.lower() != "completed":
            errors = getattr(cur, "errors", None)
            raise RuntimeError(
                f"Interaction {inter_id} ended with status='{status}', errors={errors!r}"
            )

        output_text = getattr(cur, "output_text", None) or ""
        if not output_text:
            output_text = json.dumps(
                cur.model_dump() if hasattr(cur, "model_dump") else str(cur),
                indent=2,
                default=str,
            )

        usage = getattr(cur, "usage", None)
        steps = getattr(cur, "steps", None)
        return BackendResult(
            backend_name=self.name,
            markdown_report=output_text,
            raw_metadata={
                "interaction_id": inter_id,
                "agent": agent_id,
                "status": status,
                "usage": usage.model_dump() if hasattr(usage, "model_dump") else str(usage),
            },
            traces={
                "steps": [
                    s.model_dump() if hasattr(s, "model_dump") else str(s)
                    for s in (steps or [])
                ]
            },
        )


class VertexReasoningEngineBackend:
    """Hosted Vertex AI Reasoning / Agent Engine backend via authenticated REST."""

    name = "vertex-reasoning-engine"

    def __init__(self, cfg: ReviewConfig) -> None:
        self.cfg = cfg

    def run(
        self,
        research_goal: str,
        bundle: ManuscriptBundle,
        pass_num: int,
    ) -> BackendResult:
        resource = os.environ.get(self.cfg.backend.vertex_engine_env, "").strip()
        if not resource:
            raise RuntimeError(
                f"Set {self.cfg.backend.vertex_engine_env} to "
                "'projects/<PROJECT>/locations/<LOC>/reasoningEngines/<ID>'."
            )

        parts = resource.split("/")
        location = self.cfg.backend.gcp_location
        if "locations" in parts:
            loc_idx = parts.index("locations") + 1
            if loc_idx < len(parts):
                location = parts[loc_idx]

        token = _google_adc_token()
        url = f"https://{location}-aiplatform.googleapis.com/v1/{resource}:query"
        prompt_text = (
            f"{research_goal}\n\n"
            "================ FULL MANUSCRIPT TEXT ================\n"
            f"{bundle.pdf_text}\n"
        )
        payload = {
            "input": {
                "research_goal": research_goal,
                "message": prompt_text,
                "paper_id": bundle.paper_id,
                "pass_num": pass_num,
            }
        }
        resp = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=self.cfg.backend.timeout_seconds,
        )
        resp.raise_for_status()
        data = resp.json()
        md = _extract_text_from_json_response(data)
        return BackendResult(
            backend_name=self.name,
            markdown_report=md,
            raw_metadata={"resource": resource, "url": url, "http_status": resp.status_code},
            traces={"raw_response": data},
        )


class HttpRestBackend:
    """Generic hosted Co-Scientist REST adapter (Gemini Enterprise / DOE Genesis tenant)."""

    name = "http-rest"

    def __init__(self, cfg: ReviewConfig) -> None:
        self.cfg = cfg

    def _auth_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        mode = self.cfg.backend.rest_auth_mode
        api_key = os.environ.get(self.cfg.backend.rest_api_key_env)
        if mode == "bearer-key" or (mode == "auto" and api_key):
            if not api_key:
                raise RuntimeError(
                    f"REST auth mode requires {self.cfg.backend.rest_api_key_env}."
                )
            headers["Authorization"] = f"Bearer {api_key}"
        else:
            headers["Authorization"] = f"Bearer {_google_adc_token()}"
        return headers

    def run(
        self,
        research_goal: str,
        bundle: ManuscriptBundle,
        pass_num: int,
    ) -> BackendResult:
        endpoint = os.environ.get(self.cfg.backend.rest_endpoint_env, "").strip()
        if not endpoint:
            raise RuntimeError(
                f"Set {self.cfg.backend.rest_endpoint_env} to your hosted Co-Scientist REST URL."
            )

        headers = self._auth_headers()
        payload = {
            "research_goal": research_goal,
            "manuscript": {
                "paper_id": bundle.paper_id,
                "title": bundle.title,
                "target_journal": bundle.target_journal,
                "pdf_sha256": bundle.pdf_sha256,
                "pages": bundle.pdf_pages,
                "text": bundle.pdf_text,
            },
            "pass_num": pass_num,
        }
        resp = requests.post(endpoint, headers=headers, json=payload, timeout=120)
        resp.raise_for_status()
        data = resp.json()

        # Optional async polling if the hosted endpoint returns a job/operation handle
        poll_url = data.get("poll_url") or data.get("status_url")
        job_id = data.get("job_id") or data.get("run_id") or data.get("name")
        poll_template = os.environ.get(self.cfg.backend.rest_poll_endpoint_env, "").strip()
        if not poll_url and job_id and poll_template:
            poll_url = poll_template.format(job_id=job_id, run_id=job_id, name=job_id)

        if poll_url and str(data.get("status", "")).lower() not in {"completed", "done", "succeeded"}:
            deadline = time.monotonic() + self.cfg.backend.timeout_seconds
            while True:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"Co-Scientist REST job timed out at {poll_url}")
                time.sleep(self.cfg.backend.poll_interval_seconds)
                poll_resp = requests.get(poll_url, headers=headers, timeout=60)
                poll_resp.raise_for_status()
                data = poll_resp.json()
                st = str(data.get("status", "")).lower()
                if st in {"completed", "done", "succeeded"} or data.get("done") is True:
                    break
                if st in {"failed", "error", "cancelled"}:
                    raise RuntimeError(f"Hosted Co-Scientist run failed: {data}")

        md = _extract_text_from_json_response(data)
        return BackendResult(
            backend_name=self.name,
            markdown_report=md,
            raw_metadata={"endpoint": endpoint, "job_id": job_id},
            traces={"raw_response": data},
        )


class LocalMultiAgentBackend:
    """Co-Scientist-style multi-agent review loop over google-genai.

    Implements the 4 canonical Co-Scientist phases:
      1. Generation (fan-out across probe axes)
      2. Adversarial Reflection (verify grounding against manuscript text)
      3. Elo Pairwise Ranking Tournament (Swiss-style comparisons + Elo ratings)
      4. Evolution & Meta-Review synthesis
    """

    name = "local-multiagent"

    def __init__(self, cfg: ReviewConfig) -> None:
        self.cfg = cfg

    def _call_json(self, client: genai.Client, prompt: str) -> Any:
        resp = client.models.generate_content(
            model=self.cfg.backend.local_model,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        text = (resp.text or "").strip()
        return json.loads(text)

    def _call_text(self, client: genai.Client, prompt: str) -> str:
        resp = client.models.generate_content(
            model=self.cfg.backend.local_model,
            contents=prompt,
        )
        return (resp.text or "").strip()

    def run(
        self,
        research_goal: str,
        bundle: ManuscriptBundle,
        pass_num: int,
    ) -> BackendResult:
        client = _make_genai_client(self.cfg)
        manuscript_excerpt = bundle.pdf_text[:95_000]
        constraints_txt = "\n".join(f"- {c}" for c in self.cfg.hard_constraints)

        # For Pass 2 / Pass 3, run a focused 2-stage Generate/Reflect -> Meta-Review
        if pass_num != 1:
            draft = self._call_text(
                client,
                f"{research_goal}\n\n=== MANUSCRIPT ===\n{manuscript_excerpt}",
            )
            refined = self._call_text(
                client,
                "You are the Co-Scientist Meta-Review & Evolution Agent. Stress-test the draft "
                "revision/re-review plan below against the hard constraints and manuscript text, "
                "tightening vague suggestions into exact, verifiable actions.\n\n"
                f"Hard constraints:\n{constraints_txt}\n\n"
                f"Draft plan:\n{draft}\n\n=== MANUSCRIPT EXCERPT ===\n{manuscript_excerpt[:40000]}",
            )
            return BackendResult(
                backend_name=self.name,
                markdown_report=refined,
                raw_metadata={"model": self.cfg.backend.local_model, "pass_num": pass_num},
                traces={"draft": draft},
            )

        # Pass 1: Full 4-stage Co-Scientist loop
        axes = self.cfg.probe_axes or [
            "Experimental design and statistical validity",
            "Benchmark fairness and baseline calibration",
            "Physical interpretability and claim calibration",
            "Operational decision utility and literature positioning",
        ]

        # Stage 1: Generation across probe axes
        raw_candidates: list[dict[str, Any]] = []
        for axis_idx, axis in enumerate(axes, start=1):
            gen_prompt = (
                "You are a Co-Scientist Generation Agent acting as a senior reviewer for "
                f"*{bundle.target_journal}*. Focus strictly on this technical axis:\n"
                f"AXIS: {axis}\n\n"
                f"Hard constraints (NEVER violate):\n{constraints_txt}\n\n"
                "Generate 2 to 3 sharp, concrete, verifiable critiques grounded in exact "
                "sections, tables, or figures of the manuscript. Return a JSON list of objects "
                "with keys: title, severity (Fatal|Major|Moderate), classification, location, "
                "critique, decisive_evidence.\n\n"
                f"=== MANUSCRIPT ===\n{manuscript_excerpt}"
            )
            items = self._call_json(client, gen_prompt)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict):
                        item["axis"] = f"Axis {axis_idx}"
                        raw_candidates.append(item)

        # Stage 2: Adversarial Reflection (filter ungrounded/out-of-scope critiques)
        reflect_prompt = (
            "You are the Co-Scientist Reflection Agent. Audit every candidate critique below "
            "against the manuscript text and hard constraints. Reject false alarms, "
            "duplicates, or anything violating the hard constraints; sharpen the surviving "
            "critiques into at most 12 distinct, high-signal critiques. Return a JSON list of "
            "objects with keys: id (C1..Ck), title, severity, classification, location, "
            "critique, decisive_evidence, reflection_note.\n\n"
            f"Hard constraints:\n{constraints_txt}\n\n"
            f"Candidate critiques:\n{json.dumps(raw_candidates, indent=2)}\n\n"
            f"=== MANUSCRIPT ===\n{manuscript_excerpt[:60000]}"
        )
        reflected: list[dict[str, Any]] = self._call_json(client, reflect_prompt)
        if not isinstance(reflected, list):
            reflected = raw_candidates[:10]

        # Stage 3: Elo Pairwise Ranking Tournament (2 Swiss-style rounds)
        ratings: dict[str, float] = {}
        for i, item in enumerate(reflected, start=1):
            cid = str(item.get("id") or f"C{i}")
            item["id"] = cid
            ratings[cid] = 1500.0

        debates: list[dict[str, Any]] = []
        for round_idx in range(2):
            ordered = sorted(reflected, key=lambda x: ratings[x["id"]], reverse=True)
            for idx in range(0, len(ordered) - 1, 2):
                a, b = ordered[idx], ordered[idx + 1]
                judge_prompt = (
                    f"You are the Co-Scientist Ranking Agent for *{bundle.target_journal}* "
                    "(pairwise scientific tournament). Compare Critique A vs Critique B on: "
                    "(1) severity to core conclusions, (2) likelihood a senior reviewer raises it, "
                    "(3) concrete verifiability. Return JSON: "
                    '{"winner": "A" | "B" | "TIE", "rationale": "1-2 sentences"}.\n\n'
                    f"Critique A:\n{json.dumps(a, indent=2)}\n\n"
                    f"Critique B:\n{json.dumps(b, indent=2)}"
                )
                verdict = self._call_json(client, judge_prompt)
                winner = str(verdict.get("winner", "TIE")).upper()
                score_a = 1.0 if winner == "A" else (0.0 if winner == "B" else 0.5)
                ra, rb = update_elo(ratings[a["id"]], ratings[b["id"]], score_a)
                ratings[a["id"]], ratings[b["id"]] = ra, rb
                debates.append(
                    {
                        "round": round_idx + 1,
                        "a": a["id"],
                        "b": b["id"],
                        "winner": winner,
                        "rationale": verdict.get("rationale", ""),
                        "elo_after": {a["id"]: ra, b["id"]: rb},
                    }
                )

        ranked = sorted(reflected, key=lambda x: ratings[x["id"]], reverse=True)
        for item in ranked:
            item["elo"] = ratings[item["id"]]

        # Stage 4: Evolution & Meta-Review Synthesis
        meta_prompt = (
            "You are the Co-Scientist Evolution & Meta-Review Agent. Using the Elo-ranked "
            "critiques and pairwise debate traces below, synthesize the final Pass 1 peer-review "
            "report strictly matching the Required Output Format in the Research Goal (including "
            "the final fenced ```json triage block).\n\n"
            f"=== RESEARCH GOAL ===\n{research_goal}\n\n"
            f"=== ELO-RANKED CRITIQUES ===\n{json.dumps(ranked[:10], indent=2)}\n\n"
            f"=== TOURNAMENT DEBATES ===\n{json.dumps(debates, indent=2)}\n"
        )
        final_md = self._call_text(client, meta_prompt)

        return BackendResult(
            backend_name=self.name,
            markdown_report=final_md,
            raw_metadata={
                "model": self.cfg.backend.local_model,
                "candidates_generated": len(raw_candidates),
                "candidates_after_reflection": len(reflected),
                "tournament_matches": len(debates),
            },
            traces={
                "ranked_critiques": ranked,
                "debates": debates,
            },
        )


def _extract_text_from_json_response(data: Any) -> str:
    if isinstance(data, str):
        return data
    if isinstance(data, dict):
        for key in ("markdown_report", "output_text", "report", "meta_review", "output", "response", "text"):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                return val
            if isinstance(val, dict):
                nested = _extract_text_from_json_response(val)
                if nested:
                    return nested
    return json.dumps(data, indent=2, default=str)


def resolve_backend(cfg: ReviewConfig, override: BackendName | None = None) -> CoScientistBackend:
    choice: BackendName = override or cfg.backend.preferred
    if choice == "dry-run":
        return DryRunBackend()
    if choice == "gemini-enterprise":
        return GeminiEnterpriseBackend(cfg)
    if choice == "genai-interactions":
        return GenAIInteractionsBackend(cfg)
    if choice == "vertex-reasoning-engine":
        return VertexReasoningEngineBackend(cfg)
    if choice == "http-rest":
        return HttpRestBackend(cfg)
    if choice == "local-multiagent":
        return LocalMultiAgentBackend(cfg)

    # Auto-detection priority: hosted Co-Scientist APIs first, then local multi-agent, then dry-run
    if (
        os.environ.get(cfg.backend.enterprise_project_env)
        and os.environ.get(cfg.backend.enterprise_engine_env)
    ):
        return GeminiEnterpriseBackend(cfg)
    if os.environ.get(cfg.backend.rest_endpoint_env):
        return HttpRestBackend(cfg)
    if os.environ.get(cfg.backend.vertex_engine_env):
        return VertexReasoningEngineBackend(cfg)
    if os.environ.get(cfg.backend.genai_agent_env) or cfg.backend.genai_default_agent:
        return GenAIInteractionsBackend(cfg)
    if (
        os.environ.get("GEMINI_API_KEY")
        or os.environ.get("GOOGLE_API_KEY")
        or os.environ.get(cfg.backend.gcp_project_env)
    ):
        return LocalMultiAgentBackend(cfg)
    return DryRunBackend()
