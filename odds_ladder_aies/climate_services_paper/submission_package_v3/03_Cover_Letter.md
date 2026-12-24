**Oak Ridge National Laboratory**  
Environmental Sciences Division  
P.O. Box 2008, Oak Ridge, TN 37831, USA  

December 24, 2026

**Prof. Dr. Daniela Jacob**  
Editor-in-Chief, *Climate Services*  
Elsevier  

Dear Prof. Jacob and Editors of *Climate Services*,

We are pleased to submit our original research manuscript entitled **"Seasonal-to-Annual Probabilistic Outlooks for Regional Water–Energy Planning: Multi-Model Dynamical Benchmarks, Multi-LSM Land-Memory Hydrology, and Non-Stationarity in the Tennessee Valley"** by Dali Wang, Daniel M. Ricciuto, Xiaoying Shi, and Deeksha Rastogi for consideration as a Research Paper in *Climate Services*.

Regional electric utilities and multipurpose river-basin operators face recurring water–energy planning decisions—winter hydropower revenue budgeting, spring reservoir refill, multi-month fuel hedging, and summer thermoelectric cooling-water risk management—3 to 12 months before synoptic weather forecasts are informative. Yet utility uptake of operational seasonal climate forecasts frequently stalls because basin-scale verification lacks multi-land-surface-model (multi-LSM) validation against local stream gauges, ensemble-size-aware dynamical post-processing, multiple-testing discipline, non-stationarity controls, and decision-utility translation.

Built exclusively on publicly available operational archives over the Tennessee Valley (1983–2024)—combining exact calendar-month and HUC-06 polygon-masked ERA5, 1-km Daymet V4, gauge-forced NOAA Climate Prediction Center (CPC) soil moisture and runoff, eight unregulated or minimally regulated USGS tributary gauges, and all seven long-record operational NOAA North American Multi-Model Ensemble (NMME) systems (225,531 member-month rows)—our study establishes four immediately actionable findings for climate-service practitioners:

1. **Three-Way Multi-LSM Attribution of Winter Reanalysis Drift & Dry/Wet Value Asymmetry:** Although exact ERA5 tracks interannual USGS discharge closely across all four seasons ($r = 0.78$–$0.84$), only ERA5's HTESSEL land scheme dried multi-decadally ($-4.3\%$ autumn soil water, $-10.2\%$ winter subsurface drainage), whereas both gauge-forced NOAA CPC ($+20.7\%$ winter runoff) and USGS winter flows ($+21.2\%$ to $+27.7\%$) wetted in agreement. Consequently, live prospective 2009–2023 frozen ERA5-soil outlooks fail ($\mathrm{RPSS} = -0.030$ to $-0.438$), whereas frozen ONI+CPC soil ($+0.266$), rolling-25yr zero-reanalysis ONI+lagged USGS $Q$ ($+0.368$), and combined ONI+$Q$+CPC ($+0.375$) remain strongly skillful. Bootstrapped Relative Economic Value (REV) confirms actionable value strictly for *dry-winter* inflow hedging ($\mathrm{iREV} = 0.198$ $[0.056, 0.318]$) rather than wet-tail flood drawdowns.
2. **Unlocking Genuine Summer Low-Flow Skill with Gauge-Forced Soil Moisture:** Exact ERA5-on-ERA5 summer subsurface skill ($+0.478$ box; $+0.382$ HUC-06) strongly overstates ERA5-soil skill on USGS gauges ($+0.031$ HCDN-6), whereas gauge-forced NOAA CPC soil unlocks significant, boundary-free summer streamflow skill across regional and Blue Ridge headwater composites (All-8 $+0.248$; 3-Gauge AW $+0.305$, retaining $+0.308$ using Mar–Apr predictors; French Broad $+0.327$).
3. **Selective Operational NMME Multi-Model Skill & Mechanism Attribution:** Across the 7-model NMME archive, multi-model Niño-3.4 skill reaches $r = 0.80$–$0.94$ through 9 months, diagnosing NCEP-CFSv2 as a wrong-sign regional outlier ($r_{\mathrm{int}} = -0.494$) while unlocking significant February-start spring refill rainfall (`NMME_MME5` EMOS $+0.213$, $\mathrm{RPC} = 2.44$), detrended summer temperature skill in `GFDL-SPEAR` ($+0.170$, Fair $+0.247$), and direct 3–6 month coupled runoff skill in `NMME_Hydro3` (`Nov-L1` East AW $+0.358$, HCDN-6 Fair $+0.169$; `Aug-L2` Fair $+0.190$) where precipitation-to-flow regression fails ($\approx 0.00$).
4. **Operational Non-Stationarity Calibration:** A $2\times 2$ factorial audit resolves apparent frozen-normal winter NAO collapses via ordinal proportional-odds modeling, while causal annually updated expanding linear-trend normals eliminate the 13-year centering lag bias of unweighted 25-year rolling normals across all four seasons ($[21,17,22]$ tercile balance).

To support full transparency and operational transferability, the complete standalone reproducibility archive—containing all staged public tables, verification engines, and figure-plotting code—is permanently published on Zenodo (**https://doi.org/10.5281/zenodo.25589822**), alongside the companion Water4Energy Tier-1 observation collection at ORNL Constellation (**https://doi.org/10.13139/ORNLNCCS/3398576**).

We confirm that this manuscript is original, has not been published previously, and is not under consideration for publication elsewhere. All authors have read and approved the final version of the manuscript and declare no competing financial interests or personal relationships that could appear to influence this work.

Thank you for your time and consideration. We look forward to your editorial evaluation.

Sincerely,

**Dali Wang, Ph.D.** (Corresponding Author)  
Distinguished R&D Staff  
Environmental Sciences Division, Oak Ridge National Laboratory  
P.O. Box 2008, Oak Ridge, TN 37831, USA  
Email: `wangd@ornl.gov` | ORCID: `0000-0001-6806-5108`  
*On behalf of Daniel M. Ricciuto, Xiaoying Shi, and Deeksha Rastogi*
