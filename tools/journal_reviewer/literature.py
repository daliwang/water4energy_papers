"""Live scholarly community literature grounding via OpenAlex & CrossRef APIs.

Provides zero-hallucination verification of community context:
  1. Closest published articles inside the affiliated journal (via OpenAlex source ID).
  2. Related & competing literature across the broader scholarly community.
  3. Sample DOI verification of the manuscript's own reference list.
"""

from __future__ import annotations

import os
import re
import time
from datetime import datetime, timezone
from typing import Any

import requests

from .models import (
    CommunityLiteratureBrief,
    JournalProfile,
    LiteratureReference,
    ReferenceCheckItem,
    SubmissionPackage,
)
from .registry import load_dotenv_safe

OPENALEX_BASE = "https://api.openalex.org"
CROSSREF_BASE = "https://api.crossref.org"
USER_AGENT = "JournalPeerReviewerAgent/0.1 (academic-peer-review-grounding)"


def _openalex_api_key() -> str:
    load_dotenv_safe()
    return os.environ.get("OPENALEX_API_KEY", "").strip()


def _request_json_with_retry(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    timeout: int = 20,
    max_retries: int = 3,
) -> dict[str, Any]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    last_exc: Exception | None = None
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=timeout)
            if resp.status_code == 429:
                if "Plan upgrade required" in resp.text:
                    raise RuntimeError(f"OpenAlex plan-gated query: {resp.text[:300]}")
                time.sleep(1.5 * (attempt + 1))
                continue
            if resp.status_code >= 500:
                time.sleep(1.0 * (attempt + 1))
                continue
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < max_retries:
                time.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f"HTTP request failed for {url}: {last_exc}")


def reconstruct_abstract(inverted_index: dict[str, list[int]] | None, max_chars: int = 360) -> str:
    """Reconstruct readable text snippet from OpenAlex abstract_inverted_index."""
    if not inverted_index or not isinstance(inverted_index, dict):
        return ""
    pos_map: dict[int, str] = {}
    for word, positions in inverted_index.items():
        if not isinstance(positions, list):
            continue
        for pos in positions:
            if isinstance(pos, int):
                pos_map[pos] = word
    if not pos_map:
        return ""
    ordered = [pos_map[k] for k in sorted(pos_map)]
    text = re.sub(r"\s+", " ", " ".join(ordered)).strip()
    if len(text) > max_chars:
        return text[: max_chars - 3].rsplit(" ", 1)[0] + "..."
    return text


def _work_to_lit_ref(work: dict[str, Any], role: str = "") -> LiteratureReference:
    authors = [
        str((a.get("author") or {}).get("display_name", "")).strip()
        for a in (work.get("authorships") or [])[:4]
        if isinstance(a, dict)
    ]
    authors = [a for a in authors if a]
    primary_loc = work.get("primary_location") or {}
    source = primary_loc.get("source") or {}
    venue = str(source.get("display_name") or "").strip()
    oa_id = str(work.get("id") or "")
    doi = str(work.get("doi") or "").strip() or None
    snippet = reconstruct_abstract(work.get("abstract_inverted_index"))
    return LiteratureReference(
        title=str(work.get("title") or work.get("display_name") or "").strip(),
        authors=authors,
        year=work.get("publication_year"),
        doi=doi,
        openalex_id=oa_id.rsplit("/", 1)[-1] if "/" in oa_id else oa_id,
        cited_by_count=work.get("cited_by_count"),
        venue=venue,
        url=doi or oa_id,
        abstract_snippet=snippet,
        role=role,
    )


def openalex_search_works(
    query: str,
    *,
    source_id: str | None = None,
    from_year: int | None = None,
    per_page: int = 6,
    sort: str = "relevance_score:desc",
) -> list[LiteratureReference]:
    """Query OpenAlex works, optionally scoped to a single journal source_id."""
    filters: list[str] = ["type:article"]
    if source_id:
        sid = source_id.rsplit("/", 1)[-1]
        filters.append(f"primary_location.source.id:{sid}")
    if from_year:
        filters.append(f"publication_year:>{from_year - 1}")

    params: dict[str, Any] = {
        "search": query,
        "filter": ",".join(filters),
        "per-page": min(max(per_page, 1), 25),
        "select": (
            "id,doi,title,publication_year,cited_by_count,"
            "authorships,primary_location,abstract_inverted_index"
        ),
    }
    if sort:
        params["sort"] = sort
    api_key = _openalex_api_key()
    if api_key:
        params["api_key"] = api_key

    data = _request_json_with_retry(f"{OPENALEX_BASE}/works", params=params)
    role = "in_journal" if source_id else "broader_field"
    return [_work_to_lit_ref(w, role=role) for w in (data.get("results") or [])]


