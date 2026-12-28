"""Execution backends & canonical editorial report persistence for the Journal Reviewer Agent."""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from .literature import build_community_literature_brief, format_literature_brief_markdown
from .models import (
    BackendMode,
    CommunityLiteratureBrief,
    JournalProfile,
    ReviewMode,
    ScreeningReport,
    SubmissionPackage,
)
from .prompts import (
    build_desk_triage_prompt,
    build_metareviewer_prompt,
    build_specialist_reviewer_prompt,
)
from .registry import load_dotenv_safe


@dataclass
class EditorialRunArtifacts:
    backend_name: str
    desk_triage: dict[str, Any]
    literature_brief: CommunityLiteratureBrief
    reviewer_reports: list[dict[str, Any]]
    meta_review: dict[str, Any]
    metadata: dict[str, Any] = field(default_factory=dict)


def extract_json_payload(raw_text: str) -> Any:
    """Robustly parse JSON returned directly or wrapped inside markdown code fences."""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Empty model response where JSON was expected.")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    fenced = re.findall(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    for blk in reversed(fenced):
        try:
            return json.loads(blk)
        except json.JSONDecodeError:
            continue
    # Try outermost braces
    first_obj = text.find("{")
    last_obj = text.rfind("}")
    if first_obj != -1 and last_obj > first_obj:
        return json.loads(text[first_obj : last_obj + 1])
    raise ValueError(f"Could not parse JSON from response preview: {text[:400]!r}")


def render_reviewer_markdown(report: dict[str, Any], profile: JournalProfile) -> str:
    """Render an individual blind specialist reviewer JSON report into clean Markdown."""
    rid = report.get("reviewer_id", "R?")
    role = report.get("role_title", "Specialist Reviewer")
    rec = report.get("recommendation", "N/A")
    conf = report.get("confidence", "N/A")
    scores = report.get("rubric_scores") or {}

    rubric_name = {r.id: r.name for r in profile.review_rubric}
    score_rows = ["| Criterion | Score (1–5) |", "|---|---:|"]
    for k, v in scores.items():
        score_rows.append(f"| {rubric_name.get(k, k)} | {v} |")

    lines = [
        f"# Anonymous Peer Review Report — {rid}: {role}",
        f"- **Affiliated Journal:** *{profile.name}*",
        f"- **Recommendation:** **{rec}** | **Reviewer Confidence:** {conf}/5",
        "",
        "## Summary & Journal Fit",
        str(report.get("summary_and_journal_fit", "")).strip(),
        "",
        "## Rubric Scores",
        "\n".join(score_rows) if len(score_rows) > 2 else "_(No rubric scores recorded)_",
        "",
        "## Key Strengths",
    ]
    for s in report.get("strengths") or []:
        lines.append(f"- {s}")

    lines.extend(["", "## Major Comments"])
    majors = report.get("major_comments") or []
    if majors:
        for idx, mc in enumerate(majors, start=1):
            mid = mc.get("id") or f"{rid}-M{idx}"
            lines.extend(
                [
                    f"### {mid}. {mc.get('title', 'Major Comment')}",
                    f"- **Location:** {mc.get('location', 'Manuscript')}",
                    f"- **Category:** `{mc.get('category', 'General')}` | "
                    f"**Suggested Placement:** `{mc.get('recommended_placement', 'Main-Text')}`",
                    f"- **Scientific Reasoning:** {mc.get('reasoning', '')}",
                    f"- **Minimum Decisive Resolution:** {mc.get('minimum_decisive_resolution', '')}",
                    "",
                ]
            )
    else:
        lines.append("- None.")

    lines.extend(["## Minor Comments"])
    for idx, mc in enumerate(report.get("minor_comments") or [], start=1):
        lines.append(f"{idx}. {mc}")

    lit_notes = report.get("literature_and_citation_notes") or []
    if lit_notes:
        lines.extend(["", "## Literature & Citation Observations"])
        for ln in lit_notes:
            lines.append(f"- {ln}")

    conf_notes = str(report.get("confidential_remarks_to_editor", "")).strip()
    if conf_notes:
        lines.extend(["", "## Confidential Remarks to the Associate Editor", conf_notes])

    return "\n".join(lines).strip() + "\n"


