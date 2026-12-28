"""Command-line interface for the unified 8-phase Paper Lifecycle Pipeline."""

from __future__ import annotations

import argparse
import filecmp
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

from tools.paper_pipeline.bib_verify import audit_bib_file, fetch_doi_metadata, format_bibtex_entry
from tools.paper_pipeline.gates import REPO_ROOT, run_all_gates
from tools.paper_pipeline.manifest import (
    PIPELINE_PHASES,
    PaperManifest,
    PaperPaths,
    VersionRecord,
    load_manifest,
    save_manifest,
)
from tools.paper_pipeline.packager import build_submission_package

WORKSPACE_SKILLS_DIR = REPO_ROOT / ".agents" / "skills"
GLOBAL_SKILLS_DIR = Path.home() / ".gemini" / "config" / "skills"
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


def _cmd_init(args: argparse.Namespace) -> int:
    paper_dir = Path(args.dir).expanduser().resolve()
    paper_dir.mkdir(parents=True, exist_ok=True)
    (paper_dir / "manuscript_v1").mkdir(exist_ok=True)
    (paper_dir / "figures_v1").mkdir(exist_ok=True)
    (paper_dir / "scripts").mkdir(exist_ok=True)
    (paper_dir / "co_scientist_review").mkdir(exist_ok=True)

    manifest_path = paper_dir / "paper_manifest.json"
    if manifest_path.exists() and not args.force:
        print(f"ERROR: {manifest_path} already exists (pass --force to overwrite).", file=sys.stderr)
        return 1

    mf = PaperManifest(
        paper_id=args.paper_id,
        paper_title=args.title,
        target_journal=args.journal,
        journal_display_name=args.journal_name or args.journal.replace("_", " ").title(),
        git_branch=args.branch or f"feat/dali/{args.paper_id}",
        active_version="v1",
        current_phase=0,
        paths=PaperPaths(
            manuscript_tex=f"manuscript_v1/{args.paper_id}_main_v1.tex",
            manuscript_pdf=f"manuscript_v1/{args.paper_id}_main_v1.pdf",
            bib_file="manuscript_v1/references_v1.bib",
            figures_dir="figures_v1",
            supplement_tex=f"manuscript_v1/{args.paper_id}_supplement_v1.tex",
            supplement_pdf="manuscript_v1/Supplementary_Material.pdf",
            submission_package_dir="submission_package_v1",
            coscientist_config="co_scientist_review/review_config.json",
        ),
        version_history=[
            VersionRecord(version="v1", date=str(date.today()), summary="Initial scaffolded draft")
        ],
    )
    save_manifest(mf, manifest_path)

    scope_tpl = TEMPLATES_DIR / "SCOPE_CONTRACT.template.md"
    scope_dst = paper_dir / "SCOPE_CONTRACT.md"
    if scope_tpl.is_file() and (not scope_dst.exists() or args.force):
        txt = scope_tpl.read_text(encoding="utf-8")
        txt = txt.replace("{{PAPER_ID}}", args.paper_id).replace("{{PAPER_TITLE}}", args.title).replace("{{TARGET_JOURNAL}}", mf.journal_display_name)
        scope_dst.write_text(txt, encoding="utf-8")

    print(f"Initialized paper pipeline workspace -> {paper_dir}")
    print(f"  Manifest:       {manifest_path}")
    print(f"  Scope Contract: {scope_dst}")
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    mf, base_dir = load_manifest(args.manifest)
    print(f"=== Paper Pipeline Status: {mf.paper_id} ({mf.active_version}) ===")
    print(f"  Title:         {mf.paper_title}")
    print(f"  Journal:       {mf.journal_display_name} ({mf.target_journal})")
    print(f"  Branch:        {mf.git_branch or '(unset)'}")
    print(f"  Blind rounds:  {mf.blind_review_rounds_completed}/{mf.max_blind_review_rounds}")
    print(f"  Human gates:   {mf.gate_status}")
    print("\n  Lifecycle Phases:")
    for idx, label in PIPELINE_PHASES:
        mark = "[x]" if idx < mf.current_phase else ("[*]" if idx == mf.current_phase else "[ ]")
        print(f"    {mark} Phase {idx}: {label}")
    if mf.version_history:
        print("\n  Version History:")
        for vr in mf.version_history:
            dec = f" | blind={vr.blind_decision} ({vr.blind_score}/5)" if vr.blind_decision else ""
            print(f"    - {vr.version:4s} ({vr.date}): {vr.summary}{dec}")
    return 0


