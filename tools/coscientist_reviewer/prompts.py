"""Structured Research Goal prompt builders for Co-Scientist Passes 1, 2, and 3."""

from __future__ import annotations

import json
from typing import Any

from .config import ReviewConfig
from .manuscript import ManuscriptBundle


def _format_bullets(items: list[str], numbered: bool = False) -> str:
    if not items:
        return "- (None specified)"
    if numbered:
        return "\n".join(f"{i}. {item}" for i, item in enumerate(items, start=1))
    return "\n".join(f"- {item}" for item in items)


def build_pass1_research_goal(
    cfg: ReviewConfig,
    bundle: ManuscriptBundle,
    audit_findings: dict[str, Any] | None = None,
) -> str:
    """Build Pass 1 Adversarial Peer Review & Vulnerability Tournament Research Goal."""
    sections_summary = (
        "\n".join(f"  - {s}" for s in bundle.tex_sections[:25])
        if bundle.tex_sections
        else "  - (See attached PDF)"
    )
    audit_block = ""
    if audit_findings:
        issue_count = len(audit_findings.get("issues", []))
        audit_block = (
            f"\nAutomated local pre-flight check summary ({issue_count} flagged item(s)):\n"
            f"{json.dumps(audit_findings.get('issues', []), indent=2)}\n"
        )

    return f"""Research Goal (Pass 1 — Adversarial Peer Review & Vulnerability Tournament):
Conduct a rigorous, adversarial pre-submission peer review of the manuscript below
targeting *{cfg.target_journal}*.

Manuscript metadata:
- Title: {bundle.title}
- Pages: {bundle.pdf_pages} | PDF SHA256: {bundle.pdf_sha256[:12]}
- Figures: {', '.join(bundle.figure_labels) or 'see PDF'}
- Tables: {', '.join(bundle.table_labels) or 'see PDF'}
- Structure:
{sections_summary}
{audit_block}
Objective:
Use multi-agent Generation, adversarial Reflection, and pairwise Tournament Ranking
to discover, debate, and rank the most consequential scientific, statistical,
methodological, and decision-utility weaknesses that could cause rejection or
major revision at *{cfg.target_journal}*.

Priority technical areas to probe deeply:
{_format_bullets(cfg.probe_axes, numbered=True)}

Evaluation criteria for ranking critiques:
Rank objections by:
  (a) Severity to the manuscript's core scientific conclusions,
  (b) Likelihood that a senior *{cfg.target_journal}* reviewer raises the point, and
  (c) Concrete verifiability against specific sections, figures, or tables.
Exclude purely stylistic copyedits.

Hard constraints (DO NOT propose any of the following):
{_format_bullets(cfg.hard_constraints, numbered=False)}

Required output format (Markdown):
## 1. Ranked Top 10 Substantive Critiques
For each critique (C1 .. C10, highest severity first), provide:
- **ID & Title** (e.g., `C1 — ...`)
- **Severity**: `Fatal` | `Major` | `Moderate`
- **Classification**: `Potential Error/Leakage` | `Missing Diagnostic/Validation` | `Benchmark Asymmetry` | `Claim/Framing Overreach`
- **Suggested Destination**: `Fix-Silent` (repair bug quietly without narrating broken draft) | `Main-Text` (changes core claim/table/figure) | `Supplement-SI` (defensive sensitivity sweep for reviewers)
- **Exact Location**: Section / Figure / Table / Page
- **Technical Critique**: Precise reasoning and why a senior reviewer will care
- **Minimum Decisive Evidence to Resolve**: Exact test, check, or claim calibration

## 2. Vulnerable Claims in Abstract & Highlights
Quote exact claims in the Abstract or Highlights most vulnerable to reviewer pushback
and give calibrated replacement guidance.

## 3. Literature Gaps to Verify
List missing foundational or recent references worth checking (topic relevance only;
authors will independently verify all DOIs and citations).

## 4. Machine-Readable Triage JSON Block
End with a fenced ```json block containing a list of objects with keys:
`id`, `title`, `severity`, `classification`, `suggested_destination`, `location`, `summary`, `recommended_action`.
"""