def derive_default_queries(pkg: SubmissionPackage) -> list[str]:
    """Build fallback community search queries purely from the submission's title & abstract."""
    queries: list[str] = []
    if pkg.inferred_title:
        clean_title = re.sub(r"[^A-Za-z0-9\s\-]", " ", pkg.inferred_title)
        words = [w for w in clean_title.split() if len(w) > 3]
        if words:
            queries.append(" ".join(words[:10]))
        if len(words) > 10:
            queries.append(" ".join(words[5:15]))
    if pkg.inferred_abstract:
        # Extract first and last sentences of abstract as method/claim proxies
        sents = re.split(r"(?<=[.!?])\s+", pkg.inferred_abstract)
        for s in (sents[0], sents[-1] if len(sents) > 1 else ""):
            toks = [w for w in re.sub(r"[^A-Za-z0-9\s\-]", " ", s).split() if len(w) > 4]
            if len(toks) >= 4:
                queries.append(" ".join(toks[:9]))
    # Deduplicate preserving order
    out: list[str] = []
    seen: set[str] = set()
    for q in queries:
        qn = q.strip().lower()
        if qn and qn not in seen:
            seen.add(qn)
            out.append(q.strip())
    return out[:4] or ["climate services decision support verification"]


def verify_dois_via_openalex_and_crossref(
    dois: list[str],
    *,
    max_dois: int = 12,
) -> tuple[list[ReferenceCheckItem], list[str]]:
    """Verify a sample of manuscript DOIs against OpenAlex bulk lookup + CrossRef fallback."""
    sample = dois[:max_dois]
    if not sample:
        return [], []

    checks: dict[str, ReferenceCheckItem] = {}
    warnings: list[str] = []

    # 1. Batch lookup via OpenAlex (fast, single call)
    try:
        doi_filter = "|".join(f"https://doi.org/{d}" for d in sample)
        params: dict[str, Any] = {
            "filter": f"doi:{doi_filter}",
            "per-page": len(sample),
            "select": "doi,title,publication_year,primary_location",
        }
        api_key = _openalex_api_key()
        if api_key:
            params["api_key"] = api_key
        data = _request_json_with_retry(f"{OPENALEX_BASE}/works", params=params)
        for w in data.get("results") or []:
            raw_doi = str(w.get("doi") or "").replace("https://doi.org/", "").strip()
            venue = str(((w.get("primary_location") or {}).get("source") or {}).get("display_name") or "")
            checks[raw_doi.lower()] = ReferenceCheckItem(
                doi=raw_doi,
                status="verified",
                title=str(w.get("title") or ""),
                year=w.get("publication_year"),
                venue=venue,
                source="openalex",
            )
    except Exception as exc:
        warnings.append(f"OpenAlex batch DOI verification failed: {exc}")

    # 2. CrossRef fallback for any DOI missing from OpenAlex
    for d in sample:
        if d.lower() in checks:
            continue
        try:
            resp = requests.get(
                f"{CROSSREF_BASE}/works/{d}",
                headers={"User-Agent": USER_AGENT},
                timeout=12,
            )
            if resp.status_code == 200:
                msg = resp.json().get("message") or {}
                titles = msg.get("title") or []
                cont = msg.get("container-title") or []
                issued = ((msg.get("issued") or {}).get("date-parts") or [[None]])[0]
                year = issued[0] if issued else None
                checks[d.lower()] = ReferenceCheckItem(
                    doi=d,
                    status="verified",
                    title=str(titles[0]) if titles else "",
                    year=year if isinstance(year, int) else None,
                    venue=str(cont[0]) if cont else "",
                    source="crossref",
                )
            elif resp.status_code == 404:
                checks[d.lower()] = ReferenceCheckItem(
                    doi=d,
                    status="not_found",
                    source="crossref",
                )
            else:
                checks[d.lower()] = ReferenceCheckItem(
                    doi=d,
                    status="error",
                    source=f"crossref_http_{resp.status_code}",
                )
        except Exception as exc:
            checks[d.lower()] = ReferenceCheckItem(
                doi=d,
                status="error",
                source=f"crossref_err:{type(exc).__name__}",
            )
            warnings.append(f"CrossRef fallback failed for {d}: {exc}")

    ordered = [checks[d.lower()] for d in sample if d.lower() in checks]
    return ordered, warnings


