"""Antigravity run_workflow script: Blind Journal-Affiliated Peer-Review & Meta-Review Panel.

Uses 100% Python standard library inside the workflow runner so it runs cleanly under any
isolated Python interpreter, delegating blind PDF intake, deterministic journal screening,
live OpenAlex/CrossRef literature grounding, prompt generation, and packet persistence to
`python3 -m tools.journal_reviewer workflow-step`.

Supports optional `resume=True` checkpointing across stages and individual blind reviewers.
"""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def _locate_package_root():
    candidates = []
    if args.get("package_root"):
        candidates.append(Path(args["package_root"]).expanduser().resolve())
    for ws in WORKSPACES:
        w = Path(ws).resolve()
        candidates.append(w)
        candidates.append(w / "Papers")
    candidates.append(Path.cwd().resolve())
    candidates.append(Path.cwd().resolve() / "Papers")
    candidates.append(Path("/Users/7xw/Documents/Work/Water4Energy/Papers"))
    for c in candidates:
        if (c / "tools" / "journal_reviewer" / "__init__.py").is_file():
            return c
    raise RuntimeError(
        "Could not locate `tools/journal_reviewer` package root. Pass `package_root` in Args."
    )


def _find_python_with_deps():
    candidates = [
        args.get("python_bin"),
        "/usr/local/bin/python3",
        "/opt/homebrew/bin/python3",
        shutil.which("python3"),
        sys.executable,
        "/usr/bin/python3",
    ]
    seen = set()
    for cand in candidates:
        if not cand or cand in seen or not Path(cand).exists():
            continue
        seen.add(cand)
        proc = subprocess.run(
            [cand, "-c", "import pydantic, pypdf, requests"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if proc.returncode == 0:
            return cand
    raise RuntimeError(
        "Could not find a Python 3 interpreter with `pydantic`, `pypdf`, and `requests` installed."
    )


def _resolve_input(raw):
    if not raw or not str(raw).strip():
        return None
    p = Path(str(raw)).expanduser()
    if p.is_absolute():
        return str(p)
    for ws in WORKSPACES:
        cand = (Path(ws) / p).resolve()
        if cand.exists():
            return str(cand)
    cand_pkg = (PKG_ROOT / p).resolve()
    if cand_pkg.exists():
        return str(cand_pkg)
    return str(p.resolve())


def _run_helper(step_args):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(PKG_ROOT) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    cmd = [PYTHON_BIN, "-m", "tools.journal_reviewer"]
    if profiles_dir:
        cmd.extend(["--profiles-dir", profiles_dir])
    cmd.append("workflow-step")
    cmd.extend(step_args)
    proc = subprocess.run(
        cmd,
        cwd=str(PKG_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"journal_reviewer helper failed (rc={proc.returncode}):\n"
            f"STDOUT: {proc.stdout[-1500:]}\nSTDERR: {proc.stderr[-1500:]}"
        )
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    for ln in reversed(lines):
        if ln.startswith("{"):
            return json.loads(ln)
    return json.loads(proc.stdout)


PKG_ROOT = _locate_package_root()
PYTHON_BIN = _find_python_with_deps()

journal_ref = str(args.get("journal", "climate_services"))
profiles_dir = _resolve_input(args.get("profiles_dir"))
mode = str(args.get("mode", "initial")).strip().lower()
if mode not in {"initial", "revision", "metareview"}:
    raise ValueError(f"Unsupported mode={mode!r}; expected 'initial', 'revision', or 'metareview'.")

pdf_path = _resolve_input(args.get("pdf_path"))
if not pdf_path:
    raise ValueError("`pdf_path` argument is required.")

stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
if args.get("output_dir"):
    out_dir = Path(_resolve_input(args["output_dir"]) or args["output_dir"]).resolve()
else:
    base_ws = Path(WORKSPACES[0]).resolve() if WORKSPACES else PKG_ROOT
    out_dir = base_ws / "journal_reviews" / f"{stamp}_{journal_ref}_{Path(pdf_path).stem[:32]}"
out_dir.mkdir(parents=True, exist_ok=True)
state_dir = out_dir / ".workflow_state"
state_dir.mkdir(parents=True, exist_ok=True)

skip_lit = bool(args.get("skip_literature", False))
resume = bool(args.get("resume", False))
rev_model = args.get("reviewer_model") or "inherit"

# ---------------------------------------------------------------------------
# Stage 0: Strict Blind Submission Intake & Deterministic Technical Screening
# ---------------------------------------------------------------------------
phase("0. Blind Intake & Managing-Editor Screening")
if resume and (state_dir / "stage0_meta.json").is_file():
    s0 = json.loads((state_dir / "stage0_meta.json").read_text(encoding="utf-8"))
    log(f"Resuming from existing Stage 0 intake {s0['submission_id']} ({s0['manuscript_pages']} pp).")
else:
    stage0_args = [
        "--step", "stage0",
        "--out", str(out_dir),
        "--journal", journal_ref,
        "--mode", mode,
        "--pdf", pdf_path,
    ]
    for flag, key in (
        ("--supplement", "supplement_path"),
        ("--highlights", "highlights_path"),
        ("--cover-letter", "cover_letter_path"),
        ("--response-letter", "response_letter_path"),
        ("--prior-decision", "prior_decision_path"),
    ):
        val = _resolve_input(args.get(key))
        if val:
            stage0_args.extend([flag, val])
    for ext_rev in args.get("external_review_paths") or []:
        resolved = _resolve_input(ext_rev)
        if resolved:
            stage0_args.extend(["--external-review", resolved])

    s0 = _run_helper(stage0_args)
    log(
        f"Staged blind submission {s0['submission_id']} ({s0['manuscript_pages']} pp, "
        f"sha256={s0['manuscript_sha256'][:12]}) -> {s0['intake_dir']}"
    )
    log(
        f"Screening counts={s0['screening_counts']} | "
        f"abstract={s0['screening_metrics'].get('abstract_word_count')}w | "
        f"acronyms={s0['screening_metrics'].get('unique_allcaps_acronyms_count')} | "
        f"nums/1k={s0['screening_metrics'].get('numbers_per_1k_words_approx')}"
    )

rubric_ids = s0["rubric_ids"]
short_name = s0["short_name"]

# ---------------------------------------------------------------------------
# Stage 1: Handling Editor Desk Triage & Dynamic 3-Reviewer Panel Assignment
# ---------------------------------------------------------------------------
phase("1. Handling Editor Desk Triage")
desk_schema = {
    "type": "object",
    "properties": {
        "paper_summary": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "article_type_inferred": {"type": "string"},
                "research_question": {"type": "string"},
                "methods_and_data": {"type": "string"},
                "headline_claims": {"type": "array", "items": {"type": "string"}},
                "stated_users_and_decisions": {"type": "string"},
            },
            "required": [
                "title",
                "article_type_inferred",
                "research_question",
                "methods_and_data",
                "headline_claims",
                "stated_users_and_decisions",
            ],
        },
        "desk_triage": {
            "type": "object",
            "properties": {
                "verdict": {
                    "type": "string",
                    "enum": [
                        "Send to Review",
                        "Borderline — Send to Review with Scope Warning",
                        "Desk Reject Candidate",
                    ],
                },
                "scope_alignment_summary": {"type": "string"},
                "desk_flags": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["verdict", "scope_alignment_summary", "desk_flags"],
        },
        "community_search_queries": {
            "type": "array",
            "items": {"type": "string"},
        },
        "reviewer_panel": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "reviewer_id": {"type": "string"},
                    "role_title": {"type": "string"},
                    "expertise_profile": {"type": "string"},
                    "primary_scrutiny_lens": {"type": "string"},
                    "key_questions_to_test": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                },
                "required": [
                    "reviewer_id",
                    "role_title",
                    "expertise_profile",
                    "primary_scrutiny_lens",
                    "key_questions_to_test",
                ],
            },
        },
    },
    "required": [
        "paper_summary",
        "desk_triage",
        "community_search_queries",
        "reviewer_panel",
    ],
}

