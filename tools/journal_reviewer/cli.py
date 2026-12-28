"""CLI entrypoint for the Journal-Affiliated Blind Peer-Review & Meta-Review Agent."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from .backends import (
    EditorialRunArtifacts,
    persist_editorial_outputs,
    resolve_backend_mode,
    run_dry_run_panel,
    run_gemini_enterprise_single_panel,
    run_local_gemini_panel,
)
from .blind_intake import stage_blind_submission
from .literature import build_community_literature_brief, format_literature_brief_markdown
from .models import (
    BackendMode,
    CommunityLiteratureBrief,
    ReviewMode,
    ScreeningReport,
    SubmissionPackage,
)
from .onboard import onboard_journal, refresh_journal_profile
from .prompts import (
    build_desk_triage_prompt,
    build_metareviewer_prompt,
    build_specialist_reviewer_prompt,
)
from .registry import (
    format_journal_profile_for_prompt,
    list_journal_profiles,
    load_journal_profile,
)
from .screening import run_editorial_screening


def _default_output_dir(journal_slug: str, pdf_path: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    stem = Path(pdf_path).stem[:40]
    return Path.cwd() / "journal_reviews" / f"{stamp}_{journal_slug}_{stem}"


def cmd_list_journals(args: argparse.Namespace) -> int:
    profiles = list_journal_profiles(extra_dir=args.profiles_dir)
    if not profiles:
        print("No journal profiles found.")
        return 0
    print("=== Available Journal Profiles ===")
    for prof, pdir in profiles:
        issn = prof.issn_l or (", ".join(prof.issn) if prof.issn else "N/A")
        works = prof.bibliometrics.works_count or 0
        print(
            f"- {prof.slug:22s} | {prof.name} ({prof.publisher}) "
            f"| ISSN={issn} | OpenAlex={prof.openalex_source_id or 'N/A'} ({works:,} works) | {pdir}"
        )
    return 0


def cmd_show_journal(args: argparse.Namespace) -> int:
    prof, pdir, charter = load_journal_profile(args.journal, extra_dir=args.profiles_dir)
    print(f"[Profile Directory: {pdir}]\n")
    print(format_journal_profile_for_prompt(prof, charter, include_literature_snapshot=True))
    return 0


def cmd_onboard(args: argparse.Namespace) -> int:
    target = Path(args.profiles_dir).expanduser().resolve() if args.profiles_dir else None
    prof, out_dir = onboard_journal(
        name=args.name,
        issn=args.issn,
        slug=args.slug,
        mission=args.mission,
        target_dir=target,
    )
    print(f"Onboarded journal profile '{prof.slug}' (*{prof.name}*) -> {out_dir}")
    print(
        f"  OpenAlex ID: {prof.openalex_source_id} | Works: {prof.bibliometrics.works_count} | "
        f"Foundational: {len(prof.foundational_literature)} | Recent: {len(prof.recent_literature_snapshot)}"
    )
    print(f"  Edit {out_dir / 'profile.json'} to fine-tune official Aims & Scope or Guide-for-Authors rules.")
    return 0


def cmd_refresh_journal(args: argparse.Namespace) -> int:
    extra = Path(args.profiles_dir).expanduser().resolve() if args.profiles_dir else None
    prof, pdir = refresh_journal_profile(args.journal, extra_dir=extra)
    print(
        f"Refreshed '{prof.slug}' (*{prof.name}*) in {pdir} "
        f"[works={prof.bibliometrics.works_count}, updated={prof.last_updated_utc}]"
    )
    return 0


def cmd_screen(args: argparse.Namespace) -> int:
    prof, _, _ = load_journal_profile(args.journal, extra_dir=args.profiles_dir)
    out_dir = Path(args.out).expanduser().resolve() if args.out else _default_output_dir(prof.slug, args.pdf)
    pkg = stage_blind_submission(
        args.pdf,
        out_dir,
        supplement_path=args.supplement,
        highlights_path=args.highlights,
        cover_letter_path=args.cover_letter,
    )
    report = run_editorial_screening(prof, pkg)
    scr_path = out_dir / "screening_report.json"
    scr_path.write_text(json.dumps(report.model_dump(), indent=2) + "\n", encoding="utf-8")

    print(f"=== Managing-Editor Pre-Screening: {prof.name} ===")
    print(f"Submission ID : {pkg.submission_id}")
    print(f"Staged PDF    : {pkg.manuscript_pdf_path} ({pkg.manuscript_pages} pages, sha256={pkg.manuscript_sha256[:12]})")
    print(f"Inferred Title: {pkg.inferred_title or '(not auto-detected)'}")
    print(f"Issue Counts  : {report.issue_counts()}")
    print(f"Sections Found: {report.section_presence}")
    print(
        f"Metrics       : abstract={report.metrics.get('abstract_word_count')}w, "
        f"body~{report.metrics.get('body_word_count_approx')}w, "
        f"acronyms={report.metrics.get('unique_allcaps_acronyms_count')}, "
        f"nums/1k={report.metrics.get('numbers_per_1k_words_approx')}, "
        f"avg_sent={report.metrics.get('avg_sentence_words_approx')}w"
    )
    for iss in report.issues:
        print(f"  [{iss.severity.upper():7s}] ({iss.category}): {iss.message}")
    print(f"Saved screening report -> {scr_path}")
    return 0


def cmd_literature(args: argparse.Namespace) -> int:
    prof, _, _ = load_journal_profile(args.journal, extra_dir=args.profiles_dir)
    out_dir = Path(args.out).expanduser().resolve() if args.out else _default_output_dir(prof.slug, args.pdf)
    pkg = stage_blind_submission(args.pdf, out_dir)
    brief = build_community_literature_brief(
        prof,
        pkg,
        queries=args.query or None,
        per_query=args.per_query,
        verify_ref_sample=args.verify_dois,
    )
    lit_json = out_dir / "community_literature.json"
    lit_md = out_dir / "community_literature.md"
    lit_json.write_text(json.dumps(brief.model_dump(), indent=2) + "\n", encoding="utf-8")
    lit_md.write_text(format_literature_brief_markdown(brief), encoding="utf-8")
    print(
        f"Community literature brief built for *{prof.name}*: "
        f"{len(brief.in_journal_matches)} in-journal, {len(brief.broader_field_matches)} broader-field, "
        f"{len(brief.reference_checks)} DOIs checked."
    )
    print(f"Saved -> {lit_md} & {lit_json}")
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    prof, _, charter = load_journal_profile(args.journal, extra_dir=args.profiles_dir)
    out_dir = Path(args.out).expanduser().resolve() if args.out else _default_output_dir(prof.slug, args.pdf)
    mode: ReviewMode = args.mode

    pkg = stage_blind_submission(
        args.pdf,
        out_dir,
        supplement_path=args.supplement,
        highlights_path=args.highlights,
        cover_letter_path=args.cover_letter,
        response_letter_path=args.response_letter,
        prior_decision_path=args.prior_decision,
        external_review_paths=args.external_review or None,
    )
    screening = run_editorial_screening(prof, pkg)

    backend_mode: BackendMode = resolve_backend_mode(args.backend)
    print(
        f"[journal-reviewer] Blind intake complete ({pkg.submission_id}, {pkg.manuscript_pages} pp) "
        f"| Journal: {prof.name} | Mode: {mode} | Backend: {backend_mode}"
    )

    if backend_mode == "dry-run":
        artifacts = run_dry_run_panel(
            prof,
            charter,
            pkg,
            screening,
            out_dir,
            mode=mode,
            skip_literature=args.skip_literature,
        )
    elif backend_mode == "local-gemini":
        artifacts = run_local_gemini_panel(
            prof,
            charter,
            pkg,
            screening,
            mode=mode,
            model=args.model,
            skip_literature=args.skip_literature,
        )
    elif backend_mode == "gemini-enterprise":
        artifacts = run_gemini_enterprise_single_panel(
            prof,
            charter,
            pkg,
            screening,
            mode=mode,
            skip_literature=args.skip_literature,
        )
    else:
        print(f"Unsupported backend: {backend_mode}", file=sys.stderr)
        return 1

    saved = persist_editorial_outputs(out_dir, prof, pkg, screening, artifacts, mode=mode)
    print(
        f"[journal-reviewer] Editorial Decision: {artifacts.meta_review.get('editorial_decision')} "
        f"(Score: {artifacts.meta_review.get('overall_score_5')}/5.0)"
    )
    print(f"[journal-reviewer] Saved full decision packet -> {saved['decision_letter']}")
    print(f"[journal-reviewer] Output directory           -> {out_dir}")
    return 0


def cmd_workflow_step(args: argparse.Namespace) -> int:
    """Internal helper subcommand invoked by stdlib-only Antigravity run_workflow scripts."""
    out_dir = Path(args.out).expanduser().resolve()
    state_dir = out_dir / ".workflow_state"
    state_dir.mkdir(parents=True, exist_ok=True)
    step = args.step

    if step == "stage0":
        prof, _, charter = load_journal_profile(args.journal, extra_dir=args.profiles_dir)
        mode: ReviewMode = args.mode
        pkg = stage_blind_submission(
            args.pdf,
            out_dir,
            supplement_path=args.supplement,
            highlights_path=args.highlights,
            cover_letter_path=args.cover_letter,
            response_letter_path=args.response_letter,
            prior_decision_path=args.prior_decision,
            external_review_paths=args.external_review or None,
        )
        screening = run_editorial_screening(prof, pkg)
        (out_dir / "screening_report.json").write_text(
            json.dumps(screening.model_dump(), indent=2) + "\n", encoding="utf-8"
        )
        (state_dir / "submission_package.json").write_text(
            json.dumps(pkg.model_dump(), indent=2) + "\n", encoding="utf-8"
        )
        desk_prompt = (
            build_desk_triage_prompt(
                prof, charter, pkg, screening, mode=mode, include_inline_text=False
            )
            + f"\n\nFILE & TOOL ACCESS RULE: Use `read_file` ONLY on files inside `{pkg.intake_dir}` "
            "(read `extracted_manuscript_text.txt` thoroughly across chunks, and inspect "
            "`submitted_manuscript.pdf` visually as needed). NEVER read or list any directory outside "
            f"`{pkg.intake_dir}`, and NEVER call `run_command` (perform all mathematical/statistical "
            "reasoning analytically).\nReturn your structured JSON via `finish`."
        )
        desk_prompt_path = state_dir / "stage1_desk_prompt.txt"
        desk_prompt_path.write_text(desk_prompt, encoding="utf-8")

        meta = {
            "journal_slug": prof.slug,
            "journal_name": prof.name,
            "short_name": prof.short_name or prof.name,
            "submission_id": pkg.submission_id,
            "intake_dir": pkg.intake_dir,
            "manuscript_pages": pkg.manuscript_pages,
            "manuscript_sha256": pkg.manuscript_sha256,
            "screening_counts": screening.issue_counts(),
            "screening_metrics": screening.metrics,
            "rubric_ids": [r.id for r in prof.review_rubric],
            "has_external_reviews": bool(pkg.external_reviews),
            "external_review_count": len(pkg.external_reviews),
            "desk_prompt_path": str(desk_prompt_path),
            "mode": mode,
        }
        (state_dir / "stage0_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(meta))
        return 0

    # Subsequent steps load persisted stage0 artifacts
    stage0 = json.loads((state_dir / "stage0_meta.json").read_text(encoding="utf-8"))
    prof, _, charter = load_journal_profile(args.journal or stage0["journal_slug"], extra_dir=args.profiles_dir)
    pkg = SubmissionPackage.model_validate(
        json.loads((state_dir / "submission_package.json").read_text(encoding="utf-8"))
    )
    screening = ScreeningReport.model_validate(
        json.loads((out_dir / "screening_report.json").read_text(encoding="utf-8"))
    )
    mode = stage0["mode"]

    if step == "stage2":
        desk_triage = json.loads((out_dir / "desk_triage.json").read_text(encoding="utf-8"))
        queries = desk_triage.get("community_search_queries") or []
        if args.skip_literature:
            lit_brief = CommunityLiteratureBrief(
                journal_slug=prof.slug,
                journal_name=prof.name,
                openalex_source_id=prof.openalex_source_id,
                queries_run=queries,
                warnings=["Skipped live OpenAlex/CrossRef lookups (skip_literature=True)."],
                retrieved_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            )
        else:
            lit_brief = build_community_literature_brief(prof, pkg, queries=queries)

        lit_md_text = format_literature_brief_markdown(lit_brief)
        (out_dir / "community_literature.json").write_text(
            json.dumps(lit_brief.model_dump(), indent=2) + "\n", encoding="utf-8"
        )
        (out_dir / "community_literature.md").write_text(lit_md_text, encoding="utf-8")
        (Path(pkg.intake_dir) / "community_literature_brief.md").write_text(lit_md_text, encoding="utf-8")

        panel_specs = (desk_triage.get("reviewer_panel") or [])[:3]
        reviewer_tasks = []
        for idx, spec in enumerate(panel_specs, start=1):
            rp = (
                build_specialist_reviewer_prompt(
                    prof, charter, pkg, screening, lit_brief, spec, mode=mode, include_inline_text=False
                )
                + f"\n\nFILE & TOOL ACCESS RULE: Read ONLY files inside `{pkg.intake_dir}` "
                "(read ALL of `extracted_manuscript_text.txt` in full using StartLine/EndLine or ByteOffset, "
                "and inspect `submitted_manuscript.pdf` visually to verify figures/tables where helpful). "
                f"NEVER read, search, or list any path outside `{pkg.intake_dir}`, and NEVER call "
                "`run_command` (perform all mathematical and statistical reasoning analytically).\n"
                "Return your complete review JSON via `finish`."
            )
            p_path = state_dir / f"stage3_reviewer_{idx}_prompt.txt"
            p_path.write_text(rp, encoding="utf-8")
            reviewer_tasks.append(
                {
                    "index": idx,
                    "reviewer_id": spec.get("reviewer_id", f"R{idx}"),
                    "role_title": spec.get("role_title", f"Specialist Reviewer {idx}"),
                    "prompt_path": str(p_path),
                }
            )

        meta2 = {
            "in_journal_count": len(lit_brief.in_journal_matches),
            "broader_field_count": len(lit_brief.broader_field_matches),
            "dois_verified": sum(1 for r in lit_brief.reference_checks if r.status == "verified"),
            "dois_checked": len(lit_brief.reference_checks),
            "warnings": lit_brief.warnings,
            "reviewer_tasks": reviewer_tasks,
        }
        (state_dir / "stage2_meta.json").write_text(json.dumps(meta2, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(meta2))
        return 0

    if step == "stage4":
        desk_triage = json.loads((out_dir / "desk_triage.json").read_text(encoding="utf-8"))
        lit_brief = CommunityLiteratureBrief.model_validate(
            json.loads((out_dir / "community_literature.json").read_text(encoding="utf-8"))
        )
        reviewer_reports = json.loads((state_dir / "reviewer_reports.json").read_text(encoding="utf-8"))
        meta_prompt = (
            build_metareviewer_prompt(
                prof,
                charter,
                pkg,
                screening,
                lit_brief,
                desk_triage,
                reviewer_reports,
                mode=mode,
                include_inline_text=False,
            )
            + f"\n\nFILE & TOOL ACCESS RULE: Fact-check reviewer claims directly using `read_file` ONLY on files inside `{pkg.intake_dir}` "
            "(`extracted_manuscript_text.txt` and `submitted_manuscript.pdf`). "
            f"NEVER read, search, or list any path outside `{pkg.intake_dir}`, and NEVER call "
            "`run_command` (reason analytically).\n"
            "Return your complete Meta-Review & Decision Letter JSON via `finish`."
        )
        mp_path = state_dir / "stage4_meta_prompt.txt"
        mp_path.write_text(meta_prompt, encoding="utf-8")
        print(json.dumps({"meta_prompt_path": str(mp_path)}))
        return 0

    if step == "stage5":
        desk_triage = json.loads((out_dir / "desk_triage.json").read_text(encoding="utf-8"))
        lit_brief = CommunityLiteratureBrief.model_validate(
            json.loads((out_dir / "community_literature.json").read_text(encoding="utf-8"))
        )
        reviewer_reports = json.loads((state_dir / "reviewer_reports.json").read_text(encoding="utf-8"))
        meta_review = json.loads((state_dir / "meta_review.json").read_text(encoding="utf-8"))
        artifacts = EditorialRunArtifacts(
            backend_name="antigravity-panel-workflow",
            desk_triage=desk_triage,
            literature_brief=lit_brief,
            reviewer_reports=reviewer_reports,
            meta_review=meta_review,
            metadata={
                "workflow_script": "journal_panel_workflow.py",
                "reviewer_model": args.model or "inherit",
                "panel_size": len(reviewer_reports),
            },
        )
        saved = persist_editorial_outputs(out_dir, prof, pkg, screening, artifacts, mode=mode)
        out_payload = {
            "status": "COMPLETE",
            "journal": prof.name,
            "submission_id": pkg.submission_id,
            "editorial_decision": meta_review.get("editorial_decision"),
            "overall_score_5": meta_review.get("overall_score_5"),
            "decision_letter": str(saved["decision_letter"]),
            "editorial_summary": str(saved["editorial_summary"]),
            "community_literature": str(saved["community_literature_md"]),
            "output_dir": str(out_dir),
        }
        print(json.dumps(out_payload))
        return 0

    print(f"Unknown workflow-step: {step}", file=sys.stderr)
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="journal-reviewer",
        description=(
            "Journal-Affiliated Blind Peer-Review & Meta-Review Agent "
            "(zero prior paper knowledge + journal objectives + live community literature grounding)."
        ),
    )
    parser.add_argument(
        "--profiles-dir",
        default=None,
        help="Optional extra directory containing journal profile folders (<slug>/profile.json).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list-journals", help="List available journal profiles.")
    p_list.set_defaults(func=cmd_list_journals)

    p_show = sub.add_parser("show-journal", help="Display a journal profile and editorial charter.")
    p_show.add_argument("--journal", required=True, help="Journal slug (e.g., climate_services) or path.")
    p_show.set_defaults(func=cmd_show_journal)

    p_onb = sub.add_parser(
        "onboard",
        help="Automatically create a new JournalProfile from OpenAlex & CrossRef metadata.",
    )
    p_onb.add_argument("--name", default=None, help="Journal name (e.g., 'Water Resources Research').")
    p_onb.add_argument("--issn", default=None, help="Journal ISSN (e.g., '2405-8807').")
    p_onb.add_argument("--slug", default=None, help="Short slug for folder name (e.g., 'wrr').")
    p_onb.add_argument("--mission", default=None, help="Optional concise Aims & Scope statement.")
    p_onb.set_defaults(func=cmd_onboard)

    p_ref = sub.add_parser(
        "refresh-journal",
        help="Refresh live OpenAlex bibliometrics & recent literature for an existing journal profile.",
    )
    p_ref.add_argument("--journal", required=True, help="Journal slug or path.")
    p_ref.set_defaults(func=cmd_refresh_journal)

    p_scr = sub.add_parser("screen", help="Stage a blind submission PDF and run technical journal screening.")
    p_scr.add_argument("--journal", required=True, help="Target journal slug (e.g., climate_services).")
    p_scr.add_argument("--pdf", required=True, help="Submitted manuscript PDF path.")
    p_scr.add_argument("--supplement", default=None, help="Optional Supplementary Material PDF.")
    p_scr.add_argument("--highlights", default=None, help="Optional separate Highlights text/PDF file.")
    p_scr.add_argument("--cover-letter", default=None, help="Optional Cover Letter text/PDF file.")
    p_scr.add_argument("--out", default=None, help="Output directory for blind intake & screening.")
    p_scr.set_defaults(func=cmd_screen)

    p_lit = sub.add_parser(
        "literature",
        help="Run live OpenAlex & CrossRef community literature grounding for a submitted PDF.",
    )
    p_lit.add_argument("--journal", required=True, help="Target journal slug.")
    p_lit.add_argument("--pdf", required=True, help="Submitted manuscript PDF path.")
    p_lit.add_argument("--query", action="append", default=[], help="Optional custom search query (repeatable).")
    p_lit.add_argument("--per-query", type=int, default=5, help="Results per query (default 5).")
    p_lit.add_argument("--verify-dois", type=int, default=12, help="Max manuscript DOIs to verify (default 12).")
    p_lit.add_argument("--out", default=None, help="Output directory.")
    p_lit.set_defaults(func=cmd_literature)

    p_rev = sub.add_parser(
        "review",
        help="Run a full blind Journal Editorial Panel review & Associate Editor meta-review.",
    )
    p_rev.add_argument("--journal", required=True, help="Target journal slug (e.g., climate_services).")
    p_rev.add_argument("--pdf", required=True, help="Submitted manuscript PDF path.")
    p_rev.add_argument("--supplement", default=None, help="Optional Supplementary Material PDF.")
    p_rev.add_argument("--highlights", default=None, help="Optional separate Highlights file.")
    p_rev.add_argument("--cover-letter", default=None, help="Optional Cover Letter file.")
    p_rev.add_argument(
        "--mode",
        choices=["initial", "revision", "metareview"],
        default="initial",
        help="Review mode: initial blind review, R1/R2 revision re-review, or external metareview.",
    )
    p_rev.add_argument("--response-letter", default=None, help="Authors' point-by-point response (revision mode).")
    p_rev.add_argument("--prior-decision", default=None, help="Prior editorial decision letter (revision mode).")
    p_rev.add_argument(
        "--external-review",
        action="append",
        default=[],
        help="External reviewer report file (repeatable; useful for metareview mode).",
    )
    p_rev.add_argument(
        "--backend",
        choices=["auto", "local-gemini", "gemini-enterprise", "dry-run"],
        default="auto",
        help="Execution backend (default: auto).",
    )
    p_rev.add_argument("--model", default="gemini-2.5-pro", help="Gemini model for local-gemini backend.")
    p_rev.add_argument(
        "--skip-literature",
        action="store_true",
        help="Skip live OpenAlex/CrossRef network lookups (offline mode).",
    )
    p_rev.add_argument("--out", default=None, help="Output directory for editorial packet.")
    p_rev.set_defaults(func=cmd_review)

    p_ws = sub.add_parser(
        "workflow-step",
        help="Internal step helper for stdlib-only Antigravity run_workflow orchestration.",
    )
    p_ws.add_argument("--step", choices=["stage0", "stage2", "stage4", "stage5"], required=True)
    p_ws.add_argument("--out", required=True)
    p_ws.add_argument("--journal", default="climate_services")
    p_ws.add_argument("--mode", choices=["initial", "revision", "metareview"], default="initial")
    p_ws.add_argument("--pdf", default=None)
    p_ws.add_argument("--supplement", default=None)
    p_ws.add_argument("--highlights", default=None)
    p_ws.add_argument("--cover-letter", default=None)
    p_ws.add_argument("--response-letter", default=None)
    p_ws.add_argument("--prior-decision", default=None)
    p_ws.add_argument("--external-review", action="append", default=[])
    p_ws.add_argument("--skip-literature", action="store_true")
    p_ws.add_argument("--model", default="inherit")
    p_ws.set_defaults(func=cmd_workflow_step)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
