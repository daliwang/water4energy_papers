"""Prompt builders for the blind Journal Editorial Panel (Desk Triage, Specialist Reviewers, Meta-Reviewer)."""

from __future__ import annotations

import json
from typing import Any

from .literature import format_literature_brief_markdown
from .models import (
    CommunityLiteratureBrief,
    JournalProfile,
    ReviewMode,
    ScreeningReport,
    SubmissionPackage,
)
from .registry import format_journal_profile_for_prompt

BLIND_ISOLATION_PREAMBLE = (
    "STRICT BLIND EDITORIAL ISOLATION CONTRACT:\n"
    "- You have ZERO pre-defined knowledge of this manuscript, its authors' internal drafts, "
    "source code, or repository history.\n"
    "- Base your evaluation EXCLUSIVELY on (1) the submitted manuscript package provided below, "
    "(2) the affiliated Journal Profile & Editorial Charter, and (3) verified scholarly literature "
    "from the Community Literature Brief (or canonical published papers you are certain exist).\n"
    "- NEVER inspect, reference, or speculate about any files outside the staged submission package.\n"
    "- NEVER invent DOIs, citations, or numbers not present in the manuscript or literature brief.\n"
)


def _format_screening_summary(screening: ScreeningReport) -> str:
    counts = screening.issue_counts()
    lines = [
        "## Editorial Office Automated Pre-Screening Summary (Objective Technical Facts)",
        f"- Pages: {screening.manuscript_pages} | Flags: {counts}",
        f"- Section Presence: {json.dumps(screening.section_presence)}",
        f"- Quantitative Readability/Complexity Metrics: {json.dumps(screening.metrics, indent=2)}",
    ]
    if screening.issues:
        lines.append("- Flagged Technical Observations:")
        for iss in screening.issues:
            lines.append(f"  - [{iss.severity.upper()}] ({iss.category}): {iss.message}")
    return "\n".join(lines)


def build_desk_triage_prompt(
    profile: JournalProfile,
    charter_md: str,
    pkg: SubmissionPackage,
    screening: ScreeningReport,
    mode: ReviewMode = "initial",
    *,
    include_inline_text: bool = True,
    max_text_chars: int = 85_000,
) -> str:
    """Stage 1 prompt: Handling Editor cold-reads submission, triages fit, designs queries & 3-reviewer panel."""
    journal_block = format_journal_profile_for_prompt(
        profile, charter_md, include_literature_snapshot=True
    )
    screen_block = _format_screening_summary(screening)

    extra_docs = ""
    if pkg.cover_letter_text:
        extra_docs += f"\n### Submitted Cover Letter\n{pkg.cover_letter_text[:6000]}\n"
    if pkg.highlights_text:
        extra_docs += f"\n### Submitted Highlights File\n{pkg.highlights_text[:2500]}\n"
    if mode == "revision" and pkg.prior_decision_text:
        extra_docs += f"\n### Prior Editorial Decision Letter\n{pkg.prior_decision_text[:10000]}\n"
    if mode == "revision" and pkg.response_letter_text:
        extra_docs += f"\n### Authors' Point-by-Point Response Letter\n{pkg.response_letter_text[:12000]}\n"

    manuscript_block = (
        f"\n================ SUBMITTED MANUSCRIPT TEXT (Page-Indexed) ================\n"
        f"{pkg.manuscript_text[:max_text_chars]}\n"
        if include_inline_text
        else (
            f"\nRead the staged submission files directly:\n"
            f"- Submitted Manuscript PDF: `{pkg.manuscript_pdf_path}`\n"
            f"- Extracted Text Reference: `{pkg.manuscript_text_path}`\n"
            + (
                f"- Submitted Supplement PDF: `{pkg.supplement_pdf_path}`\n"
                if pkg.supplement_pdf_path
                else ""
            )
        )
    )

    return f"""You are the **Handling Editor** for *{profile.name}* ({profile.publisher}).
You are performing a cold, blind editorial intake and desk-triage assessment (review mode: `{mode}`).

{BLIND_ISOLATION_PREAMBLE}

{journal_block}

{screen_block}
{extra_docs}
{manuscript_block}

## Your Handling-Editor Task
Read the submission carefully from first principles and return a single JSON object with keys:
1. `paper_summary`: object with `title`, `article_type_inferred`, `research_question`, `methods_and_data`, `headline_claims` (list of 3–5 concise claims), `stated_users_and_decisions`.
2. `desk_triage`: object with:
   - `verdict`: `"Send to Review"` | `"Borderline — Send to Review with Scope Warning"` | `"Desk Reject Candidate"`
   - `scope_alignment_summary`: 3–4 sentences explicitly linking the manuscript to *{profile.name}*'s Aims & Scope and objectives.
   - `desk_flags`: list of concrete editorial-office or scope concerns (empty list if none).
3. `community_search_queries`: list of **4 to 5 concise, high-precision scholarly search queries** (5–10 words each, plain keywords without Boolean punctuation) designed to retrieve (a) the closest papers already published in *{profile.name}* and (b) key competing/foundational works in the broader field so reviewers can objectively judge novelty and literature positioning.
4. `reviewer_panel`: list of **exactly 3 complementary blind specialist reviewers** tailored dynamically to THIS manuscript's actual domain, methodology, and journal-utility angle (drawing inspiration from the journal's archetype pool, but customized to what the paper actually does). Each reviewer object must have:
   - `reviewer_id`: `"R1"`, `"R2"`, `"R3"`
   - `role_title`: specific specialist title (e.g., `"Hydroclimatic & Reanalysis/Land-Memory Specialist"`)
   - `expertise_profile`: 1–2 sentences describing their academic/practitioner background
   - `primary_scrutiny_lens`: what this reviewer should probe most deeply from first principles
   - `key_questions_to_test`: list of 3–4 sharp, concrete scientific/methodological/utility questions derived directly from reading the submission.

Return ONLY valid JSON matching this schema.
"""


