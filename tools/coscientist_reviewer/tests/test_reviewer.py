"""Unit and integration tests for the Co-Scientist Paper Review Agent."""

from __future__ import annotations

import ast
import json
import tempfile
import unittest
from pathlib import Path

from tools.coscientist_reviewer.auditor import (
    extract_triage_json_from_markdown,
    run_local_audit,
    write_triage_files,
)
from tools.coscientist_reviewer.backends import (
    discoveryengine_base_url,
    extract_stream_assist_text,
    parse_stream_assist_body,
    update_elo,
)
from tools.coscientist_reviewer.cli import main as cli_main
from tools.coscientist_reviewer.config import load_review_config
from tools.coscientist_reviewer.manuscript import build_manuscript_bundle
from tools.coscientist_reviewer.prompts import (
    build_pass1_research_goal,
    build_pass2_research_goal,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
REAL_CONFIG = (
    REPO_ROOT
    / "odds_ladder_aies"
    / "climate_services_paper"
    / "co_scientist_review"
    / "review_config.json"
)
WORKFLOW_SCRIPT = (
    REPO_ROOT
    / ".agents"
    / "skills"
    / "coscientist-paper-review"
    / "scripts"
    / "antigravity_review_workflow.py"
)


class TestCoScientistReviewer(unittest.TestCase):
    def test_elo_update_symmetry(self) -> None:
        ra, rb = update_elo(1500.0, 1500.0, score_a=1.0, k_factor=32.0)
        self.assertEqual(ra, 1516.0)
        self.assertEqual(rb, 1484.0)
        ta, tb = update_elo(1500.0, 1500.0, score_a=0.5, k_factor=32.0)
        self.assertEqual((ta, tb), (1500.0, 1500.0))

    def test_gemini_enterprise_helpers(self) -> None:
        self.assertEqual(discoveryengine_base_url("us"), "https://us-discoveryengine.googleapis.com")
        self.assertEqual(discoveryengine_base_url("global"), "https://discoveryengine.googleapis.com")
        sample = [
            {"answer": {"replies": [{"groundedContent": {"content": {"text": "Thinking...", "thought": True}}}]}},
            {"answer": {"replies": [{"groundedContent": {"content": {"text": "## Review\n"}}}]}},
            {"answer": {"replies": [{"groundedContent": {"content": {"text": "C1: Good point."}}}]}},
        ]
        self.assertEqual(extract_stream_assist_text(sample), "## Review\nC1: Good point.")
        sse_raw = (
            'data: {"answer": {"replies": [{"groundedContent": {"content": {"text": "OK "}}}]}}\n'
            'data: {"answer": {"replies": [{"groundedContent": {"content": {"text": "Co-Scientist"}}}]}}\n'
            "data: [DONE]\n"
        )
        self.assertEqual(extract_stream_assist_text(parse_stream_assist_body(sse_raw)), "OK Co-Scientist")

    def test_workflow_script_parses_with_top_level_await(self) -> None:
        src = WORKFLOW_SCRIPT.read_text(encoding="utf-8")
        compile(
            src,
            str(WORKFLOW_SCRIPT),
            "exec",
            flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT,
        )

    def test_triage_extraction_and_write(self) -> None:
        sample_md = """
## 1. Ranked Critiques
Some text...

## 4. Machine-Readable Triage JSON Block
```json
[
  {
    "id": "C1",
    "title": "ERA5 soil-to-runoff circularity",
    "severity": "Fatal",
    "classification": "Missing Diagnostic/Validation",
    "location": "Section 4.2",
    "summary": "Antecedent ERA5 soil moisture predicts ERA5 runoff.",
    "recommended_action": "Integrate independent USGS streamflow validation."
  }
]
```
"""
        items = extract_triage_json_from_markdown(sample_md)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], "C1")

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            tj, readme = write_triage_files(out_dir, items)
            self.assertTrue(tj.is_file())
            self.assertTrue(readme.is_file())
            saved = json.loads(tj.read_text(encoding="utf-8"))
            self.assertEqual(saved[0]["triage"], "pending")
            self.assertIn("ERA5 soil-to-runoff circularity", readme.read_text(encoding="utf-8"))

    def test_real_manuscript_bundle_audit_and_dryrun(self) -> None:
        self.assertTrue(REAL_CONFIG.is_file(), f"Missing config: {REAL_CONFIG}")
        cfg, cfg_dir, _ = load_review_config(REAL_CONFIG)
        bundle = build_manuscript_bundle(cfg, cfg_dir)

        self.assertGreater(bundle.pdf_pages, 5)
        self.assertGreater(len(bundle.pdf_text), 10_000)
        self.assertGreaterEqual(len(bundle.highlights), 3)
        self.assertGreater(len(bundle.cited_keys), 5)

        report = run_local_audit(cfg, bundle)
        report_dict = report.to_dict()
        # No broken LaTeX refs or missing BibTeX keys expected in compiled draft
        self.assertEqual(report_dict["issue_counts"]["error"], 0, report_dict["issues"])

        p1 = build_pass1_research_goal(cfg, bundle, audit_findings=report_dict)
        self.assertIn("Climate Services (Elsevier)", p1)
        self.assertIn("Do NOT propose adding deep learning", p1)

        p2 = build_pass2_research_goal(
            cfg,
            bundle,
            triage_items=[
                {
                    "id": "C1",
                    "title": "Validate runoff with USGS gauges",
                    "triage": "Diagnostic",
                    "location": "Sec 4.2",
                    "notes": "Use staged usgs_independent_validation.json",
                }
            ],
        )
        self.assertIn("usgs_independent_validation.json", p2)

        # End-to-end CLI dry-run targeting a temporary output directory
        with tempfile.TemporaryDirectory() as tmp:
            tmp_cfg = json.loads(REAL_CONFIG.read_text(encoding="utf-8"))
            tmp_cfg["output_dir"] = tmp
            # Re-point relative paths to absolute paths for temp config
            tmp_cfg["git"]["repo_root"] = str(REPO_ROOT)
            for key in ("pdf_path", "tex_path", "bib_path", "highlights_path"):
                if tmp_cfg["manuscript"].get(key):
                    tmp_cfg["manuscript"][key] = str(
                        cfg.resolve_path(tmp_cfg["manuscript"][key], cfg_dir)
                    )
            tmp_cfg["manuscript"]["supplementary_json_paths"] = [
                str(cfg.resolve_path(p, cfg_dir))
                for p in tmp_cfg["manuscript"].get("supplementary_json_paths", [])
            ]
            tmp_cfg_path = Path(tmp) / "review_config.json"
            tmp_cfg_path.write_text(json.dumps(tmp_cfg, indent=2), encoding="utf-8")

            rc = cli_main(["run", "--pass", "1", "--backend", "dry-run", "--config", str(tmp_cfg_path)])
            self.assertEqual(rc, 0)
            runs = list((Path(tmp) / "runs").glob("*_pass1_dry-run"))
            self.assertEqual(len(runs), 1)
            self.assertTrue((runs[0] / "research_goal.txt").is_file())
            self.assertTrue((runs[0] / "report.md").is_file())
            self.assertTrue((Path(tmp) / "local_preflight_audit.json").is_file())
            self.assertTrue((Path(tmp) / "pass1_research_goal.txt").is_file())
            self.assertTrue((Path(tmp) / "REVIEW_HISTORY.md").is_file())


if __name__ == "__main__":
    unittest.main()