def _cmd_gate(args: argparse.Namespace) -> int:
    mf, base_dir = load_manifest(args.manifest)
    rep = run_all_gates(mf, base_dir, write_report=not args.no_write)
    print(f"=== Deterministic Release Gates: {rep.paper_id} ({rep.active_version}) ===")
    for g in rep.gates:
        icon = "PASS" if g.passed else "FAIL"
        print(f"  [{icon}] {g.name:20s}: {g.summary}")
    print(f"\nOverall: {'ALL GATES PASSED' if rep.all_passed else 'GATES FAILED'}")
    return 0 if rep.all_passed else 1


def _cmd_bib_verify(args: argparse.Namespace) -> int:
    if args.fetch_doi:
        key, doi = args.fetch_doi.split("=", 1) if "=" in args.fetch_doi else ("ref_key", args.fetch_doi)
        meta = fetch_doi_metadata(doi)
        entry = format_bibtex_entry(key.strip(), meta)
        print(f"% Fetched via {meta['source']} for {meta['doi']}")
        print(entry)
        if args.append and args.bib:
            p = Path(args.bib).expanduser().resolve()
            p.write_text(p.read_text(encoding="utf-8").rstrip() + "\n\n" + entry + "\n", encoding="utf-8")
            print(f"Appended {key} to {p}")
        return 0

    res = audit_bib_file(args.bib, check_network=args.check_network, strict_ascii=args.strict_ascii)
    print(f"=== BibTeX Audit: {res.bib_path} ({res.entry_count} entries) ===")
    print(f"  Duplicate keys:     {res.duplicate_keys}")
    print(f"  Missing fields:     {res.missing_fields}")
    print(f"  TeX-unsafe lines:   {len(res.tex_unsafe_lines)}")
    print(f"  Non-ASCII warnings: {len(res.non_ascii_lines)}")
    print(f"  DOI check errors:   {len(res.doi_failures)}")
    return 0 if res.ok else 1


def _cmd_promote(args: argparse.Namespace) -> int:
    mf, base_dir = load_manifest(args.manifest)
    cur_v = mf.active_version
    m = re.match(r"^v(\d+)$", cur_v)
    if not m:
        print(f"ERROR: active_version {cur_v!r} does not match v<N>.", file=sys.stderr)
        return 1
    next_v = f"v{int(m.group(1)) + 1}"

    old_m_dir = (base_dir / f"manuscript_{cur_v}").resolve()
    new_m_dir = (base_dir / f"manuscript_{next_v}").resolve()
    old_f_dir = (base_dir / f"figures_{cur_v}").resolve()
    new_f_dir = (base_dir / f"figures_{next_v}").resolve()

    if new_m_dir.exists():
        print(f"ERROR: Target directory {new_m_dir} already exists.", file=sys.stderr)
        return 1

    if args.dry_run:
        print(f"[dry-run] Would promote {cur_v} -> {next_v}: {new_m_dir.name}, {new_f_dir.name}")
        return 0

    new_m_dir.mkdir(parents=True)
    for item in old_m_dir.iterdir():
        if item.is_file() and item.suffix in {".tex", ".bib"}:
            dst_name = item.name.replace(f"_{cur_v}", f"_{next_v}")
            txt = item.read_text(encoding="utf-8")
            txt = txt.replace(f"../figures_{cur_v}/", f"../figures_{next_v}/")
            txt = txt.replace(f"references_{cur_v}", f"references_{next_v}")
            (new_m_dir / dst_name).write_text(txt, encoding="utf-8")

    if old_f_dir.is_dir() and not new_f_dir.exists():
        shutil.copytree(old_f_dir, new_f_dir)

    for pdir in (f"manuscript_{cur_v}", f"figures_{cur_v}", f"submission_package_{cur_v}"):
        if (base_dir / pdir).exists() and pdir not in mf.non_destructive_protected_dirs:
            mf.non_destructive_protected_dirs.append(pdir)

    mf.active_version = next_v
    mf.paths.manuscript_tex = mf.paths.manuscript_tex.replace(cur_v, next_v)
    mf.paths.manuscript_pdf = mf.paths.manuscript_pdf.replace(cur_v, next_v)
    mf.paths.bib_file = mf.paths.bib_file.replace(cur_v, next_v)
    mf.paths.figures_dir = f"figures_{next_v}"
    if mf.paths.supplement_tex:
        mf.paths.supplement_tex = mf.paths.supplement_tex.replace(cur_v, next_v)
    if mf.paths.supplement_pdf:
        mf.paths.supplement_pdf = mf.paths.supplement_pdf.replace(f"manuscript_{cur_v}", f"manuscript_{next_v}")
    mf.paths.submission_package_dir = f"submission_package_{next_v}"
    mf.version_history.append(
        VersionRecord(version=next_v, date=str(date.today()), summary=args.reason or f"Non-destructive promotion from {cur_v}")
    )
    save_manifest(mf, args.manifest)
    print(f"Promoted {cur_v} -> {next_v} non-destructively (protected {cur_v} in manifest).")
    return 0