def render_complete_decision_packet_markdown(
    profile: JournalProfile,
    pkg: SubmissionPackage,
    screening: ScreeningReport,
    desk_triage: dict[str, Any],
    lit_brief: CommunityLiteratureBrief,
    reviewer_reports: list[dict[str, Any]],
    meta_review: dict[str, Any],
    *,
    backend_name: str,
    mode: ReviewMode,
) -> str:
    """Render the complete formal Decision Letter, Meta-Review, Scorecard, and Anonymous Reviews."""
    decision = meta_review.get("editorial_decision", "Pending")
    overall = meta_review.get("overall_score_5", "N/A")
    conf = meta_review.get("decision_confidence", "N/A")
    rubric_name = {r.id: (r.name, r.weight) for r in profile.review_rubric}
    w_scores = meta_review.get("weighted_rubric_scores") or {}

    score_table = ["| Journal Criterion | Weight | Editorial Score (1–5) |", "|---|---:|---:|"]
    for rid_key, val in w_scores.items():
        nm, wt = rubric_name.get(rid_key, (rid_key, 0.0))
        score_table.append(f"| {nm} | {int(round(wt * 100))}% | {val} |")

    panel_table = ["| Reviewer | Specialist Role | Recommendation | Confidence |", "|---|---|---|---:|"]
    for rr in reviewer_reports:
        panel_table.append(
            f"| {rr.get('reviewer_id', '?')} | {rr.get('role_title', '')} | "
            f"**{rr.get('recommendation', 'N/A')}** | {rr.get('confidence', '?')}/5 |"
        )

    lines = [
        f"# Editorial Decision & Meta-Review — *{profile.name}*",
        "",
        f"- **Submission ID:** `{pkg.submission_id}` (PDF SHA-256: `{pkg.manuscript_sha256[:12]}`)",
        f"- **Inferred Title:** {desk_triage.get('paper_summary', {}).get('title') or pkg.inferred_title or '(See PDF)'}",
        f"- **Review Mode:** `{mode}` | **Pages:** {pkg.manuscript_pages} | **Backend:** `{backend_name}`",
        f"- **Editorial Decision:** **{decision}** (Overall Weighted Score: **{overall}/5.0**, Editorial Confidence: {conf}/5)",
        f"- **Desk-Triage Verdict:** `{desk_triage.get('desk_triage', {}).get('verdict', 'N/A')}`",
        "",
        "---",
        "",
        "## 1. Formal Editorial Decision Letter to Authors",
        "",
        str(meta_review.get("formal_decision_letter_markdown", "")).strip(),
        "",
        "---",
        "",
        "## 2. Associate Editor Meta-Review & Scorecard",
        "",
        "### Executive Verdict",
        str(meta_review.get("executive_verdict", "")).strip(),
        "",
        "### Journal Fit & Quality Scorecard",
        "\n".join(score_table) if len(score_table) > 2 else "_(No scorecard generated)_",
        "",
        "### Blind Specialist Panel Summary",
        "\n".join(panel_table) if len(panel_table) > 2 else "_(No internal panel reports; external meta-review mode)_",
        "",
        "### Verified Consensus Strengths",
    ]
    for s in meta_review.get("consensus_strengths") or []:
        lines.append(f"- {s}")

    lines.extend(["", "### Binding Revision Priorities (Ordered by Decision Impact)"])
    for idx, item in enumerate(meta_review.get("binding_revision_priorities") or [], start=1):
        srcs = item.get("source_reviewers", "")
        if isinstance(srcs, list):
            srcs = ", ".join(str(x) for x in srcs)
        lines.extend(
            [
                f"#### P{idx}. {item.get('title', 'Priority Item')} (`{item.get('target_placement', 'Main-Text')}`)",
                f"- **Raised By:** {srcs or 'Editorial Panel'}",
                f"- **Editorial Rationale:** {item.get('rationale', '')}",
                f"- **Required Action:** {item.get('required_action', '')}",
                "",
            ]
        )

    disagreements = meta_review.get("reviewer_disagreements_adjudicated") or []
    if disagreements:
        lines.extend(["### Adjudicated Reviewer Disagreements"])
        for d in disagreements:
            lines.append(
                f"- **{d.get('topic', 'Topic')}:** {d.get('reviewer_positions', '')} "
                f"→ **Editorial Ruling:** {d.get('editorial_ruling', '')}"
            )

    waived = meta_review.get("waived_or_softened_reviewer_requests") or []
    if waived:
        lines.extend(["", "### Reviewer Requests Waived or Softened by the Associate Editor"])
        for w in waived:
            lines.append(
                f"- **{w.get('reviewer_comment', 'Request')}:** {w.get('reason_waived_or_scoped', '')}"
            )

    lines.extend(
        [
            "",
            "### Community Literature & Novelty Assessment",
            str(meta_review.get("literature_and_novelty_assessment", "")).strip(),
            "",
            "### Practical Implications, Readability & Complexity Discipline",
            str(meta_review.get("practical_implications_and_presentation_assessment", "")).strip(),
            "",
            "---",
            "",
            "## 3. Editorial Office Technical Pre-Screening Summary",
            f"- **Counts:** `{screening.issue_counts()}`",
            f"- **Section Presence:** `{json.dumps(screening.section_presence)}`",
            f"- **Abstract Words:** {screening.metrics.get('abstract_word_count', 'N/A')} | "
            f"**Approx. Body Words:** {screening.metrics.get('body_word_count_approx', 'N/A')} | "
            f"**Unique ALL-CAPS Acronyms:** {screening.metrics.get('unique_allcaps_acronyms_count', 'N/A')} | "
            f"**Numbers / 1k Words:** {screening.metrics.get('numbers_per_1k_words_approx', 'N/A')}",
        ]
    )
    for iss in screening.issues:
        lines.append(f"- **[{iss.severity.upper()}]** ({iss.category}): {iss.message}")

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Live Community Literature Grounding (OpenAlex & CrossRef)",
            f"- **Queries Run:** {'; '.join(lit_brief.queries_run) or '(none)'}",
            f"- **In-Journal Matches (*{profile.name}*):** {len(lit_brief.in_journal_matches)} | "
            f"**Broader Field Matches:** {len(lit_brief.broader_field_matches)} | "
            f"**Sample DOIs Checked:** {len(lit_brief.reference_checks)}",
            *(
                [
                    f"- *(In-Journal)* ({r.year}) {', '.join(r.authors[:2])}: **{r.title}** [{r.doi or r.url}]"
                    for r in lit_brief.in_journal_matches[:6]
                ]
            ),
            *(
                [
                    f"- *(Field)* ({r.year}, *{r.venue}*) {', '.join(r.authors[:2])}: **{r.title}** [{r.doi or r.url}]"
                    for r in lit_brief.broader_field_matches[:6]
                ]
            ),
            "",
            "---",
            "",
            "## 5. Appended Anonymous Specialist Reviewer Reports",
            "",
        ]
    )
    for rr in reviewer_reports:
        lines.append(render_reviewer_markdown(rr, profile))
        lines.append("\n---\n")

    return "\n".join(lines).strip() + "\n"


