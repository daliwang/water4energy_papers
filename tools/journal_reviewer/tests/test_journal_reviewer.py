"""Unit and integration tests for the Journal-Affiliated Blind Peer-Review & Meta-Review Agent."""

from __future__ import annotations

import ast
import json
import tempfile
import unittest
from pathlib import Path

from tools.journal_reviewer.backends import extract_json_payload
from tools.journal_reviewer.blind_intake import (
    extract_dois_from_text,
    infer_title_and_abstract,
    stage_blind_submission,
)
from tools.journal_reviewer.cli import main as cli_main
from tools.journal_reviewer.literature import reconstruct_abstract
from tools.journal_reviewer.registry import (
    format_journal_profile_for_prompt,
    list_journal_profiles,
    load_journal_profile,
)
from tools.journal_reviewer.screening import run_editorial_screening

REPO_ROOT = Path(__file__).resolve().parents[3]
WORKFLOW_SCRIPT = (
    REPO_ROOT
    / ".agents"
    / "skills"
    / "journal-peer-reviewer"
    / "scripts"
    / "journal_panel_workflow.py"
)
SAMPLE_V5_PDF = (
    REPO_ROOT
    / "odds_ladder_aies"
    / "climate_services_paper"
    / "submission_package_v5"
    / "01_Manuscript_climate_services_main_v5.pdf"
)
SAMPLE_V5_HL = (
    REPO_ROOT
    / "odds_ladder_aies"
    / "climate_services_paper"
    / "submission_package_v5"
    / "02_Highlights.txt"
)


class TestJournalReviewer(unittest.TestCase):
    def test_climate_services_profile_loads_and_weights_sum_to_one(self) -> None:
        profiles = list_journal_profiles()
        slugs = [p.slug for p, _ in profiles]
        self.assertIn("climate_services", slugs)

        prof, _, charter = load_journal_profile("climate_services")
        self.assertEqual(prof.name, "Climate Services")
        self.assertEqual(prof.openalex_source_id, "S2898315726")
        self.assertIn("2405-8807", prof.issn)
        self.assertTrue(prof.is_open_access)
        self.assertTrue(charter.strip())

        total_weight = round(sum(r.weight for r in prof.review_rubric), 6)
        self.assertEqual(total_weight, 1.0)
        self.assertGreaterEqual(len(prof.reviewer_archetypes), 3)
        self.assertGreaterEqual(len(prof.foundational_literature), 5)

        rendered = format_journal_profile_for_prompt(prof, charter)
        self.assertIn("Practical Implications", rendered)
        self.assertIn("Triple-U", rendered)
        # Ensure zero paper-specific leakage inside the journal profile!
        self.assertNotIn("Tennessee Valley", rendered)
        self.assertNotIn("TVA", rendered)

    def test_workflow_script_parses_with_top_level_await(self) -> None:
        src = WORKFLOW_SCRIPT.read_text(encoding="utf-8")
        compile(
            src,
            str(WORKFLOW_SCRIPT),
            "exec",
            flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT,
        )

    def test_helpers_json_doi_and_abstract_reconstruction(self) -> None:
        self.assertEqual(extract_json_payload('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(extract_json_payload('Note: {"b": "ok"} done.'), {"b": "ok"})

        dois = extract_dois_from_text(
            "See https://doi.org/10.1016/j.cliser.2018.11.001. Also 10.1038/s41586-021-03819-2,"
        )
        self.assertEqual(
            dois,
            ["10.1016/j.cliser.2018.11.001", "10.1038/s41586-021-03819-2"],
        )

        snippet = reconstruct_abstract({"Climate": [0], "services": [1], "matter.": [2]})
        self.assertEqual(snippet, "Climate services matter.")

        title, abstr = infer_title_and_abstract(
            "--- [Page 1] ---\n"
            "Evaluating Seasonal Climate Services\n"
            "Jane Doe1, John Smith2\n"
            "Abstract\n"
            "This study tests probabilistic seasonal forecasts for reservoir planning.\n"
            "Keywords: climate services; hydrology\n"
        )
        self.assertIn("Evaluating Seasonal Climate Services", title)
        self.assertIn("probabilistic seasonal forecasts", abstr)

    def test_blind_intake_sanitizes_filenames_and_dry_run_cli(self) -> None:
        self.assertTrue(SAMPLE_V5_PDF.is_file(), f"Missing sample PDF: {SAMPLE_V5_PDF}")
        prof, _, _ = load_journal_profile("climate_services")

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "blind_test"
            pkg = stage_blind_submission(
                SAMPLE_V5_PDF,
                out_dir,
                highlights_path=SAMPLE_V5_HL if SAMPLE_V5_HL.is_file() else None,
            )
            # Blind isolation check: staged filename must NOT leak version tag "v5"
            self.assertEqual(Path(pkg.manuscript_pdf_path).name, "submitted_manuscript.pdf")
            self.assertNotIn("v5", Path(pkg.manuscript_pdf_path).name.lower())
            self.assertGreater(pkg.manuscript_pages, 5)
            self.assertGreater(len(pkg.manuscript_text), 10_000)
            self.assertGreater(len(pkg.extracted_dois), 5)

            screen = run_editorial_screening(prof, pkg)
            self.assertTrue(screen.section_presence.get("Abstract"))
            self.assertTrue(screen.section_presence.get("Practical Implications"))
            self.assertTrue(screen.section_presence.get("References"))

            # End-to-end offline dry-run via CLI
            cli_out = Path(tmp) / "cli_dry_run"
            argv = [
                "review",
                "--journal",
                "climate_services",
                "--pdf",
                str(SAMPLE_V5_PDF),
                "--backend",
                "dry-run",
                "--skip-literature",
                "--out",
                str(cli_out),
            ]
            if SAMPLE_V5_HL.is_file():
                argv.extend(["--highlights", str(SAMPLE_V5_HL)])
            rc = cli_main(argv)
            self.assertEqual(rc, 0)

            for expected in (
                "decision_letter_and_metareview.md",
                "editorial_summary.json",
                "desk_triage.json",
                "screening_report.json",
                "community_literature.md",
                "community_literature.json",
                "REVIEW_LOG.md",
                "intake_submission/submitted_manuscript.pdf",
                "intake_submission/intake_manifest.json",
                "reviews/reviewer_1.md",
                "reviews/reviewer_2.md",
                "reviews/reviewer_3.md",
            ):
                self.assertTrue((cli_out / expected).is_file(), f"Missing artifact: {expected}")

            summary = json.loads((cli_out / "editorial_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["journal_slug"], "climate_services")
            self.assertEqual(summary["backend"], "dry-run")
            self.assertEqual(len(summary["reviewer_recommendations"]), 3)


if __name__ == "__main__":
    unittest.main()