def build_specialist_reviewer_prompt(
    profile: JournalProfile,
    charter_md: str,
    pkg: SubmissionPackage,
    screening: ScreeningReport,
    literature_brief: CommunityLiteratureBrief,
    reviewer_spec: dict[str, Any],
    mode: ReviewMode = "initial",
    *,
    include_inline_text: bool = True,
    max_text_chars: int = 105_000,
) -> str:
    """Stage 3 prompt: Independent blind specialist reviewer with strong first-principles reasoning."""
    journal_block = format_journal_profile_for_prompt(
        profile, charter_md, include_literature_snapshot=False
    )
    lit_md = format_literature_brief_markdown(literature_brief)
    screen_block = _format_screening_summary(screening)

    rid = reviewer_spec.get("reviewer_id", "R1")
    role_title = reviewer_spec.get("role_title", "Specialist Peer Reviewer")
    expertise = reviewer_spec.get("expertise_profile", "")
    lens = reviewer_spec.get("primary_scrutiny_lens", "")
    questions = "\n".join(
        f"  {i}. {q}" for i, q in enumerate(reviewer_spec.get("key_questions_to_test", []), start=1)
    )

    revision_block = ""
    if mode == "revision":
        revision_block = (
            "\n## Revision Re-Review Context\n"
            "This is a **revised manuscript**. Evaluate both (a) whether the authors rigorously "
            "addressed the prior editorial/reviewer concerns (not merely cosmetic rewording), "
            "and (b) whether revisions introduced any new methodological issues, inconsistencies, "
            "or unnecessary narrative bloat.\n"
        )
        if pkg.prior_decision_text:
            revision_block += f"\n### Prior Editorial Decision\n{pkg.prior_decision_text[:10000]}\n"
        if pkg.response_letter_text:
            revision_block += f"\n### Authors' Response Letter\n{pkg.response_letter_text[:12000]}\n"

    supp_note = ""
    if pkg.supplement_text:
        supp_note = (
            f"\n### Submitted Supplementary Material ({pkg.supplement_pages} pages, excerpt)\n"
            f"{pkg.supplement_text[:25000]}\n"
            if include_inline_text
            else f"- Submitted Supplementary Material PDF: `{pkg.supplement_pdf_path}`\n"
        )

    highlights_note = (
        f"\n### Submitted Highlights\n{pkg.highlights_text[:2500]}\n"
        if pkg.highlights_text
        else ""
    )

    manuscript_block = (
        f"\n================ SUBMITTED MANUSCRIPT TEXT (Page-Indexed) ================\n"
        f"{pkg.manuscript_text[:max_text_chars]}\n"
        if include_inline_text
        else (
            f"\n## Staged Submission Files (ONLY files you may read)\n"
            f"- Submitted Manuscript PDF: `{pkg.manuscript_pdf_path}` (inspect pages, tables, and figures visually using `read_file`)\n"
            f"- Extracted Full Text: `{pkg.manuscript_text_path}`\n"
            + (
                f"- Submitted Supplement PDF: `{pkg.supplement_pdf_path}`\n"
                if pkg.supplement_pdf_path
                else ""
            )
        )
    )

    rubric_ids = ", ".join(r.id for r in profile.review_rubric)

    return f"""You are **{rid} ({role_title})**, an independent, anonymous peer reviewer invited by the editorial board of *{profile.name}* ({profile.publisher}).

{BLIND_ISOLATION_PREAMBLE}

## Your Specialist Assignment
- **Expertise:** {expertise}
- **Primary Scrutiny Lens:** {lens}
- **Initial Questions Flagged by Handling Editor (explore these AND any other major flaws you discover independently):**
{questions or "  1. Evaluate scientific soundness, novelty, and journal fit from first principles."}

{journal_block}

{lit_md}

{screen_block}
{highlights_note}
{revision_block}
{manuscript_block}
{supp_note}

## First-Principles Scientific Reasoning Protocol (Apply Rigorously)
Do NOT produce a generic, surface-level summary. Think like a top senior scientist and seasoned *{profile.name}* reviewer:
1. **Verify Logic, Math & Causal Alignment:** Check temporal causality, train/test separation and data leakage, effective sample size under autocorrelation/non-stationarity, circularity (e.g., validating a model against its own reanalysis or dependent product), multiple testing, and statistical significance vs. practical magnitude.
2. **Audit Internal Consistency Across the Paper:** Cross-check numbers, dates, sample sizes, model definitions, and claims between Abstract, Highlights, Practical Implications, Body Text, Tables, and Figures. Flag any discrepancy with exact page/table/figure citations.
3. **Evaluate Journal Objectives & Real-World Utility:** Judge whether the work truly fulfills *{profile.name}*'s mission (not merely academic modeling with a superficial application paragraph). Scrutinize the *Practical Implications* section, decision model assumptions, stakeholder realism, and transferability beyond the single study region.
4. **Position Against Live Community Literature:** Compare the submission's claimed novelty against the verified papers in the Community Literature Brief (citing exact DOIs where relevant) and identify genuine literature gaps or overclaimed novelty.
5. **Exercise Editorial Proportionality (Anti-Bloat Wisdom):**
   - Clearly separate **Major Comments** (issues that could genuinely change the conclusions, scientific validity, or editorial decision) from **Minor Comments** (clarity, framing, figure legibility, small checks).
   - Never demand gratuitous new experiments out of habit. For every requested analysis or clarification, specify the **minimum decisive evidence** needed and explicitly advise whether it belongs in the **Main Text** or **Supplementary Information** (or if overly dense existing text should be **trimmed/moved to SI** for readability!).

## Required Output Format (Return a single valid JSON object)
Return JSON with keys:
- `reviewer_id`: `"{rid}"`
- `role_title`: `"{role_title}"`
- `recommendation`: one of `"Accept"`, `"Minor Revision"`, `"Major Revision"`, `"Reject & Resubmit"`, `"Reject"`
- `confidence`: integer `1`–`5` (`5` = expert in exact topic/methods)
- `rubric_scores`: object mapping each rubric ID (`{rubric_ids}`) to an integer `1`–`5`
- `summary_and_journal_fit`: 1–2 concise paragraphs summarizing what the paper actually achieves and how well it fits *{profile.name}*
- `strengths`: list of 3–5 specific, grounded strengths (with exact sections/tables/figures)
- `major_comments`: list of objects (typically 3–6 truly consequential points), each with:
  - `id`: e.g. `"{rid}-M1"`
  - `title`: crisp title
  - `location`: exact Page / Section / Table / Figure
  - `category`: `"Scientific/Methodological Rigor"` | `"Statistical Inference"` | `"Journal Fit & Decision Utility"` | `"Novelty & Literature Positioning"` | `"Internal Consistency"` | `"Clarity & Main-Text Scope"`
  - `reasoning`: thorough first-principles scientific critique (grounded in exact manuscript details)
  - `minimum_decisive_resolution`: exact feasible test, fix, or calibration required
  - `recommended_placement`: `"Main-Text"` | `"Supplement-SI"` | `"Trim/Simplify"` | `"Reframe"`
- `minor_comments`: list of 3–8 concise, actionable minor comments (with exact Page / Section / Table / Figure)
- `literature_and_citation_notes`: list of verified community papers relevant to positioning/novelty or any citation concerns observed (never invent DOIs)
- `confidential_remarks_to_editor`: candid 3–5 sentence assessment for the Associate Editor regarding true novelty, revision feasibility, and whether you would recommend publication after revision.

Return ONLY valid JSON.
"""


