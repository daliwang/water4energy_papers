"""Antigravity run_workflow script mirroring DeepMind AI Co-Scientist's 4-stage review loop.

Stages (Pass 1):
  1. Generation    — Parallel domain reviewer agents, one per configured probe axis
  2. Reflection    — Adversarial Reflection agent verifies claims directly against .tex/.pdf
  3. Elo Ranking   — Parallel pairwise scientific tournament with deterministic Elo updates
  4. Meta-Review   — Evolution & Meta-Review synthesis written to co_scientist_review/

Pass 2 & Pass 3:
  Runs targeted Revision-Plan Evolution (Pass 2) or Post-Revision Re-Review (Pass 3).

Args:
  config_path (str): Path to paper's review_config.json (relative to repo root or absolute).
  pass_num (int): 1 (default), 2, or 3.
  changelog_path (str, optional): Revision changelog path for Pass 3.
"""

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path


def _update_elo(ra: float, rb: float, score_a: float, k: float = 32.0) -> tuple[float, float]:
    ea = 1.0 / (1.0 + math.pow(10.0, (rb - ra) / 400.0))
    eb = 1.0 - ea
    return round(ra + k * (score_a - ea), 2), round(rb + k * ((1.0 - score_a) - eb), 2)


def _resolve(raw: str, base: Path) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else (base / p).resolve()


def _extract_triage_json(md_text: str) -> list:
    blocks = re.findall(r"```json\s*(.*?)\s*```", md_text, flags=re.DOTALL | re.IGNORECASE)
    for blk in reversed(blocks):
        try:
            parsed = json.loads(blk)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
            return parsed
    return []


def _write_triage_readme(out_dir: Path, items: list) -> None:
    rows = [
        "| ID | Severity | Dest. | Co-Scientist Critique Summary | Section / Fig / Table | "
        "Triage (`Fix-Silent` / `Main-Text` / `Supplement-SI` / `Drop`) | Action / Notes | Status |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for it in items:
        summary = str(it.get("title") or it.get("summary", "")).replace("|", "/")[:100]
        loc = str(it.get("location", "")).replace("|", "/")[:42]
        dest = str(it.get("suggested_destination", "Main-Text")).replace("|", "/")[:16]
        action = str(it.get("notes") or it.get("recommended_action", "")).replace("|", "/")[:85]
        rows.append(
            f"| {it.get('id', '?')} | {it.get('severity', 'Major')} | `{dest}` | {summary} | {loc} | "
            f"`{it.get('triage', 'pending')}` | {action} | `{it.get('status', 'pending')}` |"
        )
    readme_text = (
        "# AI Co-Scientist Review Archive & Triage Log\n\n"
        "Review outputs automatically persisted by the Co-Scientist Paper Review Agent:\n\n"
        "- `pass1_critique.md` — Pass 1 Adversarial Peer Review & Vulnerability Tournament\n"
        "- `triage.json` — Structured Pass 1 critiques (set `triage` to `Fix-Silent`, `Main-Text`, `Supplement-SI`, or `Drop` before Pass 2)\n"
        "- `pass2_revision_plan.md` — Pass 2 Scientist-in-the-Loop Revision & Main-Text vs. SI Plan\n"
        "- `pass3_rereview.md` — Pass 3 Pre-Submission & Fresh-Reader De-Scar Re-Review\n"
        "- `REVIEW_HISTORY.md` — Append-only audit log of every review run\n\n"
        "---\n\n"
        "## Pass 1 Critique Triage Sheet\n\n"
        + "\n".join(rows)
        + "\n"
    )
    (out_dir / "README.md").write_text(readme_text, encoding="utf-8")


def _append_history(out_dir: Path, ts: str, event: str, details: str, files: list) -> None:
    hist = out_dir / "REVIEW_HISTORY.md"
    if not hist.is_file():
        hist.write_text(
            "# Co-Scientist Review History Log\n\n"
            "Automatically updated on every `audit`, `run`, `ingest`, or Antigravity workflow pass.\n\n"
            "| Timestamp (UTC) | Event | Details | Saved Files |\n"
            "|---|---|---|---|\n",
            encoding="utf-8",
        )
    fcell = ", ".join(f"`{f}`" for f in files)
    dcell = details.replace("|", "/").replace("\n", " ").strip()
    with hist.open("a", encoding="utf-8") as fh:
        fh.write(f"| `{ts}` | `{event}` | {dcell} | {fcell} |\n")


repo_root = Path(WORKSPACES[0]) if WORKSPACES else Path.cwd()
cfg_path = _resolve(
    args.get(
        "config_path",
        "odds_ladder_aies/climate_services_paper/co_scientist_review/review_config.json",
    ),
    repo_root,
)
pass_num = int(args.get("pass_num", 1))
cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
cfg_dir = cfg_path.parent
out_dir = _resolve(cfg["output_dir"], cfg_dir)
out_dir.mkdir(parents=True, exist_ok=True)

pdf_path = _resolve(cfg["manuscript"]["pdf_path"], cfg_dir)
tex_path = (
    _resolve(cfg["manuscript"]["tex_path"], cfg_dir)
    if cfg["manuscript"].get("tex_path")
    else None
)
bib_path = (
    _resolve(cfg["manuscript"]["bib_path"], cfg_dir)
    if cfg["manuscript"].get("bib_path")
    else None
)
audit_path = out_dir / "local_preflight_audit.json"
audit_summary = (
    audit_path.read_text(encoding="utf-8")[:3000]
    if audit_path.is_file()
    else "(No local pre-flight audit file found.)"
)

title = cfg["paper_title"]
journal = cfg["target_journal"]
constraints = "\n".join(f"- {c}" for c in cfg.get("hard_constraints", []))
seed_assets = "\n".join(f"- {s}" for s in cfg.get("seed_assets", []))
files_context = (
    f"Primary manuscript files to read directly using read_file:\n"
    f"- Compiled PDF: {pdf_path}\n"
    + (f"- LaTeX source: {tex_path}\n" if tex_path and tex_path.is_file() else "")
    + (f"- BibTeX file : {bib_path}\n" if bib_path and bib_path.is_file() else "")
)

critique_schema = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "id": {"type": "string"},
            "title": {"type": "string"},
            "severity": {"type": "string", "enum": ["Fatal", "Major", "Moderate"]},
            "classification": {"type": "string"},
            "suggested_destination": {
                "type": "string",
                "enum": ["Fix-Silent", "Main-Text", "Supplement-SI"],
            },
            "location": {"type": "string"},
            "critique": {"type": "string"},
            "decisive_evidence": {"type": "string"},
        },
        "required": [
            "title",
            "severity",
            "classification",
            "suggested_destination",
            "location",
            "critique",
            "decisive_evidence",
        ],
    },
}

stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
run_dir = out_dir / "runs" / f"{stamp}_pass{pass_num}_antigravity_workflow"
run_dir.mkdir(parents=True, exist_ok=True)

if pass_num == 1:
    axes = cfg.get("probe_axes", [])
    phase("1. Generation (Parallel Probe Axes)")
    log(f"Launching {len(axes)} parallel Generation reviewers for {cfg['paper_id']}...")

    gen_results = await parallel(
        list(enumerate(axes, start=1)),
        lambda pair: agent(
            prompt=(
                f"Co-Scientist Generation Agent (Axis {pair[0]}) for *{journal}*.\n\n"
                f"Manuscript: {title}\n{files_context}\n"
                f"Your assigned technical probe axis:\n{pair[1]}\n\n"
                f"Hard constraints (NEVER violate):\n{constraints}\n\n"
                "Instructions:\n"
                "1. Read the relevant sections, tables, and equations in the LaTeX/PDF files.\n"
                "2. Generate 2 to 3 concrete, verifiable, senior-reviewer critiques strictly on your axis.\n"
                "3. Cite exact section labels, line ranges, tables, or figures.\n"
                "4. Return your findings via finish matching the schema."
            ),
            schema=critique_schema,
            role=f"Generate Axis {pair[0]}",
            type_name="research",
        ),
    )

    candidates = []
    for idx, batch in enumerate(gen_results, start=1):
        for item in batch:
            item["axis"] = f"Axis {idx}"
            candidates.append(item)
    log(f"Generated {len(candidates)} candidate critiques across {len(axes)} axes.")

    phase("2. Adversarial Reflection")
    reflected = await agent(
        prompt=(
            f"Co-Scientist Reflection Agent auditing {len(candidates)} candidate critiques "
            f"against the real manuscript for *{journal}*.\n\n"
            f"{files_context}\n"
            f"Hard constraints (REJECT anything violating these):\n{constraints}\n\n"
            f"Local pre-flight audit:\n{audit_summary}\n\n"
            f"Candidate critiques JSON:\n{json.dumps(candidates, indent=2)}\n\n"
            "Instructions:\n"
            "1. Cross-check each candidate critique against the actual manuscript files.\n"
            "2. Drop false alarms, duplicate points, or out-of-scope suggestions.\n"
            "3. Deduplicate and sharpen the surviving critiques into 8 to 10 distinct, "
            "high-signal critiques with IDs C1..Ck.\n"
            "4. Return the filtered list via finish."
        ),
        schema=critique_schema,
        role="Reflection Auditor",
        type_name="research",
    )

    for i, item in enumerate(reflected, start=1):
        item["id"] = item.get("id") or f"C{i}"
    log(f"Reflection kept {len(reflected)} verified critiques.")

    phase("3. Elo Pairwise Ranking Tournament")
    ratings = {item["id"]: 1500.0 for item in reflected}
    debates = []
    verdict_schema = {
        "type": "object",
        "properties": {
            "winner": {"type": "string", "enum": ["A", "B", "TIE"]},
            "rationale": {"type": "string"},
        },
        "required": ["winner", "rationale"],
    }

    for r_idx in range(1, 3):
        ordered = sorted(reflected, key=lambda x: ratings[x["id"]], reverse=True)
        matchups = [
            (ordered[i], ordered[i + 1]) for i in range(0, len(ordered) - 1, 2)
        ]
        verdicts = await parallel(
            matchups,
            lambda m: agent(
                prompt=(
                    f"Co-Scientist Ranking Judge (Round {r_idx}) for *{journal}*.\n"
                    "Compare Critique A vs Critique B on: (a) severity to core scientific "
                    "conclusions, (b) probability a senior reviewer raises it, and "
                    "(c) concrete verifiability against the manuscript.\n\n"
                    f"Critique A:\n{json.dumps(m[0], indent=2)}\n\n"
                    f"Critique B:\n{json.dumps(m[1], indent=2)}\n\n"
                    "Pick winner ('A', 'B', or 'TIE') with a crisp 1-2 sentence rationale."
                ),
                schema=verdict_schema,
                role=f"Judge R{r_idx} {m[0]['id']}v{m[1]['id']}",
                type_name="research",
                model="flash",
            ),
        )
        for (a, b), v in zip(matchups, verdicts):
            w = v["winner"]
            score_a = 1.0 if w == "A" else (0.0 if w == "B" else 0.5)
            ra, rb = _update_elo(ratings[a["id"]], ratings[b["id"]], score_a)
            ratings[a["id"]], ratings[b["id"]] = ra, rb
            debates.append(
                {
                    "round": r_idx,
                    "a": a["id"],
                    "b": b["id"],
                    "winner": w,
                    "rationale": v["rationale"],
                    "elo_after": {a["id"]: ra, b["id"]: rb},
                }
            )

    ranked = sorted(reflected, key=lambda x: ratings[x["id"]], reverse=True)
    for item in ranked:
        item["elo"] = ratings[item["id"]]
    log("Top 3 by Elo: " + ", ".join(f"{x['id']} ({x['elo']})" for x in ranked[:3]))

    phase("4. Evolution & Meta-Review")
    meta_md = await agent(
        prompt=(
            f"Co-Scientist Evolution & Meta-Review Agent for *{journal}*.\n"
            f"Manuscript: {title}\n{files_context}\n"
            f"Hard constraints:\n{constraints}\n\n"
            f"Elo-ranked critiques:\n{json.dumps(ranked, indent=2)}\n\n"
            f"Tournament debate traces:\n{json.dumps(debates, indent=2)}\n\n"
            "Write a clean, authoritative Pass 1 Markdown report containing:\n"
            "## 1. Ranked Substantive Critiques (highest Elo first, include Elo score, severity, "
            "classification, suggested_destination [Fix-Silent | Main-Text | Supplement-SI], "
            "exact section/figure/table, technical critique, minimum decisive evidence)\n"
            "## 2. Vulnerable Claims in Abstract & Highlights (exact quotes + calibrated guidance)\n"
            "## 3. Literature Gaps to Independently Verify\n"
            "## 4. Machine-Readable Triage JSON Block (fenced ```json list with keys: "
            "id, title, severity, classification, suggested_destination, location, summary, recommended_action).\n"
            "Anti-bloat rule: tag pipeline/data bugs as `Fix-Silent` (fix quietly without narrating the broken draft) "
            "and defensive sensitivity sweeps as `Supplement-SI` so the main paper stays crisp.\n"
            "Return the full Markdown document via finish."
        ),
        schema={"type": "string"},
        role="Meta-Review Synthesizer",
        type_name="research",
    )

    elo_by_id = {x["id"]: x["elo"] for x in ranked}
    dest_by_id = {x["id"]: x.get("suggested_destination", "Main-Text") for x in ranked}
    parsed_triage = _extract_triage_json(meta_md)
    if parsed_triage:
        triage_norm = [
            {
                "id": x.get("id", f"C{i}"),
                "title": x.get("title", ""),
                "severity": x.get("severity", "Major"),
                "classification": x.get("classification", ""),
                "suggested_destination": x.get(
                    "suggested_destination", dest_by_id.get(x.get("id", ""), "Main-Text")
                ),
                "location": x.get("location", ""),
                "summary": x.get("summary", x.get("title", "")),
                "recommended_action": x.get("recommended_action", ""),
                "elo": elo_by_id.get(x.get("id", ""), 1500.0),
                "triage": "pending",
                "notes": "",
                "status": "pending",
            }
            for i, x in enumerate(parsed_triage, start=1)
        ]
    else:
        triage_norm = [
            {
                "id": x["id"],
                "title": x["title"],
                "severity": x["severity"],
                "classification": x["classification"],
                "suggested_destination": x.get("suggested_destination", "Main-Text"),
                "location": x["location"],
                "summary": x["critique"][:240],
                "recommended_action": x["decisive_evidence"],
                "elo": x["elo"],
                "triage": "pending",
                "notes": "",
                "status": "pending",
            }
            for x in ranked
        ]

    (run_dir / "report.md").write_text(meta_md + "\n", encoding="utf-8")
    (run_dir / "traces.json").write_text(
        json.dumps({"ranked_critiques": ranked, "debates": debates}, indent=2) + "\n",
        encoding="utf-8",
    )
    (out_dir / "pass1_critique.md").write_text(meta_md + "\n", encoding="utf-8")
    (out_dir / "triage.json").write_text(
        json.dumps(triage_norm, indent=2) + "\n", encoding="utf-8"
    )
    _write_triage_readme(out_dir, triage_norm)
    _append_history(
        out_dir,
        stamp,
        "workflow-pass1",
        f"antigravity_workflow: {len(candidates)} generated -> {len(ranked)} ranked",
        ["pass1_critique.md", "triage.json", "README.md", f"runs/{run_dir.name}/traces.json"],
    )
    log(f"Saved Pass 1 report -> {out_dir / 'pass1_critique.md'}, triage -> {out_dir / 'triage.json'}, README.md, and REVIEW_HISTORY.md")
    print(f"PASS1_COMPLETE: {len(ranked)} critiques ranked. Output: {out_dir / 'pass1_critique.md'}")

