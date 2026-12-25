# Elsevier *Climate Services* — Editorial Manager Submission Checklist (`v6` Streamlined + SI)

Use this guide when uploading to **Editorial Manager** (`https://www.editorialmanager.com/cliser/`).

---

## Step-by-Step File Upload Mapping

| Order | Editorial Manager Item Type | File to Upload from `submission_package_v6/` | Notes |
|---|---|---|---|
| 1 | **Cover Letter** | `03_Cover_Letter.docx` *(or `03_Cover_Letter.pdf`)* | Concise 1-page editorial letter addressed to the Editor-in-Chief and Editorial Board of *Climate Services*; notes companion Supplementary Material and live Zenodo DOI `10.5281/zenodo.25589822`. |
| 2 | **Highlights** | `02_Highlights.docx` *(text mirror: `02_Highlights.txt`)* | Mandatory; 5 plain-language bullets, 77–82 characters each (strictly ≤ 85 chars). |
| 3 | **Manuscript (LaTeX Source)** | Upload all files inside `latex_source/` (or `ClimateServices_v6_LaTeX_Source.zip` if single-zip upload is enabled): `climate_services_main_v6.tex`, `climate_services_main_v6.bbl`, `references_v6.bib`, `fig1`–`fig5.png` | Flattened figure paths (`fig*.png` in root); verified clean standalone compilation (`0` errors, `0` Overfull hboxes). Passes 100% of strict natural-prose & complexity gates (254-word Abstract, 28 unique prose acronyms, 109 numbers/1k words, avg 22.5 words/sentence, 0 em-dashes, 0 hype words, 0 revision scar-tissue hits, 58/58 refs). |
| 4 | **Figures (1–5)** | `figures_production/fig1_domain_and_teleconnections.tif` (or `.png` / `.pdf`) through `fig5_nonstationarity_three_regimes.tif` | De-scarred 300-DPI LZW-compressed RGB TIFF, 300-DPI PNG, and vector PDF all provided (zero leaked review IDs, zero hype titles, updated Fig. 5d adaptive-normal skill curve). |
| 5 | **Supplementary Material (e-Component)** | `06_Supplementary_Material.pdf` | 6-page compiled companion PDF (`Text S1–S5`, `Tables S1–S5`, `Figure S1`): ERA5 QC/box-vs-HUC-06 parity, full 8-gauge & $L/K$ sweeps, Weigel vs. Ferro & homoscedastic EMOS parity, full $2 \times 2$ NAO factorial ablation + $W=10$–$30$ sweep, and illustrative 3-category reservoir matrix. |
| 6 | **Declaration of Interest Statement** | `04_Declaration_of_Competing_Interests.docx` | Standard Elsevier competing-interest, DOE funding, and generative-AI disclosure sheet. |
| 7 | **Reference Compiled PDF** *(QA check)* | `01_Manuscript_climate_services_main_v6.pdf` | 23 pages; cross-check against Editorial Manager's auto-built PDF before approving submission. |

---

## Pre-Submission Portal Entry Reference

Open `05_Title_Page_and_Metadata.md` (or `.docx`) for exact copy-paste strings for:
- Full Title & Short Title
- All 4 Authors' exact ORNL divisions, emails, verified ORCIDs, and official 14-role CRediT statements
- 6 Keywords & 5 Highlights
- DOE Award `DE-SCL0000253` (`DE-FOA-0003612`), Contract `DE-AC05-00OR22725`
- Live Zenodo DOI (`https://doi.org/10.5281/zenodo.25589822`) & Constellation DOI (`https://doi.org/10.13139/ORNLNCCS/3398576`)
- 6 Verified Conflict-Free Suggested Reviewers (Wood, Becker, van Vliet, Bruno Soares, Sankarasubramanian, Anghileri)