def build_community_literature_brief(
    profile: JournalProfile,
    pkg: SubmissionPackage,
    queries: list[str] | None = None,
    *,
    per_query: int = 5,
    verify_ref_sample: int = 12,
) -> CommunityLiteratureBrief:
    """Gather real-time in-journal & broader-field community literature + sample DOI audit."""
    use_queries = [q.strip() for q in (queries or []) if q and q.strip()]
    if not use_queries:
        use_queries = derive_default_queries(pkg)

    in_journal: list[LiteratureReference] = []
    broader: list[LiteratureReference] = []
    warnings: list[str] = []

    seen_in: set[str] = set()
    seen_broad: set[str] = set()

    for q in use_queries[:5]:
        # In-journal community lookup
        if profile.openalex_source_id:
            try:
                hits = openalex_search_works(
                    q,
                    source_id=profile.openalex_source_id,
                    per_page=per_query,
                )
                for h in hits:
                    key = (h.doi or h.openalex_id or h.title).lower()
                    if key and key not in seen_in:
                        seen_in.add(key)
                        in_journal.append(h)
            except Exception as exc:
                warnings.append(f"In-journal OpenAlex query failed ('{q}'): {exc}")

        # Broader scholarly field lookup (2018+)
        try:
            hits = openalex_search_works(
                q,
                source_id=None,
                from_year=2018,
                per_page=per_query,
            )
            for h in hits:
                key = (h.doi or h.openalex_id or h.title).lower()
                if key and key not in seen_broad and key not in seen_in:
                    seen_broad.add(key)
                    broader.append(h)
        except Exception as exc:
            warnings.append(f"Broader-field OpenAlex query failed ('{q}'): {exc}")

    # Verify a sample of DOIs from the submission's References
    ref_checks: list[ReferenceCheckItem] = []
    if verify_ref_sample > 0 and pkg.extracted_dois:
        ref_checks, ref_warns = verify_dois_via_openalex_and_crossref(
            pkg.extracted_dois,
            max_dois=verify_ref_sample,
        )
        warnings.extend(ref_warns)

    return CommunityLiteratureBrief(
        journal_slug=profile.slug,
        journal_name=profile.name,
        openalex_source_id=profile.openalex_source_id,
        queries_run=use_queries[:5],
        in_journal_matches=in_journal[:15],
        broader_field_matches=broader[:15],
        reference_checks=ref_checks,
        warnings=warnings,
        retrieved_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


def format_literature_brief_markdown(brief: CommunityLiteratureBrief) -> str:
    """Format verified OpenAlex/CrossRef results for blind reviewers and meta-reviewer."""
    lines = [
        f"# Live Community Literature Grounding Brief (*{brief.journal_name}*)",
        f"- **Retrieved (UTC):** {brief.retrieved_utc or 'N/A'} | **Source Database:** OpenAlex & CrossRef (https://openalex.org/)",
        f"- **Queries Run:** {'; '.join(brief.queries_run) or '(none)'}",
        "",
        "> **Citation Integrity Rule for Reviewers:** Every paper listed below was retrieved live from OpenAlex/CrossRef. "
        "Cite only verified papers below (with exact DOI/URL) or canonical works you are completely certain exist. "
        "NEVER fabricate a DOI or author list.",
        "",
        f"## 1. Closest Published Articles Inside *{brief.journal_name}* ({len(brief.in_journal_matches)} found)",
    ]
    if brief.in_journal_matches:
        for i, ref in enumerate(brief.in_journal_matches, start=1):
            au = ", ".join(ref.authors[:3]) or "Unknown"
            cites = f", cites={ref.cited_by_count}" if ref.cited_by_count is not None else ""
            lines.append(
                f"{i}. **{ref.title}** ({ref.year}{cites}) — {au} | {ref.doi or ref.url}"
            )
            if ref.abstract_snippet:
                lines.append(f"   - *Snippet:* {ref.abstract_snippet}")
    else:
        lines.append("- (No in-journal matches retrieved.)")

    lines.extend(
        [
            "",
            f"## 2. Related & Competing Literature Across the Broader Field ({len(brief.broader_field_matches)} found)",
        ]
    )
    if brief.broader_field_matches:
        for i, ref in enumerate(brief.broader_field_matches, start=1):
            au = ", ".join(ref.authors[:3]) or "Unknown"
            cites = f", cites={ref.cited_by_count}" if ref.cited_by_count is not None else ""
            venue = f"*{ref.venue}*" if ref.venue else "Scholarly Venue"
            lines.append(
                f"{i}. **{ref.title}** ({ref.year}, {venue}{cites}) — {au} | {ref.doi or ref.url}"
            )
            if ref.abstract_snippet:
                lines.append(f"   - *Snippet:* {ref.abstract_snippet}")
    else:
        lines.append("- (No broader-field matches retrieved.)")

    if brief.reference_checks:
        verified = sum(1 for r in brief.reference_checks if r.status == "verified")
        not_found = [r for r in brief.reference_checks if r.status == "not_found"]
        lines.extend(
            [
                "",
                f"## 3. Sample Reference DOI Verification ({verified}/{len(brief.reference_checks)} verified)",
            ]
        )
        for r in brief.reference_checks:
            lines.append(
                f"- `{r.doi}` — **{r.status.upper()}** ({r.source})"
                + (f": *{r.title}* ({r.year}, {r.venue})" if r.title else "")
            )
        if not_found:
            lines.append(
                f"\n- **Attention:** {len(not_found)} sampled DOI(s) returned 404 in OpenAlex/CrossRef "
                "and merit verification by reviewers."
            )

    if brief.warnings:
        lines.extend(["", "## Lookup Warnings"])
        for w in brief.warnings:
            lines.append(f"- {w}")

    return "\n".join(lines).strip() + "\n"