elif pass_num == 2:
    phase("Pass 2: Revision & Sensitivity-Test Evolution")
    triage_path = out_dir / "triage.json"
    triage = (
        json.loads(triage_path.read_text(encoding="utf-8"))
        if triage_path.is_file()
        else []
    )
    pass1_md = (
        (out_dir / "pass1_critique.md").read_text(encoding="utf-8")[:6000]
        if (out_dir / "pass1_critique.md").is_file()
        else ""
    )
    plan_md = await agent(
        prompt=(
            f"Co-Scientist Pass 2 Evolution & Revision Planner for *{journal}*.\n"
            f"Manuscript: {title}\n{files_context}\n"
            f"Triaged critiques JSON:\n{json.dumps(triage, indent=2)}\n\n"
            f"Local seed assets available:\n{seed_assets}\n\n"
            f"Hard constraints:\n{constraints}\n\n"
            f"Pass 1 excerpt:\n{pass1_md}\n\n"
            "For every kept critique (triage in Fix-Silent/Main-Text/Supplement-SI, or legacy Fix/Diagnostic/Reframe/keep, "
            "or top items if pending), design and prioritize by Impact-to-Effort ratio:\n"
            "1. Exact local-CPU diagnostic/sensitivity experiment (inputs, null, test, pass/fail criterion).\n"
            "2. Strict placement discipline: `Fix-Silent` repairs the pipeline quietly with ZERO narration of prior-draft bugs; "
            "`Supplement-SI` places full sensitivity tables/sweeps in Supplementary Material with at most a one-clause pointer in main text; "
            "only `Main-Text` modifies core tables/figures/narrative.\n"
            "3. Exact narrative calibration in natural domain prose (no staccato disclaimer lists, no leaked C1..C10 tags, ≤ 35–40 unique acronyms).\n"
            "Return the complete Markdown revision blueprint via finish."
        ),
        schema={"type": "string"},
        role="Pass 2 Revision Planner",
        type_name="research",
    )
    (run_dir / "report.md").write_text(plan_md + "\n", encoding="utf-8")
    (out_dir / "pass2_revision_plan.md").write_text(plan_md + "\n", encoding="utf-8")
    _append_history(
        out_dir,
        stamp,
        "workflow-pass2",
        f"antigravity_workflow: revision blueprint for {len(triage)} triaged critiques",
        ["pass2_revision_plan.md", f"runs/{run_dir.name}/report.md"],
    )
    log(f"Saved Pass 2 revision plan -> {out_dir / 'pass2_revision_plan.md'} and updated REVIEW_HISTORY.md")
    print(f"PASS2_COMPLETE: {out_dir / 'pass2_revision_plan.md'}")