def build_metareviewer_prompt(
    profile: JournalProfile,
    charter_md: str,
    pkg: SubmissionPackage,
    screening: ScreeningReport,
    literature_brief: CommunityLiteratureBrief,
    desk_triage: dict[str, Any],
    reviewer_reports: list[dict[str, Any]],
    mode: ReviewMode = "initial",
    *,
    include_inline_text: bool = True,
    max_text_chars: int = 80_000,
) -> str:
    """Stage 4 prompt: Senior Associate Editor / Meta-Reviewer synthesizes decision letter & adjudicates reviews."""
    journal_block = format_journal_profile_for_prompt(
        profile, charter_md, include_literature_snapshot=True
    )
    lit_md = format_literature_brief_markdown(literature_brief)
    screen_block = _format_screening_summary(screening)

    external_block = ""
    if pkg.external_reviews:
        chunks = [
            f"### {er['label']}\n{er['text'][:18000]}" for er in pkg.external_reviews
        ]
        external_block = "\n## External Reviewer Reports Provided to Meta-Reviewer\n" + "\n\n".join(chunks)

    revision_block = ""
    if mode == "revision":
        if pkg.prior_decision_text:
            revision_block += f"\n### Prior Editorial Decision Letter\n{pkg.prior_decision_text[:10000]}\n"
        if pkg.response_letter_text:
            revision_block += f"\n### Authors' Point-by-Point Response Letter\n{pkg.response_letter_text[:12000]}\n"

    manuscript_block = (
        f"\n================ SUBMITTED MANUSCRIPT TEXT (For Direct Fact-Checking) ================\n"
        f"{pkg.manuscript_text[:max_text_chars]}\n"
        if include_inline_text
        else (
            f"\n## Staged Submission Files (ONLY files you may read for fact-checking reviewers)\n"
            f"- Submitted Manuscript PDF: `{pkg.manuscript_pdf_path}`\n"
            f"- Extracted Full Text: `{pkg.manuscript_text_path}`\n"
            + (
                f"- Submitted Supplement PDF: `{pkg.supplement_pdf_path}`\n"
                if pkg.supplement_pdf_path
                else ""
            )
        )
    )

    rubric_ids = ", ".join(r.id for r in profile.review_rubric)

    return f"""You are a **Senior Associate Editor & Meta-Reviewer** for *{profile.name}* ({profile.publisher}).
Your responsibility is to synthesize an authoritative, fair, scientifically sharp **Meta-Review and Editorial Decision Letter** (mode: `{mode}`).

{BLIND_ISOLATION_PREAMBLE}

{journal_block}

{lit_md}

{screen_block}

## Handling Editor Desk Triage Output
```json
{json.dumps(desk_triage, indent=2)}
```

## Independent Blind Panel Reviewer Reports
```json
{json.dumps(reviewer_reports, indent=2)}
```
{external_block}
{revision_block}
{manuscript_block}

## Senior Associate Editor / Meta-Reviewer Mandate
Do NOT simply average or copy-paste the reviewers! Act like an outstanding journal editor:
1. **Independently Audit the Reviewers Against the Manuscript:** Fact-check every major claim made by Reviewers 1, 2, and 3 (and any external reviewers) directly against the submitted manuscript. If a reviewer misread a table/method, missed something the authors actually did, or demanded an unrealistic/scope-creeping experiment, **explicitly overrule or soften that demand** in your editorial guidance!
2. **Synthesize Consensus & Adjudicate Disagreements:** Clearly explain where the panel converged (high-confidence strengths and weaknesses) and where reviewers diverged—taking a clear, reasoned editorial stance on each disagreement grounded in *{profile.name}*'s aims and preferences.
3. **Calibrate an Honest Journal Decision:** Choose the editorial decision (`Accept`, `Minor Revision`, `Major Revision`, `Reject & Resubmit`, or `Reject`) strictly according to *{profile.name}*'s Decision Calibration thresholds. Do not inflate praise or default lazily to Major Revision if Minor Revision or Reject is warranted—justify the exact threshold.
4. **Provide Clear, Anti-Bloat Binding Editorial Guidance:** Group revision requirements into:
   - **Essential / Binding Conditions for Acceptance** (typically 3–5 concrete items that genuinely determine publishability),
   - **Recommended Improvements / Supplementary Material Routing** (items best placed in SI or addressed concisely without bloating main text),
   - **Reviewer Requests Explicitly Waived or Optional** (protecting authors from contradictory or over-broad reviewer scope creep!).
5. **Verify Literature & Editorial Polish:** Note any concrete verified literature links from the Community Literature Brief, and assess whether the manuscript's *Practical Implications*, readability, and complexity discipline serve *{profile.name}*'s dual scientific + practitioner readership.

## Required Output Format (Return a single valid JSON object)
Return JSON with keys:
- `editorial_decision`: `"Accept"` | `"Minor Revision"` | `"Major Revision"` | `"Reject & Resubmit"` | `"Reject"`
- `decision_confidence`: integer `1`–`5`
- `weighted_rubric_scores`: object mapping each rubric ID (`{rubric_ids}`) to a float `1.0`–`5.0` (editorial consensus, not blind average)
- `overall_score_5`: float `1.0`–`5.0` (weighted according to journal rubric weights)
- `executive_verdict`: 1 crisp paragraph explaining the editorial decision and core rationale
- `consensus_strengths`: list of 3–5 verified strengths
- `binding_revision_priorities`: list of objects (`priority`, `title`, `source_reviewers`, `rationale`, `required_action`, `target_placement` [`Main-Text`|`Supplement-SI`|`Trim/Simplify`|`Reframe`])
- `reviewer_disagreements_adjudicated`: list of objects (`topic`, `reviewer_positions`, `editorial_ruling`)
- `waived_or_softened_reviewer_requests`: list of objects (`reviewer_comment`, `reason_waived_or_scoped`) — empty list if none
- `literature_and_novelty_assessment`: paragraph grounding novelty against verified *{profile.name}* and broader field papers (with exact DOIs from the brief where applicable)
- `practical_implications_and_presentation_assessment`: paragraph assessing real-world utility for decision-makers, complexity discipline, and compliance with *{profile.name}* norms
- `formal_decision_letter_markdown`: a polished, ready-to-send formal journal decision letter from the Associate Editor of *{profile.name}* to the authors (in Markdown, professional editorial voice, clear decision, synthesized guidance, no meta-AI jargon).

Return ONLY valid JSON.
"""
