"""Unit and integration tests for `tools.paper_pipeline`."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools.paper_pipeline.bib_verify import (
    audit_bib_file,
    format_author_name,
    format_bibtex_entry,
    latex_escape_unicode,
    normalize_journal_title,
    split_display_name,
)
from tools.paper_pipeline.gates import REPO_ROOT, run_all_gates, scan_embargo_terms
from tools.paper_pipeline.manifest import PaperManifest, PaperPaths, load_manifest, save_manifest
from tools.paper_pipeline.packager import sanitize_markdown_for_pdflatex


class TestPaperPipeline(unittest.TestCase):
    def test_split_case_embargo_scan_avoids_headwater_false_positive(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            f_clean = Path(td) / "clean.tex"
            f_clean.write_text("Blue Ridge headwater gauges verify cleanly.\n", encoding="utf-8")
            f_bad = Path(td) / "leak.tex"
            f_bad.write_text("Internal HEADWATER run with e3smv3 data.\n", encoding="utf-8")

            hits_clean = scan_embargo_terms([f_clean], ["E3SM", "S2S2D"], [r"\bHEADWATER\b"])
            self.assertEqual(hits_clean, [])

            hits_bad = scan_embargo_terms([f_bad], ["E3SM", "S2S2D"], [r"\bHEADWATER\b"])
            self.assertEqual(len(hits_bad), 2)
            modes = {h["mode"] for h in hits_bad}
            self.assertEqual(modes, {"case_insensitive", "case_sensitive"})

    def test_markdown_unicode_sanitization_for_pdflatex(self) -> None:
        raw = "Check `Δ ≤ 0.015` and Nov → DJF skill under Clean Water Act §316(a) at 4.7°C."
        out = sanitize_markdown_for_pdflatex(raw)
        self.assertIn("`Delta <= 0.015`", out)
        self.assertIn("$\\rightarrow$", out)
        self.assertIn("\\S316(a)", out)
        self.assertIn("$^\\circ$C", out)

    def test_bib_verify_escaping_and_compound_surnames(self) -> None:
        giv, fam = split_display_name("Eroteida Sánchez García")
        self.assertEqual(format_author_name(giv, fam), "{S{\\'a}nchez Garc{\\'i}a}, Eroteida")
        giv2, fam2 = split_display_name("Daniele Dalla Torre")
        self.assertEqual(format_author_name(giv2, fam2), "{Dalla Torre}, Daniele")
        self.assertEqual(normalize_journal_title("Hydrology and earth system sciences"), "Hydrology and Earth System Sciences")
        self.assertEqual(latex_escape_unicode("Muñoz-Sabater"), "Mu{\\~n}oz-Sabater")

        entry = format_bibtex_entry(
            "demo2025",
            {
                "authors": ["{Dalla Torre}, Daniele"],
                "year": "2025",
                "title": "{ERA5-Land} test",
                "journal": "Hydrology and Earth System Sciences",
                "volume": "29",
                "pages": "1--10",
                "doi": "10.5194/test",
            },
        )
        with tempfile.TemporaryDirectory() as td:
            bf = Path(td) / "test.bib"
            bf.write_text(entry + "\n", encoding="utf-8")
            res = audit_bib_file(bf, check_network=False)
            self.assertTrue(res.ok)
            self.assertEqual(res.entry_count, 1)

            bf_unsafe = Path(td) / "unsafe.bib"
            bf_unsafe.write_text(
                "@article{bad2025,\n  author = {Nicolì, Dario},\n  year = {2025},\n  title = {Skill Δ ≤ 0.1}\n}\n",
                encoding="utf-8",
            )
            res_u = audit_bib_file(bf_unsafe, check_network=False)
            self.assertFalse(res_u.ok)
            self.assertEqual(len(res_u.tex_unsafe_lines), 1)

            bf_utf8 = Path(td) / "utf8_ok.bib"
            bf_utf8.write_text(
                "@article{ok2025,\n  author = {Nicolì, Dario},\n  year = {2025},\n  title = {Decadal skill}\n}\n",
                encoding="utf-8",
            )
            self.assertTrue(audit_bib_file(bf_utf8, strict_ascii=False).ok)
            self.assertFalse(audit_bib_file(bf_utf8, strict_ascii=True).ok)

    def test_manifest_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "paper_manifest.json"
            mf = PaperManifest(
                paper_id="demo_paper",
                paper_title="Demo Title",
                paths=PaperPaths(
                    manuscript_tex="manuscript_v1/main.tex",
                    manuscript_pdf="manuscript_v1/main.pdf",
                    bib_file="manuscript_v1/refs.bib",
                    figures_dir="figures_v1",
                ),
            )
            save_manifest(mf, p)
            loaded, base = load_manifest(p)
            self.assertEqual(loaded.paper_id, "demo_paper")
            self.assertEqual(base, p.parent.resolve())

    def test_real_climate_services_v7_manifest_passes_all_gates(self) -> None:
        mf_path = REPO_ROOT / "odds_ladder_aies" / "climate_services_paper" / "paper_manifest.json"
        if not mf_path.is_file():
            self.skipTest("v7 paper_manifest.json not yet generated")
        mf, base_dir = load_manifest(mf_path)
        rep = run_all_gates(mf, base_dir, write_report=False)
        failed = [f"{g.name}: {g.summary}" for g in rep.gates if not g.passed]
        self.assertTrue(rep.all_passed, f"Expected all v7 gates to pass, failed: {failed}")


if __name__ == "__main__":
    unittest.main()