if resume and (out_dir / "desk_triage.json").is_file():
    desk_triage = json.loads((out_dir / "desk_triage.json").read_text(encoding="utf-8"))
    log(f"Resuming from existing Desk Triage: {desk_triage['desk_triage']['verdict']}")
else:
    desk_prompt = Path(s0["desk_prompt_path"]).read_text(encoding="utf-8")
    desk_triage = await agent(
        prompt=desk_prompt,
        schema=desk_schema,
        role=f"Handling Editor ({short_name})",
        type_name="research",
        model=rev_model,
    )
    (out_dir / "desk_triage.json").write_text(
        json.dumps(desk_triage, indent=2) + "\n", encoding="utf-8"
    )
    log(
        f"Desk Triage Verdict: {desk_triage['desk_triage']['verdict']} | "
        f"Queries: {len(desk_triage.get('community_search_queries', []))} | "
        f"Panel: {[r['role_title'] for r in desk_triage.get('reviewer_panel', [])]}"
    )

# ---------------------------------------------------------------------------
# Stage 2: Live Community Literature Grounding (OpenAlex & CrossRef)
# ---------------------------------------------------------------------------
phase("2. Live Community Literature Grounding")
if resume and (state_dir / "stage2_meta.json").is_file() and (out_dir / "community_literature.json").is_file():
    s2 = json.loads((state_dir / "stage2_meta.json").read_text(encoding="utf-8"))
    log(
        f"Resuming from existing literature brief ({s2['in_journal_count']} in-journal, "
        f"{s2['broader_field_count']} field matches)."
    )