def persist_editorial_outputs(
    output_dir: Path,
    profile: JournalProfile,
    pkg: SubmissionPackage,
    screening: ScreeningReport,
    artifacts: EditorialRunArtifacts,
    mode: ReviewMode,
) -> dict[str, Path]:
    """Persist all structured & human-readable review artifacts to disk."""
    output_dir.mkdir(parents=True, exist_ok=True)
    reviews_dir = output_dir / "reviews"
    reviews_dir.mkdir(parents=True, exist_ok=True)

    paths: dict[str, Path] = {}

    scr_path = output_dir / "screening_report.json"
    scr_path.write_text(
        json.dumps(screening.model_dump(), indent=2) + "\n", encoding="utf-8"
    )
    paths["screening_report"] = scr_path

    triage_path = output_dir / "desk_triage.json"
    triage_path.write_text(
        json.dumps(artifacts.desk_triage, indent=2) + "\n", encoding="utf-8"
    )
    paths["desk_triage"] = triage_path

    lit_json = output_dir / "community_literature.json"
    lit_json.write_text(
        json.dumps(artifacts.literature_brief.model_dump(), indent=2) + "\n",
        encoding="utf-8",
    )
    lit_md = output_dir / "community_literature.md"
    lit_md.write_text(
        format_literature_brief_markdown(artifacts.literature_brief),
        encoding="utf-8",
    )
    paths["community_literature_json"] = lit_json
    paths["community_literature_md"] = lit_md

    for idx, rr in enumerate(artifacts.reviewer_reports, start=1):
        rj = reviews_dir / f"reviewer_{idx}.json"
        rm = reviews_dir / f"reviewer_{idx}.md"
        rj.write_text(json.dumps(rr, indent=2) + "\n", encoding="utf-8")
        rm.write_text(render_reviewer_markdown(rr, profile), encoding="utf-8")
        paths[f"reviewer_{idx}_md"] = rm

    summary_payload = {
        "submission_id": pkg.submission_id,
        "journal_slug": profile.slug,
        "journal_name": profile.name,
        "mode": mode,
        "backend": artifacts.backend_name,
        "manuscript_sha256": pkg.manuscript_sha256,
        "manuscript_pages": pkg.manuscript_pages,
        "desk_triage_verdict": artifacts.desk_triage.get("desk_triage", {}).get("verdict"),
        "editorial_decision": artifacts.meta_review.get("editorial_decision"),
        "overall_score_5": artifacts.meta_review.get("overall_score_5"),
        "weighted_rubric_scores": artifacts.meta_review.get("weighted_rubric_scores"),
        "reviewer_recommendations": [
            {
                "reviewer_id": r.get("reviewer_id"),
                "role_title": r.get("role_title"),
                "recommendation": r.get("recommendation"),
                "confidence": r.get("confidence"),
            }
            for r in artifacts.reviewer_reports
        ],
        "meta_review": artifacts.meta_review,
        "metadata": artifacts.metadata,
    }
    sum_path = output_dir / "editorial_summary.json"
    sum_path.write_text(json.dumps(summary_payload, indent=2) + "\n", encoding="utf-8")
    paths["editorial_summary"] = sum_path

    decision_md = render_complete_decision_packet_markdown(
        profile=profile,
        pkg=pkg,
        screening=screening,
        desk_triage=artifacts.desk_triage,
        lit_brief=artifacts.literature_brief,
        reviewer_reports=artifacts.reviewer_reports,
        meta_review=artifacts.meta_review,
        backend_name=artifacts.backend_name,
        mode=mode,
    )
    dec_path = output_dir / "decision_letter_and_metareview.md"
    dec_path.write_text(decision_md, encoding="utf-8")
    paths["decision_letter"] = dec_path

    # Append-only editorial log
    log_path = output_dir / "REVIEW_LOG.md"
    if not log_path.is_file():
        log_path.write_text(
            "# Journal Editorial Review Log\n\n"
            "| Timestamp (UTC) | Submission ID | Journal | Mode | Backend | Decision | Overall Score |\n"
            "|---|---|---|---|---|---|---|\n",
            encoding="utf-8",
        )
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(
            f"| `{ts}` | `{pkg.submission_id}` | *{profile.name}* | `{mode}` | "
            f"`{artifacts.backend_name}` | **{artifacts.meta_review.get('editorial_decision', 'N/A')}** | "
            f"{artifacts.meta_review.get('overall_score_5', 'N/A')} |\n"
        )
    paths["review_log"] = log_path
    return paths


