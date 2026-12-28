"""Automated journal onboarding & bibliometric refresh via OpenAlex + CrossRef."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from .literature import OPENALEX_BASE, USER_AGENT, _openalex_api_key, _request_json_with_retry, _work_to_lit_ref
from .models import (
    AimsAndScope,
    Bibliometrics,
    DecisionCalibration,
    EditorialPreferences,
    JournalProfile,
    LiteratureReference,
    ReviewerArchetype,
    RubricCriterion,
    StructuralRequirements,
)
from .registry import PACKAGE_JOURNALS_DIR, load_journal_profile


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return s or "custom_journal"


def _fetch_openalex_source(*, issn: str | None = None, name: str | None = None) -> dict[str, Any]:
    api_key = _openalex_api_key()
    params: dict[str, Any] = {"per-page": 5}
    if api_key:
        params["api_key"] = api_key
    if issn:
        params["filter"] = f"issn:{issn.strip()}"
    elif name:
        params["search"] = name.strip()
    else:
        raise ValueError("Provide at least --issn or --name to onboard a journal.")

    data = _request_json_with_retry(f"{OPENALEX_BASE}/sources", params=params)
    results = data.get("results") or []
    if not results:
        raise RuntimeError(f"No OpenAlex source found for issn={issn!r}, name={name!r}.")
    return results[0]


def _fetch_journal_corpus_samples(source_id: str) -> tuple[
    list[LiteratureReference],
    list[LiteratureReference],
    list[LiteratureReference],
]:
    """Fetch foundational articles, editorials, and recent articles for a journal."""
    sid = source_id.rsplit("/", 1)[-1]
    api_key = _openalex_api_key()

    def _query(extra_filter: str, sort: str, per_page: int, role: str) -> list[LiteratureReference]:
        params: dict[str, Any] = {
            "filter": f"primary_location.source.id:{sid},{extra_filter}",
            "sort": sort,
            "per-page": per_page,
            "select": "id,doi,title,publication_year,cited_by_count,authorships,primary_location",
        }
        if api_key:
            params["api_key"] = api_key
        data = _request_json_with_retry(f"{OPENALEX_BASE}/works", params=params)
        return [_work_to_lit_ref(w, role=role) for w in (data.get("results") or [])]

    foundational = _query("type:article", "cited_by_count:desc", 12, "foundational")
    editorials = _query("type:editorial", "publication_year:desc", 8, "editorial")
    recent = _query("type:article", "publication_date:desc", 10, "recent")
    return foundational, editorials, recent


def _default_rubric() -> list[RubricCriterion]:
    return [
        RubricCriterion(
            id="scope_fit",
            name="Aims, Scope & Audience Fit",
            weight=0.20,
            description="Alignment with the journal's core objectives, community discourse, and readership.",
            score_5_anchor="Directly advances the journal's core mission and clearly addresses its target community.",
            score_3_anchor="Broadly relevant to the journal's topic area, though framing or audience connection needs sharpening.",
            score_1_anchor="Outside journal aims/scope or fails to engage the journal's core questions.",
        ),
        RubricCriterion(
            id="scientific_rigor",
            name="Scientific & Methodological Rigor",
            weight=0.25,
            description="Validity of experimental design, statistical inference, physical/theoretical reasoning, and error control.",
            score_5_anchor="Watertight design, causal/statistical soundness, appropriate baselines, and rigorously quantified uncertainty.",
            score_3_anchor="Fundamentally sound approach with resolvable methodological gaps, missing controls, or calibration caveats.",
            score_1_anchor="Fatal methodological flaw, data leakage, circular verification, or unsupported inference invalidating conclusions.",
        ),
        RubricCriterion(
            id="novelty_community",
            name="Originality & Community Contribution",
            weight=0.20,
            description="Genuine advance over published literature in the journal and wider scholarly field.",
            score_5_anchor="Substantive conceptual, methodological, or empirical advance clearly situated in current literature.",
            score_3_anchor="Useful incremental or regional contribution whose transferable insights need clearer articulation.",
            score_1_anchor="Largely duplicates prior work or ignores key published literature without added insight.",
        ),
        RubricCriterion(
            id="impact_transferability",
            name="Impact, Utility & Transferability",
            weight=0.15,
            description="Broader scientific or practical utility beyond a narrow localized demonstration.",
            score_5_anchor="Clear transferable lessons, realistic operational/scientific value, and honest scope boundaries.",
            score_3_anchor="Promising utility, though generalizability or practical limitations are understated.",
            score_1_anchor="Overclaimed impact or purely narrow case study with no transferable takeaways.",
        ),
        RubricCriterion(
            id="clarity_discipline",
            name="Clarity, Narrative Cohesion & Complexity Discipline",
            weight=0.10,
            description="Clear prose, clean figures/tables, disciplined main-text vs. SI organization, and low cognitive overload.",
            score_5_anchor="Crisp, cohesive narrative; self-explanatory figures/tables; secondary sensitivity sweeps cleanly in SI.",
            score_3_anchor="Readable overall, but sections are dense, acronym-heavy, or mix minor sensitivity checks into main prose.",
            score_1_anchor="Disorganized, internally inconsistent numbers, unreadable figures, or pervasive jargon/bloat.",
        ),
        RubricCriterion(
            id="reproducibility",
            name="Transparency & Reproducibility",
            weight=0.10,
            description="Clear documentation of data sources, code/workflow availability, and ethical/AI disclosures.",
            score_5_anchor="Publicly archived data/code, exact experimental details, and transparent disclosures.",
            score_3_anchor="Main workflow understandable, but key parameters, code availability, or dataset details are incomplete.",
            score_1_anchor="Opaque pipeline, missing data provenance, or unverifiable proprietary claims.",
        ),
    ]


def _default_archetypes(journal_name: str, top_topics: list[str]) -> list[ReviewerArchetype]:
    topic_str = ", ".join(top_topics[:5]) or "domain science"
    return [
        ReviewerArchetype(
            id="domain_specialist",
            title="Senior Domain & Physical/Theoretical Specialist",
            expertise=f"Core subject-matter expert in {topic_str} publishing regularly in {journal_name}.",
            primary_lens="Physical/theoretical plausibility, domain assumptions, data validity, and genuine scientific insight.",
            signature_questions=[
                "Are the core mechanisms and assumptions physically/theoretically defensible?",
                "Do the datasets actually measure what the conclusions claim?",
            ],
        ),
        ReviewerArchetype(
            id="methods_statistician",
            title="Methodology, Statistics & Verification Specialist",
            expertise="Quantitative verification, experimental design, causal/statistical inference, uncertainty quantification, and benchmark fairness.",
            primary_lens="Data leakage, degrees of freedom, autocorrelation, baseline symmetry, multiple testing, and internal numerical consistency.",
            signature_questions=[
                "Could train/test leakage, non-stationarity, or serial correlation inflate the reported skill?",
                "Are baseline comparisons fair and uncertainty intervals properly constructed?",
            ],
        ),
        ReviewerArchetype(
            id="community_utility_editor",
            title="Community Impact, Transferability & Application Specialist",
            expertise=f"Applied utility, synthesis, and editorial standards of {journal_name}.",
            primary_lens="Alignment with journal objectives, novelty relative to recent journal articles, real-world transferability, and narrative clarity.",
            signature_questions=[
                "What transferable insight does this offer readers of this journal beyond the specific case study?",
                "Are claims calibrated honestly to the demonstrated evidence?",
            ],
        ),
    ]


def _render_charter_markdown(profile: JournalProfile) -> str:
    topics = ", ".join(t["name"] for t in profile.bibliometrics.top_topics[:8]) or "N/A"
    return (
        f"# Editorial Charter: *{profile.name}*\n\n"
        f"- **Publisher:** {profile.publisher or 'Unknown'}\n"
        f"- **ISSN:** {', '.join(profile.issn) or profile.issn_l or 'N/A'}\n"
        f"- **OpenAlex Source ID:** `{profile.openalex_source_id}`\n"
        f"- **Open Access:** {'Yes' if profile.is_open_access else 'Hybrid / Subscription'}\n"
        f"- **Empirical Top Topics:** {topics}\n"
        f"- **Last Refreshed (UTC):** {profile.last_updated_utc}\n\n"
        "## Reviewer & Meta-Reviewer Standing Guidance\n"
        "1. **Strict Blind Reading:** Evaluate only the submitted manuscript package and verified scholarly literature.\n"
        "2. **First-Principles Scientific Reasoning:** Independently audit experimental design, data provenance, "
        "statistical validity, internal numerical consistency across Abstract/Text/Tables/Figures, and causal claims.\n"
        "3. **Proportionality & Anti-Bloat:** Distinguish decision-changing *Major Comments* from optional *Minor Comments*. "
        "Recommend placing defensive sensitivity checks in Supplementary Information rather than bloating main text.\n"
        "4. **Zero Citation Fabrication:** Cite only verified papers from the Community Literature Brief or canonical works you know exist.\n"
    )


def onboard_journal(
    *,
    name: str | None = None,
    issn: str | None = None,
    slug: str | None = None,
    mission: str | None = None,
    target_dir: Path | None = None,
) -> tuple[JournalProfile, Path]:
    """Automatically build and save a grounded JournalProfile + EDITORIAL_CHARTER.md from OpenAlex."""
    src = _fetch_openalex_source(issn=issn, name=name)
    sid = str(src.get("id", "")).rsplit("/", 1)[-1]
    display_name = str(src.get("display_name") or name or "Unknown Journal").strip()
    prof_slug = _slugify(slug or display_name)
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    summary_stats = src.get("summary_stats") or {}
    raw_topics = src.get("topics") or []
    top_topics = [
        {"name": str(t.get("display_name", "")), "count": int(t.get("count", 0))}
        for t in raw_topics[:15]
        if t.get("display_name")
    ]
    topic_names = [t["name"] for t in top_topics]

    foundational, editorials, recent = _fetch_journal_corpus_samples(sid)

    # Optional CrossRef enrichment for publisher / subjects
    publisher = str(src.get("host_organization_name") or "").strip()
    issn_list = [str(x) for x in (src.get("issn") or []) if x]
    issn_l = str(src.get("issn_l") or (issn_list[0] if issn_list else ""))
    if issn_l:
        try:
            cr = requests.get(
                f"https://api.crossref.org/journals/{issn_l}",
                headers={"User-Agent": USER_AGENT},
                timeout=12,
            )
            if cr.status_code == 200:
                msg = cr.json().get("message") or {}
                if not publisher and msg.get("publisher"):
                    publisher = str(msg["publisher"])
        except Exception:
            pass

    mission_text = mission or (
        f"*{display_name}* ({publisher or 'Scholarly Publisher'}) publishes peer-reviewed research "
        f"centered on {', '.join(topic_names[:5]) or 'its core scientific domain'}. "
        "Refine `aims_and_scope` and `structural_requirements` in `profile.json` with exact text "
        "from the journal's official Guide for Authors when needed."
    )

    profile = JournalProfile(
        slug=prof_slug,
        name=display_name,
        short_name=display_name,
        publisher=publisher,
        issn=issn_list,
        issn_l=issn_l,
        openalex_source_id=sid,
        homepage_url=str(src.get("homepage_url") or ""),
        is_open_access=bool(src.get("is_oa")),
        bibliometrics=Bibliometrics(
            works_count=src.get("works_count"),
            cited_by_count=src.get("cited_by_count"),
            two_year_mean_citedness=summary_stats.get("2yr_mean_citedness"),
            h_index=summary_stats.get("h_index"),
            i10_index=summary_stats.get("i10_index"),
            top_topics=top_topics,
            retrieved_utc=now_utc,
        ),
        aims_and_scope=AimsAndScope(
            mission=mission_text,
            core_objectives=[
                f"Publish rigorous, reproducible advances across {', '.join(topic_names[:4]) or display_name}'s scope.",
                "Connect methodology transparently to empirical evidence and broader community value.",
            ],
            target_audience=[
                f"Researchers and practitioners in {topic_names[0] if topic_names else display_name}'s scholarly community."
            ],
            in_scope_themes=topic_names[:10],
            out_of_scope_and_desk_reject_triggers=[
                "Out of scope relative to the journal's Aims & Scope.",
                "Incremental localized case study with no transferable scientific or methodological insight.",
                "Fundamental statistical/methodological flaw, unverified data, or ethical/integrity violation.",
            ],
        ),
        editorial_preferences=EditorialPreferences(
            what_editors_reward=[
                "Clear research question grounded in current journal and field literature.",
                "Rigorous, transparent validation with honest uncertainty quantification and clear scope limits.",
                "Concise, readable exposition where tables, figures, and SI carry detailed scorecards cleanly.",
            ],
            common_weaknesses_and_pitfalls=[
                "Overclaiming novelty or generalizability beyond the demonstrated data.",
                "Weak baseline comparisons, unaddressed leakage/autocorrelation, or missing uncertainty intervals.",
                "Bloated main text burying core findings under excessive acronyms or secondary checks.",
            ],
            main_text_vs_si_philosophy=(
                "Keep the main manuscript focused on 3–4 core findings, primary tables/figures, and clear physical/scientific interpretation; "
                "route secondary sensitivity sweeps and exhaustive robustness matrices to Supplementary Information."
            ),
            prose_and_presentation_norms=[
                "Calm, natural scientific prose free of rhetorical hype.",
                "Self-contained, legible figures and internally consistent numbers across Abstract, Text, and Tables.",
            ],
        ),
        structural_requirements=StructuralRequirements(
            article_types=["Original Research Article", "Review Article", "Short Communication"],
            review_model="single-anonymous",
            abstract_word_range=(150, 280),
            requires_highlights=False,
            required_sections=["Abstract", "Introduction", "Methods", "Results", "Discussion", "Conclusions", "References"],
            recommended_sections=["Data Availability", "Competing Interests", "AI Disclosure"],
            data_code_policy="Authors should clearly document data sources and make supporting data/code publicly available where feasible.",
            ai_disclosure_policy="Any use of generative AI in manuscript preparation should be transparently disclosed.",
        ),
        review_rubric=_default_rubric(),
        decision_calibration=DecisionCalibration(
            accept="Ready for publication as-is or with trivial copyedits; all claims rigorously supported and cleanly presented.",
            minor_revision="Core science, novelty, and journal fit are solid; requires only targeted clarifications, minor presentation trims, or small checks without altering central conclusions.",
            major_revision="Promising contribution aligned with journal scope, but substantive methodological, statistical, validation, or framing weaknesses must be resolved before acceptance can be considered.",
            reject_and_resubmit="Core topic fits the journal, yet fundamental redesign, major new analysis, or substantial reframing is needed before re-evaluation.",
            reject="Out of scope, fatally flawed methodology, insufficient novelty/transferability, or severe integrity/presentation deficits.",
        ),
        reviewer_archetypes=_default_archetypes(display_name, topic_names),
        foundational_literature=foundational,
        recent_literature_snapshot=recent,
        editorial_statements=editorials,
        profile_version="1.0",
        last_updated_utc=now_utc,
    )

    out_base = (target_dir or PACKAGE_JOURNALS_DIR) / prof_slug
    out_base.mkdir(parents=True, exist_ok=True)
    (out_base / "profile.json").write_text(
        json.dumps(profile.model_dump(), indent=2) + "\n",
        encoding="utf-8",
    )
    (out_base / "EDITORIAL_CHARTER.md").write_text(
        _render_charter_markdown(profile),
        encoding="utf-8",
    )
    return profile, out_base


def refresh_journal_profile(
    journal_ref: str,
    *,
    extra_dir: Path | None = None,
) -> tuple[JournalProfile, Path]:
    """Refresh live OpenAlex bibliometrics & recent literature while preserving curated Aims & Scope."""
    profile, prof_dir, _ = load_journal_profile(journal_ref, extra_dir=extra_dir)
    src = _fetch_openalex_source(
        issn=profile.issn_l or (profile.issn[0] if profile.issn else None),
        name=profile.name,
    )
    sid = str(src.get("id", "")).rsplit("/", 1)[-1] or profile.openalex_source_id
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    summary_stats = src.get("summary_stats") or {}
    raw_topics = src.get("topics") or []
    top_topics = [
        {"name": str(t.get("display_name", "")), "count": int(t.get("count", 0))}
        for t in raw_topics[:15]
        if t.get("display_name")
    ]
    foundational, editorials, recent = _fetch_journal_corpus_samples(sid)

    profile.openalex_source_id = sid
    profile.bibliometrics = Bibliometrics(
        works_count=src.get("works_count"),
        cited_by_count=src.get("cited_by_count"),
        two_year_mean_citedness=summary_stats.get("2yr_mean_citedness"),
        h_index=summary_stats.get("h_index"),
        i10_index=summary_stats.get("i10_index"),
        top_topics=top_topics,
        retrieved_utc=now_utc,
    )
    if foundational:
        profile.foundational_literature = foundational
    if editorials:
        profile.editorial_statements = editorials
    if recent:
        profile.recent_literature_snapshot = recent
    profile.last_updated_utc = now_utc

    (prof_dir / "profile.json").write_text(
        json.dumps(profile.model_dump(), indent=2) + "\n",
        encoding="utf-8",
    )
    return profile, prof_dir