def _cmd_package(args: argparse.Namespace) -> int:
    mf, base_dir = load_manifest(args.manifest)
    out = build_submission_package(mf, base_dir, run_compile_test=not args.skip_compile, dry_run=args.dry_run)
    print(json.dumps(out, indent=2))
    return 0


def _dir_trees_equal(dir_a: Path, dir_b: Path) -> tuple[bool, list[str]]:
    diffs: list[str] = []
    if not dir_b.is_dir():
        return False, [f"Missing directory: {dir_b}"]
    cmp = filecmp.dircmp(dir_a, dir_b, ignore=["__pycache__", ".DS_Store"])
    for fn in cmp.left_only:
        diffs.append(f"Only in workspace: {dir_a.name}/{fn}")
    for fn in cmp.right_only:
        diffs.append(f"Only in global: {dir_b.name}/{fn}")
    for fn in cmp.diff_files:
        diffs.append(f"Differs: {dir_a.name}/{fn}")
    for sub_name, sub_cmp in cmp.subdirs.items():
        ok_s, sub_d = _dir_trees_equal(dir_a / sub_name, dir_b / sub_name)
        if not ok_s:
            diffs.extend(sub_d)
    return len(diffs) == 0, diffs


def _cmd_sync_skills(args: argparse.Namespace) -> int:
    ws_skills = sorted(p for p in WORKSPACE_SKILLS_DIR.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())
    all_diffs: list[str] = []
    for sk in ws_skills:
        dst = GLOBAL_SKILLS_DIR / sk.name
        ok, diffs = _dir_trees_equal(sk, dst)
        if ok:
            print(f"  [SYNCED] {sk.name}")
        elif args.check:
            print(f"  [DRIFT ] {sk.name}: {diffs}")
            all_diffs.extend(diffs)
        else:
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(sk, dst, ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
            print(f"  [COPIED] {sk.name} -> {dst}")
    return 1 if (args.check and all_diffs) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="paper-pipeline", description="Unified 8-phase Scientific Paper Lifecycle Pipeline")
    sub = p.add_subparsers(dest="command", required=True)

    sp_init = sub.add_parser("init", help="Scaffold a new paper workspace with paper_manifest.json & SCOPE_CONTRACT.md")
    sp_init.add_argument("--dir", required=True)
    sp_init.add_argument("--paper-id", required=True)
    sp_init.add_argument("--title", required=True)
    sp_init.add_argument("--journal", default="climate_services")
    sp_init.add_argument("--journal-name", default="")
    sp_init.add_argument("--branch", default="")
    sp_init.add_argument("--force", action="store_true")
    sp_init.set_defaults(func=_cmd_init)

    sp_st = sub.add_parser("status", help="Show 8-phase lifecycle status for a paper manifest")
    sp_st.add_argument("--manifest", required=True)
    sp_st.set_defaults(func=_cmd_status)

    sp_gt = sub.add_parser("gate", help="Run all 6 deterministic release gates")
    sp_gt.add_argument("--manifest", required=True)
    sp_gt.add_argument("--no-write", action="store_true")
    sp_gt.set_defaults(func=_cmd_gate)

    sp_bib = sub.add_parser("bib-verify", help="Audit BibTeX hygiene or fetch verified DOI metadata (CrossRef -> OpenAlex)")
    sp_bib.add_argument("--bib", default="")
    sp_bib.add_argument("--check-network", action="store_true")
    sp_bib.add_argument("--strict-ascii", action="store_true")
    sp_bib.add_argument("--fetch-doi", default="", help="Format: key=10.xxxx/... or 10.xxxx/...")
    sp_bib.add_argument("--append", action="store_true")
    sp_bib.set_defaults(func=_cmd_bib_verify)

    sp_pr = sub.add_parser("promote", help="Non-destructively promote manuscript_vN -> v(N+1)")
    sp_pr.add_argument("--manifest", required=True)
    sp_pr.add_argument("--reason", default="")
    sp_pr.add_argument("--dry-run", action="store_true")
    sp_pr.set_defaults(func=_cmd_promote)

    sp_pk = sub.add_parser("package", help="Build standardized submission_package_vN + flat-zip compile check")
    sp_pk.add_argument("--manifest", required=True)
    sp_pk.add_argument("--skip-compile", action="store_true")
    sp_pk.add_argument("--dry-run", action="store_true")
    sp_pk.set_defaults(func=_cmd_package)

    sp_sy = sub.add_parser("sync-skills", help="Check or mirror workspace .agents/skills/* to ~/.gemini/config/skills/")
    sp_sy.add_argument("--check", action="store_true")
    sp_sy.set_defaults(func=_cmd_sync_skills)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