else:
    stage2_args = ["--step", "stage2", "--out", str(out_dir), "--journal", journal_ref]
    if skip_lit:
        stage2_args.append("--skip-literature")
    s2 = _run_helper(stage2_args)
    log(
        f"Retrieved {s2['in_journal_count']} in-journal matches, "
        f"{s2['broader_field_count']} broader-field matches, and verified "
        f"{s2['dois_verified']}/{s2['dois_checked']} sampled DOIs."
    )

# ---------------------------------------------------------------------------
# Stage 3: Three Independent Parallel Blind Specialist Reviews
# ---------------------------------------------------------------------------
rubric_score_props = {rid: {"type": "integer"} for rid in rubric_ids}
reviewer_schema = {
    "type": "object",
    "properties": {
        "reviewer_id": {"type": "string"},
        "role_title": {"type": "string"},
        "recommendation": {
            "type": "string",
            "enum": [
                "Accept",
                "Minor Revision",
                "Major Revision",
                "Reject & Resubmit",
                "Reject",
            ],
        },
        "confidence": {"type": "integer"},
        "rubric_scores": {
            "type": "object",
            "properties": rubric_score_props,
            "required": rubric_ids,
        },
        "summary_and_journal_fit": {"type": "string"},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "major_comments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                    "location": {"type": "string"},
                    "category": {"type": "string"},
                    "reasoning": {"type": "string"},
                    "minimum_decisive_resolution": {"type": "string"},
                    "recommended_placement": {
                        "type": "string",
                        "enum": ["Main-Text", "Supplement-SI", "Trim/Simplify", "Reframe"],
                    },
                },
                "required": [
                    "id",
                    "title",
                    "location",
                    "category",
                    "reasoning",
                    "minimum_decisive_resolution",
                    "recommended_placement",
                ],
            },
        },
        "minor_comments": {"type": "array", "items": {"type": "string"}},
        "literature_and_citation_notes": {"type": "array", "items": {"type": "string"}},
        "confidential_remarks_to_editor": {"type": "string"},
    },
    "required": [
        "reviewer_id",
        "role_title",
        "recommendation",
        "confidence",
        "rubric_scores",
        "summary_and_journal_fit",
        "strengths",
        "major_comments",
        "minor_comments",
        "literature_and_citation_notes",
        "confidential_remarks_to_editor",
    ],
}

reviewer_reports = []
if mode == "metareview" and s0["has_external_reviews"]:
    phase("3. External Reviews Mode (Skipping Internal Panel)")
    log(f"Meta-reviewing {s0['external_review_count']} supplied external reviewer report(s).")
else:
    phase("3. Independent Blind Specialist Panel (3 Parallel Reviewers)")
    tasks = s2["reviewer_tasks"]
    pending_tasks = []
    cached_by_idx = {}
    for task in tasks:
        ckpt = state_dir / f"reviewer_{task['index']}.json"
        if resume and ckpt.is_file():
            cached_by_idx[task["index"]] = json.loads(ckpt.read_text(encoding="utf-8"))
            log(f"  Reusing checkpointed {task['reviewer_id']} ({task['role_title']})")
        else:
            pending_tasks.append(task)

    if pending_tasks:
        log(f"Dispatching {len(pending_tasks)} independent blind specialist reviewer(s)...")

        def _spawn_reviewer(task):
            rp = Path(task["prompt_path"]).read_text(encoding="utf-8")
            if "NEVER call `run_command`" not in rp:
                rp += (
                    "\n\nIMPORTANT TOOL RULE: NEVER call `run_command`. "
                    "Use `read_file` ONLY on files inside the staged intake directory "
                    "and perform all mathematical/statistical calculations analytically."
                )
            role_lbl = f"{task['reviewer_id']}: {task['role_title'][:36]}"
            return agent(
                prompt=rp,
                schema=reviewer_schema,
                role=role_lbl,
                type_name="research",
                model=rev_model,
            )

        fresh_reports = await parallel(pending_tasks, _spawn_reviewer)
        for task, rep in zip(pending_tasks, fresh_reports):
            (state_dir / f"reviewer_{task['index']}.json").write_text(
                json.dumps(rep, indent=2) + "\n", encoding="utf-8"
            )
            cached_by_idx[task["index"]] = rep

    reviewer_reports = [cached_by_idx[t["index"]] for t in tasks]
    for rr in reviewer_reports:
        log(
            f"  {rr['reviewer_id']} ({rr['role_title']}): {rr['recommendation']} "
            f"(conf={rr['confidence']}/5, majors={len(rr.get('major_comments', []))})"
        )

