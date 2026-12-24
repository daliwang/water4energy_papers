# Elsevier *Climate Services* — Editorial Manager Submission Checklist (`v3`)

Use this guide when uploading to **Editorial Manager** (`https://www.editorialmanager.com/cliser/`).

---

## Step-by-Step File Upload Mapping

| Order | Editorial Manager Item Type | File to Upload from `submission_package_v3/` | Notes |
|---|---|---|---|
| 1 | **Cover Letter** | `03_Cover_Letter.docx` *(or `03_Cover_Letter.pdf`)* | Addressed to Prof. Dr. Daniela Jacob, Editor-in-Chief; cites live Zenodo DOI `10.5281/zenodo.25589822`. |
| 2 | **Highlights** | `02_Highlights.docx` *(text mirror: `02_Highlights.txt`)* | Mandatory; 5 bullets, 78–80 characters each (strictly $\le 85$ chars). |
| 3 | **Manuscript (LaTeX Source)** | Upload all files inside `latex_source/` (or `ClimateServices_v3_LaTeX_Source.zip` if single-zip upload is enabled): `climate_services_main_v3.tex`, `climate_services_main_v3.bbl`, `references_v3.bib` | Flattened figure paths (`fig*.png` in root); pre-verified clean compilation with 0 errors and 0 undefined citations. Includes `\linenumbers`, ORCID badges, CRediT, full ORNL/DOE notice, and Zenodo DOI. |
| 4 | **Figures (1–5)** | `figures_production/fig1_domain_and_teleconnections.tif` (or `.png` / `.pdf`) through `fig5_nonstationarity_three_regimes.tif` | 300-DPI LZW-compressed TIFF, 300-DPI PNG, and vector PDF all provided. Note: if uploading LaTeX source so Editorial Manager builds the PDF, upload the 5 `.png` files matching `\includegraphics{fig*.png}` in `latex_source/` (you can supply `.tif`/`.pdf` during production or alongside). |
| 5 | **Declaration of Interest Statement** | `04_Declaration_of_Competing_Interests.docx` | Standard Elsevier competing-interest, funding, and generative-AI disclosure sheet. |
| 6 | **Reference Compiled PDF** *(optional / QA check)* | `01_Manuscript_climate_services_main_v3.pdf` | Use to cross-check Editorial Manager's auto-built PDF before approving submission. |

---

## Pre-Submission Portal Entry Reference

Open `05_Title_Page_and_Metadata.md` (or `.docx`) for exact copy-paste strings for:
- Full Title & Short Title
- All 4 Authors' exact divisions, ORNL emails, verified ORCIDs, and official CRediT roles
- 6 Keywords & 5 Highlights
- DOE Award `DE-SCL0000253` (`DE-FOA-0003612`), Contract `DE-AC05-00OR22725`
- Live Zenodo DOI (`https://doi.org/10.5281/zenodo.25589822`) & Constellation DOI (`https://doi.org/10.13139/ORNLNCCS/3398576`)
- 6 Verified Conflict-Free Suggested Reviewers (names, affiliations, emails, justifications)

## Final Pre-Click Checks
- [ ] Confirm ORNL RES/PUBS internal clearance has been submitted/approved (the full UT-Battelle `DE-AC05-00OR22725` nonexclusive license and DOE Public Access Plan clause is already included in the Acknowledgments).
- [ ] Confirm all 4 co-authors have verified their ORCIDs, emails, and CRediT roles.
- [ ] Inspect the Editorial Manager auto-generated PDF (verify all 29 pages, 5 figures, 6 tables, 58 references, and line numbers) before clicking **Approve Submission**.