elif pass_num == 3:
    phase("Pass 3: Pre-Submission Re-Review")
    cl_raw = args.get("changelog_path", "")
    changelog = (
        _resolve(cl_raw, repo_root).read_text(encoding="utf-8")
        if cl_raw and _resolve(cl_raw, repo_root).is_file()
        else "(Inspect revised manuscript directly.)"
    )
    pass1_md = (
        (out_dir / "pass1_critique.md").read_text(encoding="utf-8")[:6000]
        if (out_dir / "pass1_critique.md").is_file()
        else ""
    )
    rereview_md = await agent(
        prompt=(
            f"Co-Scientist Pass 3 Pre-Submission Re-Reviewer for *{journal}*.\n"
            f"Manuscript: {title}\n{files_context}\n"
            f"Changelog:\n{changelog}\n\n"
            f"Prior Pass 1 critiques:\n{pass1_md}\n\n"
            f"Hard constraints:\n{constraints}\n\n"
            "Verify point-by-point whether each prior critique is resolved, check numerical and "
            "period consistency across Highlights, Abstract, Tables, Figures, Main Text, and Supplementary Material, "
            "AND perform a Fresh-Reader De-Scar audit: flag any narrated prior-draft bugs, obsolete straw-man models, "
            "redundant metrics/composites, acronym overload (>35–40), or leaked review tags (C1–C10) in text or figures. "
            "List any remaining deal-breakers before submission. Return Markdown via finish."
        ),
        schema={"type": "string"},
        role="Pass 3 Re-Reviewer",
        type_name="research",
    )
    (run_dir / "report.md").write_text(rereview_md + "\n", encoding="utf-8")
    (out_dir / "pass3_rereview.md").write_text(rereview_md + "\n", encoding="utf-8")
    _append_history(
        out_dir,
        stamp,
        "workflow-pass3",
        "antigravity_workflow: post-revision pre-submission re-review",
        ["pass3_rereview.md", f"runs/{run_dir.name}/report.md"],
    )
    log(f"Saved Pass 3 re-review -> {out_dir / 'pass3_rereview.md'} and updated REVIEW_HISTORY.md")
    print(f"PASS3_COMPLETE: {out_dir / 'pass3_rereview.md'}")
else:
    raise ValueError(f"Unsupported pass_num={pass_num}; expected 1, 2, or 3.")
