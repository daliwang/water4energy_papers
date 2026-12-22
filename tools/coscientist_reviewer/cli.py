"""CLI entrypoint for the Co-Scientist Paper Review Agent."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .auditor import (
    append_review_history,
    extract_triage_json_from_markdown,
    run_local_audit,
    write_triage_files,
)
from .backends import ping_gemini_enterprise, probe_gemini_enterprise, resolve_backend
from .config import BackendName, credential_presence_report, load_review_config
from .git_sync import get_git_state, pull_latest_paper
from .manuscript import build_manuscript_bundle
from .prompts import (
    build_pass1_research_goal,
    build_pass2_research_goal,
    build_pass3_research_goal,
)


def cmd_doctor(args: argparse.Namespace) -> int:
    cfg, cfg_dir, repo_root = load_review_config(args.config)
    cur_branch, head, dirty = get_git_state(repo_root)
    creds = credential_presence_report(cfg)
    resolved = resolve_backend(cfg, override=args.backend)

    pdf_path = cfg.resolve_path(cfg.manuscript.pdf_path, cfg_dir)
    tex_path = cfg.resolve_path(cfg.manuscript.tex_path, cfg_dir) if cfg.manuscript.tex_path else None
    bib_path = cfg.resolve_path(cfg.manuscript.bib_path, cfg_dir) if cfg.manuscript.bib_path else None

    print("=== Co-Scientist Paper Review Agent: Doctor ===")
    print(f"Paper ID       : {cfg.paper_id}")
    print(f"Target Journal : {cfg.target_journal}")
    print(f"Repo Root      : {repo_root}")
    print(f"Git Branch     : {cur_branch} (HEAD {head}; expected {cfg.git.remote}/{cfg.git.branch})")
    print(f"Dirty Tracked  : {len(dirty)}")
    print(f"PDF Exists     : {pdf_path.is_file()} ({pdf_path})")
    if tex_path:
        print(f"TeX Exists     : {tex_path.is_file()} ({tex_path})")
    if bib_path:
        print(f"Bib Exists     : {bib_path.is_file()} ({bib_path})")
    print("\nCredential / Endpoint Presence (values never printed):")
    for k, present in creds.items():
        print(f"  - {k:30s}: {'SET' if present else 'missing'}")
    print(f"\nAuto-Resolved Backend: {resolved.name}")
    if resolved.name == "dry-run":
        print(
            "\nTo enable live hosted Co-Scientist runs, set ONE of the following in ~/.env:\n"
            "  1) Gemini Enterprise API  : run 'probe-enterprise --project <NUM> --location us'\n"
            "                              then set GEMINI_ENTERPRISE_PROJECT, GEMINI_ENTERPRISE_ENGINE_ID, GEMINI_ENTERPRISE_AGENT_ID\n"
            "  2) Hosted REST endpoint   : COSCIENTIST_ENDPOINT (+ COSCIENTIST_API_KEY or gcloud ADC)\n"
            "  3) Vertex Reasoning Engine: VERTEX_REASONING_ENGINE (+ gcloud ADC)\n"
            "  4) GenAI Interactions API : COSCIENTIST_AGENT_ID (+ GEMINI_API_KEY or GOOGLE_CLOUD_PROJECT)\n"
            "  5) Local Multi-Agent loop : GEMINI_API_KEY or GOOGLE_CLOUD_PROJECT"
        )
    return 0


def cmd_probe_enterprise(args: argparse.Namespace) -> int:
    """Check whether Gemini Enterprise Discovery Engine API lists engines/agents for this project."""
    if args.ping:
        if not args.engine_id:
            print("[ping] Pass --engine-id <ENGINE_ID> (and optionally --agent-id <AGENT_ID>) with --ping.")
            return 1
        ping_loc = "us" if args.location == "auto" else args.location
        print(
            f"=== Sending :streamAssist Ping (project={args.project}, location={ping_loc}, "
            f"engine={args.engine_id}, agent={args.agent_id or 'default_assistant'}) ==="
        )
        try:
            p = ping_gemini_enterprise(
                project=args.project,
                location=ping_loc,
                engine_id=args.engine_id,
                agent_id=args.agent_id,
                query_text=(
                    args.query
                    or "Reply with OK and briefly state your agent name and role in one sentence."
                ),
            )
        except Exception as exc:
            print(f"[ping] ERROR: {exc}")
            return 1
        print(f"HTTP {p['http_status']} ({p['url']})")
        if p["reply_text"]:
            print(f"Reply: {p['reply_text']}")
        else:
            print(f"Raw preview: {p['raw_preview']}")
        return 0 if p["http_status"] == 200 else 1

    locations = [args.location] if args.location != "auto" else ["us", "global"]
    any_engines = False
    any_agents = False

    print(f"=== Probing Gemini Enterprise API (project={args.project}) ===")
    for loc in locations:
        try:
            res = probe_gemini_enterprise(
                project=args.project,
                location=loc,
                engine_id=args.engine_id,
            )
        except Exception as exc:
            print(f"[{loc}] ERROR: {exc}")
            return 1

        print(f"\n--- Location: {loc} ({res['base_url']}) ---")
        if res["engines"]:
            any_engines = True
            print("Engines found:")
            for e in res["engines"]:
                print(
                    f"  - ENGINE_ID={e['engine_id']} | name='{e['display_name']}' "
                    f"| type={e['app_type'] or e['solution_type']}"
                )
        for eid, ags in res["agents_by_engine"].items():
            if ags:
                any_agents = True
                print(f"Registered agents in engine '{eid}':")
                for a in ags:
                    print(
                        f"  - AGENT_ID={a['agent_id']} | name='{a['display_name']}' "
                        f"| state={a['state']}"
                    )
            else:
                print(f"Engine '{eid}': 0 registered streamAssist agents returned.")
        for err in res["errors"]:
            print(f"  [API {err['http_status']}] {err['step']}: {err['detail']}")

    print("\n=== Feasibility Verdict ===")
    if any_agents:
        print(
            "API ACCESS FEASIBLE! Check if your Co-Scientist agent appears in the AGENT_ID list above.\n"
            "If yes, add GEMINI_ENTERPRISE_PROJECT, GEMINI_ENTERPRISE_LOCATION, "
            "GEMINI_ENTERPRISE_ENGINE_ID, and GEMINI_ENTERPRISE_AGENT_ID to ~/.env."
        )
    elif any_engines:
        print(
            "You can reach Gemini Enterprise engines via API, but no registered Co-Scientist "
            "agentId was returned by v1alpha/.../agents. Co-Scientist on science.cloud.google "
            "may currently be Web-UI-only in this tenant (use '--backend dry-run' + 'ingest' "
            "for Web UI handoff, or run the Antigravity multi-agent workflow)."
        )
    else:
        print(
            "Direct Discovery Engine API access is blocked or no engines were listed (common when "
            "institutional SSO grants Web App access on science.cloud.google without GCP IAM API "
            "roles). Recommended path: run '--backend dry-run' to build the Research Goal, run it "
            "in the science.cloud.google Web UI, save the output, and run 'ingest'—or use the "
            "Antigravity multi-agent workflow directly."
        )
    return 0


def cmd_ingest(args: argparse.Namespace) -> int:
    """Ingest a Co-Scientist Web UI exported report into co_scientist_review/ and update triage."""
    cfg, cfg_dir, _ = load_review_config(args.config)
    out_dir = cfg.resolve_path(cfg.output_dir, cfg_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    src = Path(args.file).expanduser().resolve()
    if not src.is_file():
        print(f"Input file not found: {src}", file=sys.stderr)
        return 1

    text = src.read_text(encoding="utf-8")
    target_map = {1: "pass1_critique.md", 2: "pass2_revision_plan.md", 3: "pass3_rereview.md"}
    canonical = out_dir / target_map[args.pass_num]
    if src != canonical:
        canonical.write_text(text.rstrip() + "\n", encoding="utf-8")
    print(f"[ingest] Saved Pass {args.pass_num} report -> {canonical}")

    if args.pass_num == 1:
        items = extract_triage_json_from_markdown(text)
        if items:
            tj, readme = write_triage_files(out_dir, items)
            print(f"[ingest] Parsed {len(items)} structured critiques -> {tj} & {readme}")
        else:
            print(
                "[ingest] No fenced ```json triage block found in report; "
                "you can still ask Antigravity to parse pass1_critique.md into triage.json."
            )
    append_review_history(
        out_dir,
        event=f"ingest-pass{args.pass_num}",
        details=f"Imported from {src.name}",
        files_written=[canonical.name] + (["triage.json", "README.md"] if args.pass_num == 1 else []),
    )
    return 0


def cmd_pull(args: argparse.Namespace) -> int:
    cfg, _, repo_root = load_review_config(args.config)
    res = pull_latest_paper(
        repo_root=repo_root,
        remote=cfg.git.remote,
        branch=args.branch or cfg.git.branch,
        allow_dirty=args.allow_dirty,
    )
    print(res.message)
    if res.incoming_commits:
        print("Incoming commits:")
        for c in res.incoming_commits:
            print(f"  - {c}")
    if "failed:" in res.message.lower():
        return 1
    return 0 if (res.pulled or not res.incoming_commits) else 1


def cmd_audit(args: argparse.Namespace) -> int:
    cfg, cfg_dir, _ = load_review_config(args.config)
    bundle = build_manuscript_bundle(cfg, cfg_dir)
    report = run_local_audit(cfg, bundle)
    out_dir = cfg.resolve_path(cfg.output_dir, cfg_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    audit_path = out_dir / "local_preflight_audit.json"
    audit_path.write_text(json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8")

    data = report.to_dict()
    print(f"=== Local Pre-Flight Audit ({cfg.paper_id}) ===")
    print(f"PDF: {bundle.pdf_pages} pages, {len(bundle.pdf_text):,} chars (sha256={bundle.pdf_sha256[:12]})")
    print(f"Counts: {data['issue_counts']}")
    for issue in report.issues:
        loc = f" [{issue.location}]" if issue.location else ""
        print(f"  [{issue.severity.upper():7s}] ({issue.category}){loc}: {issue.message}")
    append_review_history(
        out_dir,
        event="audit",
        details=f"{bundle.pdf_pages} pp, counts={data['issue_counts']}, sha256={bundle.pdf_sha256[:12]}",
        files_written=[audit_path.name],
    )
    print(f"Saved audit JSON -> {audit_path}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    cfg, cfg_dir, repo_root = load_review_config(args.config)
    out_dir = cfg.resolve_path(cfg.output_dir, cfg_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Optional GitHub pull before starting review
    if args.pull:
        sync = pull_latest_paper(
            repo_root=repo_root,
            remote=cfg.git.remote,
            branch=cfg.git.branch,
            allow_dirty=args.allow_dirty,
        )
        print(f"[git] {sync.message}")
        if sync.incoming_commits and not sync.pulled:
            print("[git] Stopping because remote updates could not be fast-forwarded cleanly.", file=sys.stderr)
            return 1

    # 2. Extract manuscript bundle + deterministic local pre-flight audit
    bundle = build_manuscript_bundle(cfg, cfg_dir)
    audit_report = run_local_audit(cfg, bundle)
    audit_dict = audit_report.to_dict()
    (out_dir / "local_preflight_audit.json").write_text(
        json.dumps(audit_dict, indent=2) + "\n",
        encoding="utf-8",
    )

    # 3. Build Research Goal for requested pass
    pass_num: int = args.pass_num
    if pass_num == 1:
        research_goal = build_pass1_research_goal(cfg, bundle, audit_findings=audit_dict)
        canonical_filename = "pass1_critique.md"
    elif pass_num == 2:
        triage_path = out_dir / "triage.json"
        triage_items = (
            json.loads(triage_path.read_text(encoding="utf-8"))
            if triage_path.is_file()
            else []
        )
        pass1_md = (
            (out_dir / "pass1_critique.md").read_text(encoding="utf-8")
            if (out_dir / "pass1_critique.md").is_file()
            else ""
        )
        research_goal = build_pass2_research_goal(
            cfg, bundle, triage_items=triage_items, pass1_summary=pass1_md
        )
        canonical_filename = "pass2_revision_plan.md"
    elif pass_num == 3:
        changelog = ""
        if args.changelog:
            cl_path = Path(args.changelog)
            if cl_path.is_file():
                changelog = cl_path.read_text(encoding="utf-8")
        pass1_md = (
            (out_dir / "pass1_critique.md").read_text(encoding="utf-8")
            if (out_dir / "pass1_critique.md").is_file()
            else ""
        )
        research_goal = build_pass3_research_goal(
            cfg, bundle, changelog=changelog, prior_critiques=pass1_md
        )
        canonical_filename = "pass3_rereview.md"
    else:
        raise ValueError(f"Unsupported pass number: {pass_num}")

    # 4. Resolve & execute backend
    backend = resolve_backend(cfg, override=args.backend)
    print(f"[agent] Running Pass {pass_num} via backend '{backend.name}'...")
    result = backend.run(research_goal=research_goal, bundle=bundle, pass_num=pass_num)

    # 5. Persist versioned run directory + canonical output file
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = out_dir / "runs" / f"{stamp}_pass{pass_num}_{result.backend_name}"
    run_dir.mkdir(parents=True, exist_ok=True)

    (run_dir / "research_goal.txt").write_text(research_goal, encoding="utf-8")
    (run_dir / "bundle_metadata.json").write_text(
        json.dumps(bundle.to_metadata_dict(), indent=2) + "\n", encoding="utf-8"
    )
    (run_dir / "report.md").write_text(result.markdown_report + "\n", encoding="utf-8")
    (run_dir / "run_metadata.json").write_text(
        json.dumps(
            {
                "timestamp_utc": stamp,
                "pass_num": pass_num,
                "backend": result.backend_name,
                "metadata": result.raw_metadata,
            },
            indent=2,
            default=str,
        )
        + "\n",
        encoding="utf-8",
    )
    if result.traces:
        (run_dir / "traces.json").write_text(
            json.dumps(result.traces, indent=2, default=str) + "\n", encoding="utf-8"
        )

    # Always persist latest Research Goal prompt for this pass at top level too
    prompt_copy = out_dir / f"pass{pass_num}_research_goal.txt"
    prompt_copy.write_text(research_goal, encoding="utf-8")

    saved_files = [prompt_copy.name, "local_preflight_audit.json", f"runs/{run_dir.name}/report.md"]

    # Only overwrite canonical passN_*.md when not in dry-run (so dry-runs don't clobber real reviews)
    if result.backend_name != "dry-run":
        canonical_path = out_dir / canonical_filename
        canonical_path.write_text(result.markdown_report + "\n", encoding="utf-8")
        saved_files.insert(0, canonical_path.name)
        print(f"[agent] Updated canonical output -> {canonical_path}")

        if pass_num == 1:
            triage_items = extract_triage_json_from_markdown(result.markdown_report)
            if triage_items:
                tj, readme = write_triage_files(out_dir, triage_items)
                saved_files.extend([tj.name, readme.name])
                print(f"[agent] Extracted {len(triage_items)} critiques -> {tj} & {readme}")

    append_review_history(
        out_dir,
        event=f"run-pass{pass_num}",
        details=f"backend={result.backend_name}, sha256={bundle.pdf_sha256[:12]}",
        files_written=saved_files,
        timestamp_utc=stamp,
    )
    print(f"[agent] Saved full run archive -> {run_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="coscientist-reviewer",
        description="Co-Scientist Paper Review Agent (GitHub sync + local audit + hosted/multi-agent review).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    backend_choices: list[BackendName] = [
        "auto",
        "gemini-enterprise",
        "genai-interactions",
        "vertex-reasoning-engine",
        "http-rest",
        "local-multiagent",
        "dry-run",
    ]

    p_doc = sub.add_parser("doctor", help="Check git state, manuscript files, and credential presence.")
    p_doc.add_argument("--config", required=True, help="Path to review_config.json")
    p_doc.add_argument("--backend", choices=backend_choices, default=None)
    p_doc.set_defaults(func=cmd_doctor)

    p_probe = sub.add_parser(
        "probe-enterprise",
        help="Test whether Gemini Enterprise Discovery Engine API lists your engines & Co-Scientist agent.",
    )
    p_probe.add_argument("--project", required=True, help="GCP project ID or number (e.g., 503261255890)")
    p_probe.add_argument("--location", default="auto", help="Location: 'global', 'us', or 'auto' (checks both)")
    p_probe.add_argument("--engine-id", default=None, help="Optional known Gemini Enterprise engine/app ID")
    p_probe.add_argument("--agent-id", default=None, help="Optional registered agentId to test with --ping")
    p_probe.add_argument("--ping", action="store_true", help="Send a 1-sentence sanity query to :streamAssist")
    p_probe.add_argument("--query", default=None, help="Custom prompt text to send when using --ping")
    p_probe.set_defaults(func=cmd_probe_enterprise)

    p_ing = sub.add_parser(
        "ingest",
        help="Import a Co-Scientist Web UI exported report into co_scientist_review/ and generate triage.json.",
    )
    p_ing.add_argument("--config", required=True, help="Path to review_config.json")
    p_ing.add_argument("--pass", dest="pass_num", type=int, choices=[1, 2, 3], required=True)
    p_ing.add_argument("--file", required=True, help="Path to exported Markdown/text file from Web UI")
    p_ing.set_defaults(func=cmd_ingest)

    p_pull = sub.add_parser("pull", help="Safely fetch and fast-forward pull the latest paper from GitHub.")
    p_pull.add_argument("--config", required=True, help="Path to review_config.json")
    p_pull.add_argument("--branch", default=None, help="Override configured git branch")
    p_pull.add_argument("--allow-dirty", action="store_true")
    p_pull.set_defaults(func=cmd_pull)

    p_aud = sub.add_parser("audit", help="Run deterministic local pre-flight LaTeX/BibTeX/Highlights audit.")
    p_aud.add_argument("--config", required=True, help="Path to review_config.json")
    p_aud.set_defaults(func=cmd_audit)

    p_run = sub.add_parser("run", help="Run Pass 1, Pass 2, or Pass 3 Co-Scientist review.")
    p_run.add_argument("--config", required=True, help="Path to review_config.json")
    p_run.add_argument("--pass", dest="pass_num", type=int, choices=[1, 2, 3], required=True)
    p_run.add_argument("--backend", choices=backend_choices, default=None)
    p_run.add_argument("--pull", action="store_true", help="Pull latest commits from GitHub before reviewing")
    p_run.add_argument("--allow-dirty", action="store_true")
    p_run.add_argument("--changelog", default=None, help="Path to revision changelog for Pass 3")
    p_run.set_defaults(func=cmd_run)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