def build_pass2_research_goal(
    cfg: ReviewConfig,
    bundle: ManuscriptBundle,
    triage_items: list[dict[str, Any]],
    pass1_summary: str = "",
) -> str:
    """Build Pass 2 Scientist-in-the-Loop Revision & Sensitivity-Test Plan Research Goal."""
    kept = [
        x for x in triage_items
        if str(x.get("triage", "")).lower()
        in {"fix-silent", "main-text", "supplement-si", "fix", "diagnostic", "reframe", "keep"}
    ]
    dropped = [
        x for x in triage_items
        if str(x.get("triage", "")).lower() in {"drop", "reject", "out-of-scope"}
    ]

    if not kept and triage_items:
        # Default to top high-severity items if user hasn't manually triaged yet
        kept = triage_items[:6]

    kept_lines = [
        f"{x.get('id', '?')} [{x.get('triage', 'keep')}] {x.get('title', x.get('summary', ''))} "
        f"({x.get('location', 'manuscript')}) — {x.get('notes', x.get('recommended_action', ''))}"
        for x in kept
    ]
    dropped_lines = [
        f"{x.get('id', '?')} — {x.get('title', '')}: {x.get('notes', 'dropped')}"
        for x in dropped
    ]

    supp_block = ""
    if bundle.supplementary_summaries:
        supp_block = (
            "\nStaged local validation / results assets available:\n"
            + "\n".join(
                f"- `{name}` ({meta.get('size_bytes', 0):,} bytes, keys={meta.get('top_level_keys', [])})"
                for name, meta in bundle.supplementary_summaries.items()
            )
            + "\n"
        )

    p1_excerpt = pass1_summary[:4000] if pass1_summary else "(See triaged items above)"

    return f"""Research Goal (Pass 2 — Scientist-in-the-Loop Revision & Sensitivity-Analysis Plan):
Based on Pass 1 review of *{bundle.title}* targeting *{cfg.target_journal}*, we have
triaged the critiques as follows:

### KEEP & RESOLVE:
{_format_bullets(kept_lines, numbered=True)}

### DROP (out of scope or verified non-issue):
{_format_bullets(dropped_lines, numbered=False)}

### Additional Local Seed Assets Already Available:
{_format_bullets(cfg.seed_assets, numbered=False)}
{supp_block}
### Pass 1 Context Excerpt:
{p1_excerpt}

Objective:
Generate, debate, and rank concrete, reviewer-proof revision actions for each kept
critique. Optimize for maximum scientific defensibility per unit effort.

For each kept critique, specify:
1. Exact diagnostic or sensitivity experiment to run on existing local data
   (inputs, control/null comparison, statistical test, pass/fail criterion).
2. Strict Main-Text vs. Supplement-SI vs. Fix-Silent placement discipline:
   - `Fix-Silent`: fix the bug cleanly without narrating the obsolete draft in main prose.
   - `Supplement-SI`: document full sensitivity sweeps/tables in Supplementary Material,
     referenced by at most a single clause in the main paper.
   - `Main-Text`: update only core claims, primary tables, or primary figures.
3. Exact claim-calibration or structural revision in Abstract, Methods, Results,
   Discussion, or Limitations — written in cohesive domain prose (NEVER robotic
   one-line "X is not Y" disclaimer lists, NEVER leaking internal C1–C10 tags).

Hard constraints:
{_format_bullets(cfg.hard_constraints, numbered=False)}

Output:
1. Prioritized Execution Table ordered by Impact-to-Effort ratio.
2. Detailed per-critique revision blueprint (Experiment Spec + Manuscript Edit Spec).
"""


def build_pass3_research_goal(
    cfg: ReviewConfig,
    bundle: ManuscriptBundle,
    changelog: str,
    prior_critiques: str = "",
) -> str:
    """Build Pass 3 Post-Revision Re-Review & Consistency Audit Research Goal."""
    return f"""Research Goal (Pass 3 — Pre-Submission Re-Review & Rebuttal Check):
Act as the same strict *{cfg.target_journal}* reviewer re-evaluating the revised
manuscript *{bundle.title}* (PDF SHA256: {bundle.pdf_sha256[:12]}).

### Summary of Revisions Made Since Pass 1:
{changelog or "(No changelog file supplied — inspect revised manuscript directly.)"}

### Prior Pass 1 Critiques to Verify:
{prior_critiques[:6000] or "(Verify all methodological, statistical, and framing claims.)"}

Objective:
1. Verify point-by-point whether each prior major critique is rigorously resolved.
2. Check internal consistency across Highlights, Abstract, Tables, Figures, Main Text,
   and Supplementary Material (dates, sample sizes, metric values, CIs, model definitions).
3. Perform a Fresh-Reader De-Scar & Complexity Audit: flag any narrated prior-draft bugs,
   obsolete straw-man models, redundant metrics/composites, acronym overload (>35–40),
   or leaked review IDs (C1–C10) in text, tables, or figure artwork.
4. Identify any remaining deal-breakers before journal submission to *{cfg.target_journal}*.

Hard constraints:
{_format_bullets(cfg.hard_constraints, numbered=False)}
"""