(state_dir / "reviewer_reports.json").write_text(
    json.dumps(reviewer_reports, indent=2) + "\n", encoding="utf-8"
)

# ---------------------------------------------------------------------------
# Stage 4: Senior Associate Editor / Meta-Reviewer Synthesis & Decision Letter
# ---------------------------------------------------------------------------
phase("4. Associate Editor Meta-Review & Editorial Decision")
s4 = _run_helper(["--step", "stage4", "--out", str(out_dir), "--journal", journal_ref])
weighted_score_props = {rid: {"type": "number"} for rid in rubric_ids}
meta_schema = {
    "type": "object",
    "properties": {
        "editorial_decision": {
            "type": "string",
            "enum": [
                "Accept",
                "Minor Revision",
                "Major Revision",
                "Reject & Resubmit",
                "Reject",
            ],
        },
        "decision_confidence": {"type": "integer"},
        "weighted_rubric_scores": {
            "type": "object",
            "properties": weighted_score_props,
            "required": rubric_ids,
        },
        "overall_score_5": {"type": "number"},
        "executive_verdict": {"type": "string"},
        "consensus_strengths": {"type": "array", "items": {"type": "string"}},
        "binding_revision_priorities": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "priority": {"type": "integer"},
                    "title": {"type": "string"},
                    "source_reviewers": {"type": "string"},
                    "rationale": {"type": "string"},
                    "required_action": {"type": "string"},
                    "target_placement": {
                        "type": "string",
                        "enum": ["Main-Text", "Supplement-SI", "Trim/Simplify", "Reframe"],
                    },
                },
                "required": [
                    "priority",
                    "title",
                    "source_reviewers",
                    "rationale",
                    "required_action",
                    "target_placement",
                ],
            },
        },
        "reviewer_disagreements_adjudicated": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string"},
                    "reviewer_positions": {"type": "string"},
                    "editorial_ruling": {"type": "string"},
                },
                "required": ["topic", "reviewer_positions", "editorial_ruling"],
            },
        },
        "waived_or_softened_reviewer_requests": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "reviewer_comment": {"type": "string"},
                    "reason_waived_or_scoped": {"type": "string"},
                },
                "required": ["reviewer_comment", "reason_waived_or_scoped"],
            },
        },
        "literature_and_novelty_assessment": {"type": "string"},
        "practical_implications_and_presentation_assessment": {"type": "string"},
        "formal_decision_letter_markdown": {"type": "string"},
    },
    "required": [
        "editorial_decision",
        "decision_confidence",
        "weighted_rubric_scores",
        "overall_score_5",
        "executive_verdict",
        "consensus_strengths",
        "binding_revision_priorities",
        "reviewer_disagreements_adjudicated",
        "waived_or_softened_reviewer_requests",
        "literature_and_novelty_assessment",
        "practical_implications_and_presentation_assessment",
        "formal_decision_letter_markdown",
    ],
}

meta_prompt = Path(s4["meta_prompt_path"]).read_text(encoding="utf-8")
meta_review = await agent(
    prompt=meta_prompt,
    schema=meta_schema,
    role=f"Associate Editor ({short_name})",
    type_name="research",
    model=rev_model,
)
(state_dir / "meta_review.json").write_text(
    json.dumps(meta_review, indent=2) + "\n", encoding="utf-8"
)

# ---------------------------------------------------------------------------
# Stage 5: Persist Complete Editorial Packet
# ---------------------------------------------------------------------------
phase("5. Persist Editorial Packet")
s5 = _run_helper(
    ["--step", "stage5", "--out", str(out_dir), "--journal", journal_ref, "--model", str(rev_model)]
)
log(
    f"Editorial Decision: {s5['editorial_decision']} "
    f"(Score: {s5['overall_score_5']}/5.0)"
)
log(f"Saved decision packet -> {s5['decision_letter']}")
print(json.dumps(s5, indent=2))