def _make_genai_client(model_hint: str = "gemini-2.5-pro") -> Any:
    try:
        from google import genai
    except ImportError as exc:
        raise RuntimeError(
            "The 'local-gemini' backend requires `google-genai`. "
            "Install it with `pip install google-genai`."
        ) from exc

    load_dotenv_safe()
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if api_key:
        return genai.Client(api_key=api_key)
    project = os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip()
    if project:
        loc = os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1").strip() or "us-central1"
        return genai.Client(vertexai=True, project=project, location=loc)
    raise RuntimeError(
        "Neither GEMINI_API_KEY/GOOGLE_API_KEY nor GOOGLE_CLOUD_PROJECT is configured for local-gemini."
    )


def _google_adc_token() -> str:
    try:
        import google.auth
        from google.auth.transport.requests import Request as GoogleAuthRequest

        creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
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
    raise RuntimeError("Failed to obtain Google Cloud ADC token.")


def run_dry_run_panel(
    profile: JournalProfile,
    charter_md: str,
    pkg: SubmissionPackage,
    screening: ScreeningReport,
    output_dir: Path,
    *,
    mode: ReviewMode = "initial",
    skip_literature: bool = False,
) -> EditorialRunArtifacts:
    """Offline/zero-LLM-token dry-run: executes real screening + live OpenAlex grounding + saves prompts."""
    prompts_dir = output_dir / "prompts_dry_run"
    prompts_dir.mkdir(parents=True, exist_ok=True)

    desk_prompt = build_desk_triage_prompt(profile, charter_md, pkg, screening, mode=mode)
    (prompts_dir / "stage1_desk_triage_prompt.txt").write_text(desk_prompt, encoding="utf-8")

    # Build default 3-reviewer panel from profile archetypes
    archetypes = profile.reviewer_archetypes[:3]
    panel_specs = [
        {
            "reviewer_id": f"R{i}",
            "role_title": a.title,
            "expertise_profile": a.expertise,
            "primary_scrutiny_lens": a.primary_lens,
            "key_questions_to_test": a.signature_questions[:3],
        }
        for i, a in enumerate(archetypes, start=1)
    ]
    while len(panel_specs) < 3:
        idx = len(panel_specs) + 1
        panel_specs.append(
            {
                "reviewer_id": f"R{idx}",
                "role_title": f"Specialist Reviewer {idx}",
                "expertise_profile": f"Senior {profile.name} specialist.",
                "primary_scrutiny_lens": "Scientific rigor, methodology, and journal alignment.",
                "key_questions_to_test": ["Are claims rigorously supported by methods and data?"],
            }
        )

    desk_triage = {
        "paper_summary": {
            "title": pkg.inferred_title or "(Dry-run: inspect PDF)",
            "article_type_inferred": "Original Research Article",
            "research_question": "(Dry-run preview — run live backend or Antigravity workflow for full LLM analysis.)",
            "methods_and_data": "(Dry-run preview)",
            "headline_claims": [],
            "stated_users_and_decisions": "(Dry-run preview)",
        },
        "desk_triage": {
            "verdict": "Send to Review",
            "scope_alignment_summary": (
                f"[DRY-RUN] Automated intake and technical screening completed for *{profile.name}* "
                f"({pkg.manuscript_pages} pages, SHA256={pkg.manuscript_sha256[:12]})."
            ),
            "desk_flags": [iss.message for iss in screening.issues if iss.severity == "error"],
        },
        "community_search_queries": [],
        "reviewer_panel": panel_specs,
    }

    if skip_literature:
        lit_brief = CommunityLiteratureBrief(
            journal_slug=profile.slug,
            journal_name=profile.name,
            openalex_source_id=profile.openalex_source_id,
            warnings=["Skipped live OpenAlex/CrossRef lookups (--skip-literature)."],
            retrieved_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
    else:
        lit_brief = build_community_literature_brief(profile, pkg)
        desk_triage["community_search_queries"] = lit_brief.queries_run

    reviewer_reports: list[dict[str, Any]] = []
    if mode != "metareview" or not pkg.external_reviews:
        for spec in panel_specs:
            rp = build_specialist_reviewer_prompt(
                profile, charter_md, pkg, screening, lit_brief, spec, mode=mode
            )
            (prompts_dir / f"stage3_{spec['reviewer_id'].lower()}_prompt.txt").write_text(
                rp, encoding="utf-8"
            )
            reviewer_reports.append(
                {
                    "reviewer_id": spec["reviewer_id"],
                    "role_title": spec["role_title"],
                    "recommendation": "Major Revision",
                    "confidence": 3,
                    "rubric_scores": {r.id: 3 for r in profile.review_rubric},
                    "summary_and_journal_fit": (
                        f"[DRY-RUN] Prompt generated at `prompts_dry_run/stage3_{spec['reviewer_id'].lower()}_prompt.txt`. "
                        "Run with `--backend local-gemini` or Antigravity `journal_panel_workflow.py` for a full blind review."
                    ),
                    "strengths": ["(Dry-run placeholder)"],
                    "major_comments": [],
                    "minor_comments": [],
                    "literature_and_citation_notes": [],
                    "confidential_remarks_to_editor": "[DRY-RUN] No LLM call executed.",
                }
            )

    meta_prompt = build_metareviewer_prompt(
        profile, charter_md, pkg, screening, lit_brief, desk_triage, reviewer_reports, mode=mode
    )
    (prompts_dir / "stage4_metareviewer_prompt.txt").write_text(meta_prompt, encoding="utf-8")

    meta_review = {
        "editorial_decision": "Major Revision",
        "decision_confidence": 1,
        "weighted_rubric_scores": {r.id: 3.0 for r in profile.review_rubric},
        "overall_score_5": 3.0,
        "executive_verdict": (
            "[DRY-RUN] Blind intake, deterministic journal screening, live community literature grounding, "
            "and full editorial panel prompts were assembled without making any external LLM call."
        ),
        "consensus_strengths": [],
        "binding_revision_priorities": [],
        "reviewer_disagreements_adjudicated": [],
        "waived_or_softened_reviewer_requests": [],
        "literature_and_novelty_assessment": (
            f"[DRY-RUN] Retrieved {len(lit_brief.in_journal_matches)} in-journal articles and "
            f"{len(lit_brief.broader_field_matches)} broader-field articles via OpenAlex."
        ),
        "practical_implications_and_presentation_assessment": (
            f"[DRY-RUN] Technical screening logged {screening.issue_counts()}."
        ),
        "formal_decision_letter_markdown": (
            f"### [DRY-RUN PREVIEW] *{profile.name}* Editorial Decision Packet\n\n"
            "No LLM API call was executed. Full stage prompts are saved under `prompts_dry_run/`."
        ),
    }

    return EditorialRunArtifacts(
        backend_name="dry-run",
        desk_triage=desk_triage,
        literature_brief=lit_brief,
        reviewer_reports=reviewer_reports,
        meta_review=meta_review,
        metadata={"dry_run": True, "prompts_dir": str(prompts_dir)},
    )


def run_local_gemini_panel(
    profile: JournalProfile,
    charter_md: str,
    pkg: SubmissionPackage,
    screening: ScreeningReport,
    *,
    mode: ReviewMode = "initial",
    model: str = "gemini-2.5-pro",
    skip_literature: bool = False,
) -> EditorialRunArtifacts:
    """Execute the full 4-stage blind editorial panel via google-genai (parallel 3-reviewer stage)."""
    client = _make_genai_client(model_hint=model)

    def _call_json(prompt_text: str) -> dict[str, Any]:
        resp = client.models.generate_content(
            model=model,
            contents=prompt_text,
            config={"response_mime_type": "application/json"},
        )
        parsed = extract_json_payload(resp.text or "")
        if not isinstance(parsed, dict):
            raise ValueError(f"Expected JSON object from Gemini, got {type(parsed).__name__}")
        return parsed

    # Stage 1: Handling Editor Desk Triage & Panel Design
    desk_prompt = build_desk_triage_prompt(profile, charter_md, pkg, screening, mode=mode)
    desk_triage = _call_json(desk_prompt)

    # Stage 2: Live Community Literature Grounding (using Handling Editor's derived queries)
    queries = desk_triage.get("community_search_queries") or []
    if skip_literature:
        lit_brief = CommunityLiteratureBrief(
            journal_slug=profile.slug,
            journal_name=profile.name,
            openalex_source_id=profile.openalex_source_id,
            queries_run=queries,
            warnings=["Skipped live OpenAlex/CrossRef lookups (--skip-literature)."],
            retrieved_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
    else:
        lit_brief = build_community_literature_brief(profile, pkg, queries=queries)

    # Stage 3: 3 Independent Parallel Blind Specialist Reviewers (skipped only in pure external metareview mode)
    reviewer_reports: list[dict[str, Any]] = []
    if mode == "metareview" and pkg.external_reviews:
        reviewer_reports = []
    else:
        panel_specs = (desk_triage.get("reviewer_panel") or [])[:3]
        if not panel_specs:
            panel_specs = [
                {
                    "reviewer_id": f"R{i}",
                    "role_title": a.title,
                    "expertise_profile": a.expertise,
                    "primary_scrutiny_lens": a.primary_lens,
                    "key_questions_to_test": a.signature_questions[:3],
                }
                for i, a in enumerate(profile.reviewer_archetypes[:3], start=1)
            ]

        def _run_one(spec: dict[str, Any]) -> dict[str, Any]:
            p = build_specialist_reviewer_prompt(
                profile, charter_md, pkg, screening, lit_brief, spec, mode=mode
            )
            return _call_json(p)

        with ThreadPoolExecutor(max_workers=len(panel_specs)) as ex:
            reviewer_reports = list(ex.map(_run_one, panel_specs))

    # Stage 4: Senior Associate Editor Meta-Reviewer & Decision Letter
    meta_prompt = build_metareviewer_prompt(
        profile, charter_md, pkg, screening, lit_brief, desk_triage, reviewer_reports, mode=mode
    )
    meta_review = _call_json(meta_prompt)

    return EditorialRunArtifacts(
        backend_name="local-gemini",
        desk_triage=desk_triage,
        literature_brief=lit_brief,
        reviewer_reports=reviewer_reports,
        meta_review=meta_review,
        metadata={"model": model, "panel_size": len(reviewer_reports)},
    )


def run_gemini_enterprise_single_panel(
    profile: JournalProfile,
    charter_md: str,
    pkg: SubmissionPackage,
    screening: ScreeningReport,
    *,
    mode: ReviewMode = "initial",
    skip_literature: bool = False,
) -> EditorialRunArtifacts:
    """Run via Google Cloud Discovery Engine Gemini Enterprise :streamAssist with native PDF upload."""
    load_dotenv_safe()
    project = os.environ.get("GEMINI_ENTERPRISE_PROJECT", "").strip()
    location = os.environ.get("GEMINI_ENTERPRISE_LOCATION", "us").strip() or "us"
    engine_id = os.environ.get("GEMINI_ENTERPRISE_ENGINE_ID", "").strip()
    agent_id = os.environ.get("GEMINI_ENTERPRISE_AGENT_ID", "").strip()
    if not project or not engine_id:
        raise RuntimeError(
            "Set GEMINI_ENTERPRISE_PROJECT and GEMINI_ENTERPRISE_ENGINE_ID in ~/.env "
            "to use the 'gemini-enterprise' backend."
        )

    lit_brief = (
        CommunityLiteratureBrief(
            journal_slug=profile.slug,
            journal_name=profile.name,
            openalex_source_id=profile.openalex_source_id,
            warnings=["Skipped live OpenAlex/CrossRef lookups."],
            retrieved_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        if skip_literature
        else build_community_literature_brief(profile, pkg)
    )

    token = _google_adc_token()
    base = (
        "https://discoveryengine.googleapis.com"
        if location.lower() == "global"
        else f"https://{location.lower()}-discoveryengine.googleapis.com"
    )
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "X-Goog-User-Project": project,
    }

    # Upload PDF context into a fresh session when supported
    session_name: str | None = None
    file_id: str | None = None
    try:
        s_resp = requests.post(
            f"{base}/v1alpha/projects/{project}/locations/{location}/collections/default_collection/engines/{engine_id}/sessions",
            headers=headers,
            json={},
            timeout=60,
        )
        if s_resp.status_code == 200:
            sname = str(s_resp.json().get("name", "")).strip()
            if sname:
                b64_pdf = base64.b64encode(Path(pkg.manuscript_pdf_path).read_bytes()).decode("ascii")
                u_resp = requests.post(
                    f"{base}/v1alpha/{sname}:addContextFile",
                    headers=headers,
                    json={
                        "name": sname,
                        "fileName": "submitted_manuscript.pdf",
                        "mimeType": "application/pdf",
                        "fileContents": b64_pdf,
                    },
                    timeout=180,
                )
                if u_resp.status_code == 200:
                    ud = u_resp.json()
                    file_id = str(ud.get("fileId", "")).strip() or None
                    session_name = str(ud.get("session") or sname).strip()
    except Exception:
        session_name, file_id = None, None

    url = (
        f"{base}/v1/projects/{project}/locations/{location}"
        f"/collections/default_collection/engines/{engine_id}"
        "/assistants/default_assistant:streamAssist"
    )

    def _call_enterprise_json(prompt_text: str) -> dict[str, Any]:
        payload: dict[str, Any] = {"query": {"text": prompt_text}}
        if session_name and file_id:
            payload["session"] = session_name
            payload["fileIds"] = [file_id]
        if agent_id:
            payload["agentsSpec"] = {"agentSpecs": [{"agentId": agent_id}]}
        resp = requests.post(url, headers=headers, json=payload, timeout=600)
        resp.raise_for_status()
        raw = resp.text.strip()
        chunks = json.loads(raw) if raw.startswith("[") else [json.loads(raw)]
        texts: list[str] = []
        for ch in chunks:
            ans = (ch or {}).get("answer") or {}
            for rep in ans.get("replies") or []:
                c = (rep.get("groundedContent") or {}).get("content") or rep.get("content") or {}
                if isinstance(c.get("text"), str) and not c.get("thought"):
                    texts.append(c["text"])
        return extract_json_payload("".join(texts))

    include_inline = not bool(session_name and file_id)
    desk_triage = _call_enterprise_json(
        build_desk_triage_prompt(
            profile, charter_md, pkg, screening, mode=mode, include_inline_text=include_inline
        )
    )
    panel_specs = (desk_triage.get("reviewer_panel") or [])[:3]
    reviewer_reports = [
        _call_enterprise_json(
            build_specialist_reviewer_prompt(
                profile,
                charter_md,
                pkg,
                screening,
                lit_brief,
                spec,
                mode=mode,
                include_inline_text=include_inline,
            )
        )
        for spec in panel_specs
    ]
    meta_review = _call_enterprise_json(
        build_metareviewer_prompt(
            profile,
            charter_md,
            pkg,
            screening,
            lit_brief,
            desk_triage,
            reviewer_reports,
            mode=mode,
            include_inline_text=include_inline,
        )
    )
    return EditorialRunArtifacts(
        backend_name="gemini-enterprise",
        desk_triage=desk_triage,
        literature_brief=lit_brief,
        reviewer_reports=reviewer_reports,
        meta_review=meta_review,
        metadata={
            "project": project,
            "location": location,
            "engine_id": engine_id,
            "native_pdf_attached": bool(session_name and file_id),
        },
    )


def resolve_backend_mode(preferred: BackendMode = "auto") -> BackendMode:
    if preferred != "auto":
        return preferred
    load_dotenv_safe()
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or os.environ.get("GOOGLE_CLOUD_PROJECT"):
        return "local-gemini"
    if os.environ.get("GEMINI_ENTERPRISE_PROJECT") and os.environ.get("GEMINI_ENTERPRISE_ENGINE_ID"):
        return "gemini-enterprise"
    return "dry-run"
