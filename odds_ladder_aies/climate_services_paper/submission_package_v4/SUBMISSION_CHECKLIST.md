# Elsevier *Climate Services* — Editorial Manager Submission Checklist (`v4`)

Use this guide when uploading to **Editorial Manager** (`https://www.editorialmanager.com/cliser/`).

---

## Step-by-Step File Upload Mapping

| Order | Editorial Manager Item Type | File to Upload from `submission_package_v4/` | Notes |
|---|---|---|---|
| 1 | **Cover Letter** | `03_Cover_Letter.docx` *(or `03_Cover_Letter.pdf`)* | Addressed to Prof. Dr. Daniela Jacob, Editor-in-Chief; cites live Zenodo DOI `10.5281/zenodo.25589822`. |
| 2 | **Highlights** | `02_Highlights.docx` *(text mirror: `02_Highlights.txt`)* | Mandatory; 5 bullets, 78–80 characters each (strictly $\le 85$ chars). |
| 3 | **Manuscript (LaTeX Source)** | Upload all files inside `latex_source/` (or `ClimateServices_v4_LaTeX_Source.zip` if single-zip upload is enabled): `climate_services_main_v4.tex`, `climate_services_main_v4.bbl`, `references_v4.bib`, `fig1`–`fig5.png` | Flattened figure paths (`fig*.png` in root); pre-verified clean compilation with 0 errors and 0 undefined citations. Journal-aligned Abstract (259 words), practitioner Practical Implications (370 words), `\linenumbers`, ORCID icons, official CRediT, full ORNL/DOE notice, and live Zenodo DOI. |
| 4 | **Figures (1–5)** | `figures_production/fig1_domain_and_teleconnections.tif` (or `.png` / `.pdf`) through `fig5_nonstationarity_three_regimes.tif` | 300-DPI LZW-compressed RGB TIFF, 300-DPI PNG, and true vector PDF all provided. |
| 5 | **Declaration of Interest Statement** | `04_Declaration_of_Competing_Interests.docx` | Standard Elsevier competing-interest, DOE funding, and generative-AI disclosure sheet. |
| 6 | **Reference Compiled PDF** *(QA check)* | `01_Manuscript_climate_services_main_v4.pdf` | 26 pages; cross-check against Editorial Manager's auto-built PDF before approving submission. |

---

## Pre-Submission Portal Entry Reference

Open `05_Title_Page_and_Metadata.md` (or `.docx`) for exact copy-paste strings for:
- Full Title & Short Title
- All 4 Authors' exact ORNL divisions, emails, verified ORCIDs, and official 14-role CRediT statements
- 6 Keywords & 5 Highlights
- DOE Award `DE-SCL0000253` (`DE-FOA-0003612`), Contract `DE-AC05-00OR22725`
- Live Zenodo DOI (`https://doi.org/10.5281/zenodo.25589822`) & Constellation DOI (`https://doi.org/10.13139/ORNLNCCS/3398576`)
- 6 Verified Conflict-Free Suggested Reviewers (Wood, Becker, van Vliet, Bruno Soares, Sankarasubramanian, Anghileri)
