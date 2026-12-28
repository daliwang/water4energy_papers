#!/usr/bin/env python3
"""Generate upgraded v7 (R1 Major Revision) publication figures (Figs. 1-5 + Fig. S1)
directly from verified results_v3/, results_v2/, results_v7/, and data_staged/ archives.

Saves exclusively to ../figures_v7/ in 300-DPI PNG, vector PDF, and LZW TIFF,
leaving earlier figures/, figures_v2/, figures_v3/, and figures_v6/ untouched.

Key R1 visual upgrades:
  - ~15-20% larger base typography, legends, and inset annotations across all panels
  - Fig. 1a: larger USGS inset map, explicit Gulf SST box coordinates & dual basin-area note
  - Fig. 2b: adds exact HUC-06 ERA5 JJA Total Runoff (apples-to-apples) & East-3 unimpaired JJA (no French Broad)
  - Fig. 3a: explicit reliability bin sample-size (n) annotations; Fig. 3b: explicit 7-Model NMME labels
  - Fig. 4c: defines pre-/post-2011 r(fcst P, obs P) & 2011 CFSR->CDASv2 transition; Fig. 4d: separated Gulf SST legend
  - Fig. 5a: marks 2007 ASCAT LDAS shift; Fig. 5b: 100% SYMMETRIC Frozen / Roll-25 / Causal Linear comparison with 95% CIs!
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
V3_MAIN_JSON = ROOT / "results_v3" / "v3_option_a_summary.json"
V3_USGS_JSON = ROOT / "results_v3" / "v3_usgs_multilsm.json"
V2_MAIN_JSON = ROOT / "results_v2" / "v2_verification_summary.json"
V7_ADD_JSON = ROOT / "results_v7" / "v7_r1_addendum.json"
STAGED_DIR = ROOT / "data_staged"
FIG_DIR = ROOT / "figures_v7"
FIG_DIR.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["DejaVu Sans"],
    "font.size": 8.8,
    "axes.titlesize": 9.5,
    "axes.labelsize": 8.9,
    "xtick.labelsize": 8.0,
    "ytick.labelsize": 8.0,
    "legend.fontsize": 7.3,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "savefig.dpi": 300,
})

CONTINENTS: list[list[tuple[float, float]]] = [
    [
        (-168, 66), (-162, 70), (-141, 70), (-125, 70), (-110, 68), (-95, 69), (-82, 66),
        (-94, 60), (-92, 56), (-80, 52), (-78, 60), (-64, 60), (-55, 52), (-60, 46),
        (-66, 44), (-70, 42), (-75, 38), (-76, 35), (-81, 31), (-80, 25), (-82, 26),
        (-83, 29), (-88, 30), (-95, 29), (-97, 26), (-96, 19), (-90, 21), (-87, 21),
        (-88, 16), (-83, 15), (-83, 10), (-78, 8), (-82, 8), (-86, 11), (-92, 15),
        (-105, 19), (-110, 24), (-114, 31), (-117, 32), (-122, 38), (-124, 42),
        (-125, 49), (-131, 54), (-138, 59), (-148, 60), (-154, 57), (-162, 55),
        (-166, 60), (-165, 64),
    ],
    [(-52, 60), (-42, 60), (-34, 68), (-20, 74), (-18, 80), (-40, 80), (-60, 78), (-68, 76), (-56, 68)],
    [(-85, 22), (-74, 20), (-75, 21), (-83, 23)],
    [
        (-78, 9), (-72, 12), (-62, 10), (-50, 2), (-35, -6), (-38, -14), (-41, -22),
        (-48, -26), (-53, -34), (-62, -39), (-66, -46), (-68, -55), (-74, -53),
        (-74, -42), (-71, -30), (-71, -18), (-81, -5), (-79, 2),
    ],
    [
        (-9, 37), (-9, 43), (-2, 43), (-4, 48), (2, 51), (8, 54), (10, 58), (5, 61),
        (12, 66), (20, 70), (30, 70), (42, 67), (42, 46), (28, 41), (24, 38),
        (20, 40), (14, 45), (16, 40), (12, 42), (8, 44), (3, 42), (-5, 36),
    ],
    [(-6, 50), (2, 51), (0, 58), (-5, 58)],
    [(-24, 64), (-14, 64), (-14, 66), (-24, 66)],
    [
        (-17, 15), (-16, 21), (-10, 31), (-6, 36), (10, 37), (12, 33), (24, 32),
        (33, 31), (36, 24), (40, -11), (18, -34), (14, -22), (12, -6), (9, 4),
        (2, 6), (-8, 5), (-15, 11),
    ],
]

SEASON_MONTHS = {
    "DJF": [(-1, 12), (0, 1), (0, 2)],
    "MAM": [(0, 3), (0, 4), (0, 5)],
    "JJA": [(0, 6), (0, 7), (0, 8)],
    "SON": [(0, 9), (0, 10), (0, 11)],
}

GAUGE_COORDS = [
    ("Powell", -83.10, 36.66, True, "east", (0.18, 0.04, "left", "center")),
    ("Clinch", -83.40, 36.43, True, "east", (-0.18, 0.18, "right", "bottom")),
    ("F.Broad*", -83.16, 35.98, False, "east", (0.18, -0.05, "left", "center")),
    ("Little", -83.71, 35.66, True, "east", (0.16, -0.34, "left", "top")),
    ("Emory", -84.56, 35.98, True, "cw", (-0.20, 0.28, "right", "bottom")),
    ("Seq.", -85.50, 35.21, True, "cw", (-0.18, 0.24, "right", "bottom")),
    ("Paint Rock", -86.31, 34.62, True, "cw", (-0.14, 0.20, "right", "bottom")),
    ("Buffalo", -87.83, 35.50, True, "cw", (-0.18, 0.26, "right", "bottom")),
]


def _save_all(fig: plt.Figure, stem: str) -> None:
    png_path = FIG_DIR / f"{stem}.png"
    pdf_path = FIG_DIR / f"{stem}.pdf"
    tif_path = FIG_DIR / f"{stem}.tif"
    fig.savefig(png_path, dpi=300, facecolor="white")
    fig.savefig(pdf_path, facecolor="white")
    plt.close(fig)
    with Image.open(png_path) as im:
        im.convert("RGB").save(tif_path, compression="tiff_lzw", dpi=(300, 300))
    print(f"Wrote {png_path.name} (+ .pdf, .tif)")


def _load_monthly_csv(path: Path, time_col: str = "month") -> dict[str, dict[tuple[int, int], float]]:
    cols: dict[str, dict[tuple[int, int], float]] = defaultdict(dict)
    with path.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ym = r[time_col].strip()
            if len(ym) < 7 or "-" not in ym:
                continue
            yr, mm = int(ym[:4]), int(ym[5:7])
            for k, v in r.items():
                if k != time_col and v not in (None, ""):
                    try:
                        cols[k][(yr, mm)] = float(v)
                    except ValueError:
                        pass
    return dict(cols)


def _seasonal_series(
    m_map: dict[tuple[int, int], float], seas: str, y0: int = 1983, y1: int = 2024
) -> tuple[np.ndarray, np.ndarray]:
    yrs, vals = [], []
    for y in range(y0, y1 + 1):
        ks = [(y + dy, mm) for dy, mm in SEASON_MONTHS[seas]]
        if all(k in m_map for k in ks):
            yrs.append(y)
            vals.append(float(np.mean([m_map[k] for k in ks])))
    return np.asarray(yrs, dtype=int), np.asarray(vals, dtype=float)


# ===========================================================================
# Figure 1: Domain, 8-Gauge Network + HUC-06 Split & Multi-Source Climatology
# ===========================================================================
def make_fig1(era5_exact: dict, cpc_hy: dict, usgs_ex: dict) -> None:
    fig, axes = plt.subplots(
        1, 2, figsize=(13.8, 5.0), gridspec_kw={"width_ratios": [1.56, 1.05], "wspace": 0.24}
    )

    ax = axes[0]
    ax.set_facecolor("#e8f3fa")
    for poly in CONTINENTS:
        ax.add_patch(
            mpatches.Polygon(poly, closed=True, facecolor="#dce6e0", edgecolor="#7f968b", lw=0.7, zorder=2)
        )

    ax.set_xlim(-180, 24)
    ax.set_ylim(-18, 72)
    ax.set_xticks([-180, -150, -120, -90, -60, -30, 0])
    ax.set_xticklabels(["180°", "150°W", "120°W", "90°W", "60°W", "30°W", "0°"])
    ax.set_yticks([-15, 0, 15, 30, 45, 60])
    ax.set_yticklabels(["15°S", "0°", "15°N", "30°N", "45°N", "60°N"])
    ax.grid(True, ls=":", lw=0.55, color="#9ab2c4", zorder=1)
    ax.axhline(0.0, color="#6d8ca3", ls="-", lw=0.7, zorder=1)

    ax.add_patch(
        mpatches.Rectangle((-170, -5), 50, 10, facecolor="#f59e0b", alpha=0.35, edgecolor="#b45309", lw=1.6, zorder=4)
    )
    ax.text(
        -145, -8.5, "Niño-3.4 / ONI\n(5°S–5°N, 170°–120°W)",
        ha="center", va="top", fontsize=7.4, fontweight="bold", color="#92400e",
        bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#d97706", alpha=0.94), zorder=6,
    )

    ax.add_patch(
        mpatches.Rectangle((-98, 18), 18, 12, facecolor="#14b8a6", alpha=0.30, edgecolor="#0f766e", lw=1.4, ls="--", zorder=4)
    )
    ax.text(
        -104, 16.5, "Gulf SST\n(18°–30°N, 98°–80°W)",
        ha="right", va="top", fontsize=7.1, color="#0f766e", fontweight="bold",
        bbox=dict(boxstyle="round,pad=0.20", fc="white", ec="#0f766e", alpha=0.93), zorder=6,
    )

    ax.scatter([-22, -26], [64, 38], s=72, c=["#1d4ed8", "#3b82f6"], edgecolors="white", lw=1.0, zorder=6)
    ax.annotate(
        "", xy=(-22.5, 62.5), xytext=(-25.5, 39.8),
        arrowprops=dict(arrowstyle="<->", color="#1d4ed8", lw=1.4, ls="--"), zorder=5,
    )
    ax.text(
        -15, 51, "NAO Dipole\n(Lead-0 diag.)",
        ha="left", va="center", fontsize=7.3, fontweight="bold", color="#1e3a8a",
        bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#3b82f6", alpha=0.93), zorder=6,
    )

    ax.add_patch(
        mpatches.Rectangle((-90.5, 34.0), 9.5, 3.8, facecolor="#dc2626", alpha=0.45, edgecolor="#991b1b", lw=1.8, zorder=7)
    )
    ax.annotate(
        "Tennessee Valley Box (4.29× HUC-06 1° mask)\n+ Exact HUC-06 & 8 USGS Gauges (13.9% watershed)",
        xy=(-85.5, 37.9), xytext=(-115, 54.5),
        ha="center", va="bottom", fontsize=7.2, fontweight="bold", color="#991b1b",
        bbox=dict(boxstyle="round,pad=0.25", fc="#fef2f2", ec="#dc2626", lw=1.0),
        arrowprops=dict(arrowstyle="->", color="#991b1b", lw=1.3, connectionstyle="arc3,rad=-0.15"), zorder=8,
    )
    ax.annotate(
        "", xy=(-91.0, 35.5), xytext=(-138, 5.5),
        arrowprops=dict(arrowstyle="->", color="#b45309", lw=1.2, ls=":", connectionstyle="arc3,rad=-0.22"), zorder=5,
    )

    ax_in = ax.inset_axes([0.48, 0.045, 0.50, 0.42])
    ax_in.set_facecolor("#f8fafc")
    ax_in.add_patch(
        mpatches.Rectangle((-90.5, 34.0), 9.5, 3.8, facecolor="#fee2e2", alpha=0.28, edgecolor="#991b1b", lw=1.2)
    )
    ax_in.axvline(-84.5, color="#334155", ls="--", lw=1.0, zorder=3)
    for nm, lon, lat, hcdn, sb, (dx, dy, ha, va) in GAUGE_COORDS:
        col = "#0f766e" if sb == "east" else "#1d4ed8"
        mk = "o" if hcdn else "s"
        ax_in.scatter([lon], [lat], s=32, c=col, marker=mk, edgecolors="white", lw=0.6, zorder=5)
        ax_in.text(lon + dx, lat + dy, nm, fontsize=6.0, color=col, fontweight="bold", ha=ha, va=va, zorder=6)

    ax_in.text(-82.0, 37.76, "East (4)\n17.6k mi²", fontsize=6.1, color="#0f766e", fontweight="bold", ha="center", va="top")
    ax_in.text(-87.7, 37.60, "Central–West (4)\n18.4k mi²", fontsize=6.1, color="#1d4ed8", fontweight="bold", ha="center", va="top")
    ax_in.text(-84.40, 34.08, "84.5°W", fontsize=5.8, color="#334155", ha="left", va="bottom", style="italic")
    ax_in.text(-90.35, 34.08, "● HCDN (7)  ■ Min.reg. (1)", fontsize=5.7, color="0.25", ha="left", va="bottom")
    ax_in.set_xlim(-90.9, -80.7)
    ax_in.set_ylim(33.8, 38.08)
    ax_in.set_xticks([-90, -87, -84, -81])
    ax_in.set_xticklabels(["90°W", "87°W", "84°W", "81°W"], fontsize=6.2)
    ax_in.set_yticks([34, 36, 38])
    ax_in.set_yticklabels(["34°N", "36°N", "38°N"], fontsize=6.2)
    ax_in.set_title("8 USGS Gauges & 84.5°W Split (1° HUC-06: 35,976 mi²)", fontsize=6.6, fontweight="bold", pad=2.5)
    for sp in ax_in.spines.values():
        sp.set_visible(True)
        sp.set_linewidth(0.75)

    ax.set_title("(a) Study Domain, Teleconnections, and 8-Gauge Network", loc="left", fontweight="bold")
    ax.spines["top"].set_visible(True)
    ax.spines["right"].set_visible(True)

    ax = axes[1]
    skeys = ["DJF", "MAM", "JJA", "SON"]
    x = np.arange(4)
    p_huc = [float(np.mean(_seasonal_series(era5_exact["huc06_tp_mm_day"], s)[1])) for s in skeys]
    ssro_huc = [float(np.mean(_seasonal_series(era5_exact["huc06_ssro_mm_day"], s)[1])) for s in skeys]
    sro_huc = [float(np.mean(_seasonal_series(era5_exact["huc06_sro_mm_day"], s)[1])) for s in skeys]
    cpc_ro = [float(np.mean(_seasonal_series(cpc_hy["cpc_div_runoff_mm_day"], s)[1])) for s in skeys]
    usgs_q = [float(np.mean(_seasonal_series(usgs_ex["r_all8_avail_aw_mm_day"], s)[1])) for s in skeys]
    t_huc = [float(np.mean(_seasonal_series(era5_exact["huc06_t2m_C"], s)[1])) for s in skeys]

    w = 0.20
    ax.bar(x - 1.5 * w, p_huc, width=w, color="#0284c7", alpha=0.88, label="ERA5 HUC-06 Precip")
    ax.bar(x - 0.5 * w, ssro_huc, width=w, color="#0f766e", label="ERA5 Subsurface RO (75%)")
    ax.bar(x - 0.5 * w, sro_huc, bottom=ssro_huc, width=w, color="#99f6e4", edgecolor="#0f766e", lw=0.6, label="ERA5 Surface RO")
    ax.bar(x + 0.5 * w, cpc_ro, width=w, color="#7c3aed", alpha=0.85, label="NOAA CPC Div. Runoff")
    ax.bar(x + 1.5 * w, usgs_q, width=w, color="#d97706", alpha=0.90, label="USGS 8-Gauge Q")

    ax.set_xticks(x)
    ax.set_xticklabels(["DJF\n(Winter)", "MAM\n(Spring)", "JJA\n(Summer)", "SON\n(Autumn)"])
    ax.set_ylim(0, 6.4)
    ax.set_ylabel("Water Flux (mm day⁻¹)")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)

    ax2 = ax.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.plot(x, t_huc, color="#b91c1c", marker="o", lw=2.0, ms=5.2, label="ERA5 HUC-06 T2m (°C)")
    ax2.set_ylabel("2-m Air Temperature (°C)", color="#b91c1c")
    ax2.tick_params(axis="y", colors="#b91c1c")
    ax2.set_ylim(0, 35)

    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", ncol=2, frameon=True, framealpha=0.95, fontsize=6.6, columnspacing=0.8)
    ax.set_title("(b) Multi-Source Seasonal Water & Thermal Regime\n(Exact HUC-06 ERA5, NOAA CPC & USGS Specific Runoff)", loc="left", fontweight="bold")

    fig.subplots_adjust(left=0.052, right=0.945, top=0.87, bottom=0.13)
    _save_all(fig, "fig1_domain_and_teleconnections")


# ===========================================================================
# Figure 2: Atmospheric & Multi-LSM Hydrological Skill Matrix
# ===========================================================================
def make_fig2(S2: dict, S3: dict, U3: dict, V7: dict) -> None:
    fig, axes = plt.subplots(
        1, 2, figsize=(14.2, 6.4), gridspec_kw={"width_ratios": [0.88, 1.38], "wspace": 0.40}
    )

    atm_cases = [
        ("DJF Precip  L1 (3 mo)", "DJF_precip_L1_detrended_xy"),
        ("DJF Precip  L2 (6 mo)", "DJF_precip_L2_detrended_xy"),
        ("DJF Precip  L3 (9 mo)", "DJF_precip_L3_detrended_xy"),
        ("DJF Precip  L4 (12 mo)", "DJF_precip_L4_detrended_xy"),
        ("DJF Temp   L1 (3 mo)", "DJF_temp_L1_detrended_xy"),
        ("MAM Precip L1 (3 mo)", "MAM_precip_L1_detrended_xy"),
        ("MAM Temp  L1 (3 mo)", "MAM_temp_L1_detrended_xy"),
        ("JJA Precip  L1 (3 mo)", "JJA_precip_L1_detrended_xy"),
        ("JJA Temp   L1 (3 mo)", "JJA_temp_L1_detrended_xy"),
        ("SON Precip L1 (3 mo)", "SON_precip_L1_detrended_xy"),
        ("SON Temp  L1 (3 mo)", "SON_temp_L1_detrended_xy"),
    ]
    ax = axes[0]
    y = np.arange(len(atm_cases))
    ax.axvline(0.0, color="0.25", ls="--", lw=1.0, zorder=1)
    for i, (_lbl, k) in enumerate(atm_cases):
        re = S2["blocked_cv_atmospheric"]["ERA5"][k]["ordinal_main"]["rpss"]
        rd = S2["blocked_cv_atmospheric"]["Daymet"][k]["ordinal_main"]["rpss"]
        rp = S2["blocked_cv_atmospheric"]["ERA5"][k]["ordinal_persistence"]["rpss"]
        ax.errorbar(
            re["point"], i - 0.18, xerr=[[re["point"] - re["ci_lo"]], [re["ci_hi"] - re["point"]]],
            fmt="o", color="#0f766e", elinewidth=1.2, capsize=2.2, ms=4.6,
            label="ERA5 (Ordinal ONI/NAO)" if i == 0 else None, zorder=4,
        )
        ax.errorbar(
            rd["point"], i + 0.04, xerr=[[rd["point"] - rd["ci_lo"]], [rd["ci_hi"] - rd["point"]]],
            fmt="s", color="#1d4ed8", mfc="white", elinewidth=1.2, capsize=2.2, ms=4.5,
            label="Daymet V4 1-km (Ordinal)" if i == 0 else None, zorder=4,
        )
        ax.plot(
            rp["point"], i + 0.25, "^", color="#94a3b8", ms=4.3,
            label="Ordinal Persistence (ERA5)" if i == 0 else None, zorder=3,
        )
    ax.axhline(3.5, color="0.82", lw=0.8)
    ax.set_yticks(y)
    ax.set_yticklabels([c[0] for c in atm_cases], fontsize=8.0)
    ax.invert_yaxis()
    ax.set_xlim(-0.26, 0.23)
    ax.set_xlabel("RPSS [95% Block-Bootstrap CI]")
    ax.set_title(
        "(a) Atmospheric Targets (Ordinal CV, Detrended)\nZero FDR-Significant Cells Beyond Noise (0/32)",
        loc="left", fontweight="bold",
    )
    ax.xaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="lower left", frameon=True, framealpha=0.95, fontsize=7.2)

    lux = S3["c3_c4_lux_exact_huc06_audit"]
    djf = U3["djf_multilsm_4regime"]
    jja = U3["jja_multilsm_4regime"]
    p3 = V7["p3_summer_and_spatial"]

    hyd_rows = [
        ("ERA5 Box DJF Total Runoff", "djf", "era5_ro_tot"),
        ("ERA5 HUC-06 DJF Total Runoff", "lux_single", "DJF_ERA5_ro_exact_huc06_ONI_Soil"),
        ("ERA5 Box JJA Subsurface RO", "jja", "era5_ssro"),
        ("ERA5 HUC-06 JJA Subsurface RO", "lux_single", "JJA_ERA5_ssro_exact_huc06_Soil"),
        ("ERA5 HUC-06 JJA Total Runoff", "v7_jja_tot", "ERA5_HUC06_JJA_TotalRO"),
        ("NOAA CPC Div. Runoff DJF", "djf", "cpc_div_runoff"),
        ("NOAA CPC Div. Runoff JJA", "jja", "cpc_div_runoff"),
        ("USGS East Sub-Basin DJF", "djf", "east_aw"),
        ("USGS Central–West DJF", "djf", "central_west_aw"),
        ("USGS HCDN-6 Core DJF", "djf", "hcdn6_aw"),
        ("USGS All-8 Gauges DJF", "djf", "all8_aw"),
        ("USGS French Broad* JJA", "jja", "french_broad_03455000"),
        ("USGS East-3 Unimpaired JJA", "v7_east3", "East3_HCDN_noFB"),
        ("USGS All-8 Gauges JJA", "jja", "all8_aw"),
        ("USGS HCDN-6 Core JJA", "jja", "hcdn6_aw"),
    ]
    ax = axes[1]
    y2 = np.arange(len(hyd_rows))
    ax.axvline(0.0, color="0.25", ls="--", lw=1.0, zorder=1)

    lbl_era5 = lbl_cpc = lbl_q = False
    for i, (_lbl, kind, key) in enumerate(hyd_rows):
        if kind == "lux_single":
            r_e = lux[key]
            ax.errorbar(
                r_e["point"], i, xerr=[[r_e["point"] - r_e["ci_lo"]], [r_e["ci_hi"] - r_e["point"]]],
                fmt="o", color="#b91c1c", mfc="#fecaca", elinewidth=1.25, capsize=2.1, ms=4.7, zorder=5,
            )
        elif kind == "v7_jja_tot":
            r_e = p3[key]["ERA5_HUC06_Soil"]["det"]
            r_c = p3[key]["CPC_GMSM_Soil"]["det"]
            ax.errorbar(r_e["point"], i - 0.14, xerr=[[r_e["point"] - r_e["ci_lo"]], [r_e["ci_hi"] - r_e["point"]]], fmt="o", color="#b91c1c", mfc="#fecaca", elinewidth=1.2, capsize=2.0, ms=4.5, zorder=5)
            ax.errorbar(r_c["point"], i + 0.14, xerr=[[r_c["point"] - r_c["ci_lo"]], [r_c["ci_hi"] - r_c["point"]]], fmt="s", color="#0f766e", elinewidth=1.25, capsize=2.0, ms=4.5, zorder=6)
        elif kind == "v7_east3":
            blk = p3[key]
            r_e = blk["ERA5_Soil"]["det"]
            r_c = blk["CPC_GMSM_Soil"]["det"]
            r_q = blk["Lagged_MAM_Q"]["det"]
            ax.errorbar(r_e["point"], i - 0.21, xerr=[[r_e["point"] - r_e["ci_lo"]], [r_e["ci_hi"] - r_e["point"]]], fmt="o", color="#b91c1c", elinewidth=1.15, capsize=2.0, ms=4.4, zorder=4)
            ax.errorbar(r_c["point"], i, xerr=[[r_c["point"] - r_c["ci_lo"]], [r_c["ci_hi"] - r_c["point"]]], fmt="s", color="#0f766e", elinewidth=1.25, capsize=2.0, ms=4.5, zorder=6)
            ax.errorbar(r_q["point"], i + 0.21, xerr=[[r_q["point"] - r_q["ci_lo"]], [r_q["ci_hi"] - r_q["point"]]], fmt="D", color="#1d4ed8", mfc="white", elinewidth=1.1, capsize=2.0, ms=4.2, zorder=5)
        elif kind == "djf":
            blk = djf[key]
            r_e = blk["ONI_ERA5_Soil"]["detrended_xy_cv"]["rpss"]
            r_c = blk["ONI_CPC_GMSM"]["detrended_xy_cv"]["rpss"]
            r_q = blk["ONI_Q"]["detrended_xy_cv"]["rpss"]
            ax.errorbar(
                r_e["point"], i - 0.21, xerr=[[r_e["point"] - r_e["ci_lo"]], [r_e["ci_hi"] - r_e["point"]]],
                fmt="o", color="#b91c1c", elinewidth=1.15, capsize=2.0, ms=4.4,
                label="ONI + ERA5 Soil (JJA: ERA5 Soil)" if not lbl_era5 else None, zorder=4,
            )
            lbl_era5 = True
            ax.errorbar(
                r_c["point"], i, xerr=[[r_c["point"] - r_c["ci_lo"]], [r_c["ci_hi"] - r_c["point"]]],
                fmt="s", color="#0f766e", elinewidth=1.25, capsize=2.0, ms=4.5,
                label="ONI + NOAA CPC Soil (JJA: CPC Soil)" if not lbl_cpc else None, zorder=6,
            )
            lbl_cpc = True
            ax.errorbar(
                r_q["point"], i + 0.21, xerr=[[r_q["point"] - r_q["ci_lo"]], [r_q["ci_hi"] - r_q["point"]]],
                fmt="D", color="#1d4ed8", mfc="white", elinewidth=1.1, capsize=2.0, ms=4.2,
                label="ONI + Lagged Q (JJA: Lagged Q)" if not lbl_q else None, zorder=5,
            )
            lbl_q = True
        else:
            blk = jja[key]
            r_e = blk["ERA5_Soil"]["detrended_xy_cv"]["rpss"]
            r_c = blk["CPC_GMSM_Soil"]["detrended_xy_cv"]["rpss"]
            r_q = blk["Lagged_Q"]["detrended_xy_cv"]["rpss"]
            ax.errorbar(r_e["point"], i - 0.21, xerr=[[r_e["point"] - r_e["ci_lo"]], [r_e["ci_hi"] - r_e["point"]]], fmt="o", color="#b91c1c", elinewidth=1.15, capsize=2.0, ms=4.4, zorder=4)
            ax.errorbar(r_c["point"], i, xerr=[[r_c["point"] - r_c["ci_lo"]], [r_c["ci_hi"] - r_c["point"]]], fmt="s", color="#0f766e", elinewidth=1.25, capsize=2.0, ms=4.5, zorder=6)
            ax.errorbar(r_q["point"], i + 0.21, xerr=[[r_q["point"] - r_q["ci_lo"]], [r_q["ci_hi"] - r_q["point"]]], fmt="D", color="#1d4ed8", mfc="white", elinewidth=1.1, capsize=2.0, ms=4.2, zorder=5)

    ax.axhline(6.5, color="#334155", ls=":", lw=1.0)
    ax.axhline(10.5, color="0.72", lw=0.9)
    ax.text(-0.275, 6.62, "USGS Network — Winter (DJF ↓)", ha="left", va="top", fontsize=6.9, color="#334155", style="italic")
    ax.text(-0.275, 10.62, "Summer (JJA) ↓", ha="left", va="top", fontsize=6.9, color="#0f766e", style="italic", fontweight="bold")
    ax.set_yticks(y2)
    ax.set_yticklabels([c[0] for c in hyd_rows], fontsize=7.8)
    ax.invert_yaxis()
    ax.set_xlim(-0.29, 0.72)
    ax.set_xlabel("RPSS [95% Block-Bootstrap CI]")
    ax.set_title(
        "(b) Hydrological Runoff Across Land Models and USGS Gauges\nEast–West Gradient, JJA ERA5 Inflation & French Broad* Specificity",
        loc="left", fontweight="bold",
    )
    ax.xaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="lower right", frameon=True, framealpha=0.95, fontsize=6.9)

    fig.subplots_adjust(left=0.135, right=0.985, top=0.89, bottom=0.095)
    _save_all(fig, "fig2_seasonal_skill_matrix")


# ===========================================================================
# Figure 3: Reliability (with Bin Counts), Matched Head-to-Head, & Dry/Wet REV
# ===========================================================================
def make_fig3(S3: dict) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(14.4, 9.2), gridspec_kw={"hspace": 0.36, "wspace": 0.45})
    c9 = S3["c9_bootstrapped_rev_and_3cat"]

    ax = axes[0, 0]
    ax.plot([0, 1], [0, 1], color="0.3", ls="--", lw=1.0, label="Perfect reliability")
    ax.axhline(1 / 3, color="0.78", ls=":", lw=0.8)
    ax.axvline(1 / 3, color="0.78", ls=":", lw=0.8)
    rel_series = [
        ("HCDN-6 (ONI+CPC Soil)", c9["HCDN6_ONI_CPC_Soil_det"]["murphy_dry"], "#0f766e", "s", True),
        ("HCDN-6 (ONI+ERA5 Soil)", c9["HCDN6_ONI_ERA5_Soil_det"]["murphy_dry"], "#b91c1c", "o", False),
        ("HCDN-6 (Nov-1 NMME Runoff)", c9["HCDN6_Nov1_NMME_Hydro3_det"]["murphy_dry"], "#7c3aed", "D", True),
        ("HCDN-6 (ONI+Lagged Q)", c9["HCDN6_ONI_Q_det"]["murphy_dry"], "#1d4ed8", "^", False),
        ("Daymet DJF P (Oct-1 CFSv2)", c9["Daymet_DJF_P_Oct1_CFSv2"]["murphy_dry"], "#d97706", "v", False),
    ]
    for lbl, m_obj, col, mk, show_n in rel_series:
        bins = [b for b in m_obj["bins"] if b["n"] >= 2]
        if not bins:
            continue
        px = [b["mean_p"] for b in bins]
        oy = [b["obs_freq"] for b in bins]
        sz = [max(30, b["n"] * 3.4) for b in bins]
        ax.plot(px, oy, color=col, lw=1.6, alpha=0.9, zorder=3)
        ax.scatter(
            px, oy, s=sz, color=col, marker=mk, edgecolors="white", lw=0.75,
            label=f"{lbl} ({m_obj['reliability']:.3f}/{m_obj['resolution']:.3f})", zorder=4,
        )
        if show_n:
            for b in bins:
                dx = 0.0
                dy = 0.045 if col == "#0f766e" else -0.055
                if col == "#0f766e" and b["obs_freq"] > 0.92:
                    dx, dy = -0.045, -0.045
                elif col == "#0f766e" and b["mean_p"] < 0.18:
                    dx, dy = -0.035, 0.042
                ax.text(
                    np.clip(b["mean_p"] + dx, 0.04, 0.96), np.clip(b["obs_freq"] + dy, 0.04, 0.96),
                    f"n={b['n']}", fontsize=6.4, fontweight="bold", color=col, ha="center", va="center", zorder=6,
                )
    ax.text(0.03, 0.95, "Marker size & labels show bin counts (N=41–42 yr)", fontsize=6.8, color="0.3", va="top", ha="left", style="italic")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_xlabel("Forecast Probability (Dry / Low-Flow Tercile)")
    ax.set_ylabel("Observed Relative Frequency")
    ax.set_title("(a) Dry-Tercile Reliability Diagrams (Reliability / Resolution)", loc="left", fontweight="bold")
    ax.grid(True, ls=":", lw=0.55, color="0.86")
    ax.legend(loc="lower right", frameon=True, framealpha=0.95, fontsize=6.7)

    ax = axes[0, 1]
    hp = S3["c7_matched_head_to_head"]["DJF_P_Daymet"]
    hq = S3["c7_matched_head_to_head"]["DJF_Q_HCDN6_det"]
    bench = [
        ("P: Oct-1 Jul–Sep ONI (Frz)", hp["Oct1_JAS_ONI"]["rpss"], "#0f766e"),
        ("P: Oct-1 CFSv2 EMOS (Frz)", hp["Oct1_CFSv2_EMOS"]["emos_mi"]["rpss"], "#d97706"),
        ("P: Oct-1 7-Model NMME (Frz)", hp["Oct1_NMME_MME_EMOS"]["emos_mi"]["rpss"], "#b45309"),
        ("P: Nov-1 Aug–Oct ONI (Frz)", hp["Nov1_ASO_ONI"]["rpss"], "#14b8a6"),
        ("P: Nov-1 7-Model NMME (Frz)", hp["Nov1_NMME_MME_EMOS"]["emos_mi"]["rpss"], "#1d4ed8"),
        ("P: May-1 7-Model NMME (Frz)", hp["May1_NMME_MME_EMOS"]["emos_mi"]["rpss"], "#64748b"),
        ("Q: Nov-1 Aug–Oct ONI+Q (Det)", hq["Nov1_ASO_ONI_Q"]["rpss"], "#1d4ed8"),
        ("Q: Nov-1 Aug–Oct ONI+CPC (Det)", hq["Nov1_ASO_ONI_CPC_Soil"]["rpss"], "#0f766e"),
        ("Q: Nov-1 Coupled-3 RO (Det)", hq["Nov1_NMME_Hydro3_RO"]["emos_mi"]["rpss"], "#7c3aed"),
        ("Q: Nov-1 7-Model Rain→Flow", hq["Nov1_NMME_MME_P2Q"]["emos_mi"]["rpss"], "#94a3b8"),
        ("Q: May-1 Feb–Apr ONI+Q (Det)", hq["May1_FMA_ONI_Q"]["rpss"], "#334155"),
        ("Q: May-1 Coupled-2 RO (Det)", hq["May1_NMME_Hydro2_RO"]["emos_mi"]["rpss"], "#b91c1c"),
    ]
    yb = np.arange(len(bench))
    ax.axvline(0.0, color="0.25", ls="--", lw=1.0)
    ax.axhline(5.5, color="#334155", ls=":", lw=0.95)
    ax.text(0.43, 0.30, "DJF Precip\n(1983–2023, N=41)", fontsize=6.8, color="0.35", style="italic", va="top", ha="right")
    ax.text(0.43, 6.0, "USGS HCDN-6 Q\n(1983–2023, N=41)", fontsize=6.8, color="0.35", style="italic", va="top", ha="right")
    for i, (_lbl, r_obj, col) in enumerate(bench):
        ax.errorbar(
            r_obj["point"], i, xerr=[[r_obj["point"] - r_obj["ci_lo"]], [r_obj["ci_hi"] - r_obj["point"]]],
            fmt="o", color=col, elinewidth=1.3, capsize=2.3, ms=4.7, zorder=4,
        )
        star = "*" if r_obj.get("sig_pos_95") else ""
        ax.text(r_obj["ci_hi"] + 0.012, i, f"{r_obj['point']:+.3f}{star}", va="center", ha="left", fontsize=7.0, fontweight="bold", color=col)
    ax.set_yticks(yb)
    ax.set_yticklabels([b[0] for b in bench], fontsize=7.3)
    ax.invert_yaxis()
    ax.set_xlim(-0.18, 0.45)
    ax.set_xlabel("RPSS [95% Block-Bootstrap CI]")
    ax.set_title(
        "(b) Common-Period, Issue-Date-Matched Comparison\n(7-Model NMME vs. Aligned Stats; Coupled-3 Leads at Nov-1)",
        loc="left", fontweight="bold",
    )
    ax.xaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)

    ax = axes[1, 0]
    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    ax.axvline(1 / 3, color="0.5", ls=":", lw=0.9)
    dry_curves = [
        ("HCDN-6 (ONI+CPC Soil)", c9["HCDN6_ONI_CPC_Soil_det"]["dry_rev"], "#0f766e", "-", True),
        ("HCDN-6 (ONI+ERA5 Soil)", c9["HCDN6_ONI_ERA5_Soil_det"]["dry_rev"], "#b91c1c", "--", False),
        ("HCDN-6 (Nov-1 Coupled-3 RO)", c9["HCDN6_Nov1_NMME_Hydro3_det"]["dry_rev"], "#7c3aed", "-.", True),
        ("HCDN-6 (ONI+Lagged Q)", c9["HCDN6_ONI_Q_det"]["dry_rev"], "#1d4ed8", ":", False),
    ]
    for lbl, r_obj, col, ls, shade in dry_curves:
        cl = np.asarray(r_obj["cl_grid"], dtype=float)
        rv = np.asarray([np.nan if v is None else v for v in r_obj["rev"]], dtype=float)
        lo = np.asarray([np.nan if v is None else v for v in r_obj["ci_lo"]], dtype=float)
        hi = np.asarray([np.nan if v is None else v for v in r_obj["ci_hi"]], dtype=float)
        ax.plot(cl, rv, color=col, ls=ls, lw=1.9, label=f"{lbl} (iREV={r_obj['integrated_pos_rev']:.2f})")
        if shade:
            ax.fill_between(cl, lo, hi, color=col, alpha=0.14)
    ax.text(0.07, -0.40, "95% CI > 0: CPC [0.10–0.15],\nCoupled-3 [0.10–0.20], ONI+Q [0.10]", fontsize=6.7, color="0.3", va="bottom", ha="left", style="italic")
    ax.set_xlim(0.05, 0.80)
    ax.set_ylim(-0.45, 0.96)
    ax.set_xlabel("Operator Cost–Loss Ratio (C / L)")
    ax.set_ylabel("Dry-Tercile REV [95% CI shaded]")
    ax.set_title(
        "(c) Dry-Winter (c=0) Cost–Loss REV — Refill / Budget Hedging\n(Positive Bootstrapped Value for CPC Soil & Coupled-3 Runoff)",
        loc="left", fontweight="bold",
    )
    ax.grid(True, ls=":", lw=0.6, color="0.85")
    ax.legend(loc="upper right", frameon=True, framealpha=0.95, fontsize=6.8)

    ax = axes[1, 1]
    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    ax.axvline(1 / 3, color="0.5", ls=":", lw=0.9)
    wet_curves = [
        ("HCDN-6 Wet (ONI+CPC Soil)", c9["HCDN6_ONI_CPC_Soil_det"]["wet_rev"], "#0f766e", "-", True),
        ("HCDN-6 Wet (ONI+ERA5 Soil)", c9["HCDN6_ONI_ERA5_Soil_det"]["wet_rev"], "#b91c1c", "--", False),
        ("HCDN-6 Wet (Nov-1 Coupled-3 RO)", c9["HCDN6_Nov1_NMME_Hydro3_det"]["wet_rev"], "#7c3aed", "-.", True),
        ("HCDN-6 Wet (ONI+Lagged Q)", c9["HCDN6_ONI_Q_det"]["wet_rev"], "#1d4ed8", ":", False),
    ]
    for lbl, r_obj, col, ls, shade in wet_curves:
        cl = np.asarray(r_obj["cl_grid"], dtype=float)
        rv = np.asarray([np.nan if v is None else v for v in r_obj["rev"]], dtype=float)
        lo = np.asarray([np.nan if v is None else v for v in r_obj["ci_lo"]], dtype=float)
        hi = np.asarray([np.nan if v is None else v for v in r_obj["ci_hi"]], dtype=float)
        ax.plot(cl, rv, color=col, ls=ls, lw=1.9, label=f"{lbl} (iREV={r_obj['integrated_pos_rev']:.2f})")
        if shade:
            ax.fill_between(cl, lo, hi, color=col, alpha=0.14)
    ax.axvspan(0.10, 0.35, color="#fef3c7", alpha=0.48, zorder=0)
    ax.text(0.225, -0.40, "Low C/L flood zone\n(0 models CI > 0)", ha="center", va="bottom", fontsize=7.0, color="#92400e", style="italic")
    ax.set_xlim(0.05, 0.80)
    ax.set_ylim(-0.45, 0.96)
    ax.set_xlabel("Operator Cost–Loss Ratio (C / L)")
    ax.set_ylabel("Wet-Tercile REV [95% CI shaded]")
    ax.set_title(
        "(d) Wet-Winter (c=2) Cost–Loss REV — Flood-Control Check\n(95% CIs Span Zero Across Flood Zone; Distinct from Dry Value)",
        loc="left", fontweight="bold",
    )
    ax.grid(True, ls=":", lw=0.6, color="0.85")
    ax.legend(loc="upper right", frameon=True, framealpha=0.95, fontsize=6.8)

    fig.subplots_adjust(left=0.06, right=0.985, top=0.93, bottom=0.08)
    _save_all(fig, "fig3_calibration_and_rev")


# ===========================================================================
# Figure 4: 7-Model Operational NOAA NMME Multi-Model Assessment
# ===========================================================================
def make_fig4(S3: dict, V7: dict) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(14.4, 9.2), gridspec_kw={"hspace": 0.39, "wspace": 0.44})

    ax = axes[0, 0]
    n34 = S3["nmme_nino34_skill"]
    indiv_models = [
        "COLA-CCSM4", "COLA-CESM1", "NCEP-CFSv2", "CanSIPS-IC3",
        "NASA-GEOSS2S", "GFDL-FLOR-A06", "GFDL-SPEAR",
    ]
    leads = np.array([1, 2, 3])
    nov_keys = ["Nov_L1_DJF", "Nov_L2_MAM", "Nov_L3_JJA"]
    may_keys = ["May_L1_JJA", "May_L2_SON", "May_L3_DJF"]

    rng_offsets = np.linspace(-0.075, 0.075, len(indiv_models))
    for j, m in enumerate(indiv_models):
        y_nov = [n34[k][m]["r"] if m in n34[k] else np.nan for k in nov_keys]
        y_may = [n34[k][m]["r"] if m in n34[k] else np.nan for k in may_keys]
        ax.scatter(
            leads - 0.14 + rng_offsets[j] * 0.6, y_nov, s=22, color="#93c5fd", edgecolor="#1d4ed8",
            lw=0.45, alpha=0.85, zorder=3, label="7 Individual NMME Models (Nov)" if j == 0 else None,
        )
        ax.scatter(
            leads + 0.14 + rng_offsets[j] * 0.6, y_may, s=22, color="#99f6e4", edgecolor="#0f766e",
            lw=0.45, alpha=0.85, zorder=3, label="7 Individual NMME Models (May)" if j == 0 else None,
        )

    for lbl, ks, col, mk, off in [
        ("7-Model NMME Mean — 1 Nov Init", nov_keys, "#1d4ed8", "o", -0.14),
        ("7-Model NMME Mean — 1 May Init", may_keys, "#0f766e", "s", +0.14),
    ]:
        rp = np.array([n34[k]["NMME_MME_ALL"]["r"] for k in ks])
        rl = np.array([n34[k]["NMME_MME_ALL"]["ci_lo"] for k in ks])
        rh = np.array([n34[k]["NMME_MME_ALL"]["ci_hi"] for k in ks])
        ax.errorbar(
            leads + off, rp, yerr=[rp - rl, rh - rp],
            fmt=f"-{mk}", color=col, lw=2.1, capsize=3.2, ms=5.8, label=lbl, zorder=5,
        )
        for xi, yi, rhi in zip(leads + off, rp, rh):
            ax.text(xi, min(1.03, rhi + 0.018), f"{yi:.2f}", ha="center", va="bottom", fontsize=7.0, fontweight="bold", color=col)

    oct_mme = n34["Oct_L1_DJF"]["NMME_MME_ALL"]
    aug_mme = n34["Aug_L2_DJF"]["NMME_MME_ALL"]
    ax.scatter([1.34], [oct_mme["r"]], s=58, marker="D", color="#d97706", edgecolor="white", lw=0.8, zorder=6,
               label=f"Oct-1→DJF (r={oct_mme['r']:.2f}) & Aug-1→DJF (r={aug_mme['r']:.2f})")
    ax.scatter([2.34], [aug_mme["r"]], s=58, marker="D", color="#d97706", edgecolor="white", lw=0.8, zorder=6)

    ax.axhline(0.5, color="0.65", ls=":", lw=0.9)
    ax.set_xticks(leads)
    ax.set_xticklabels(["Lead 1 (3 mo)\nNov→DJF | May→JJA", "Lead 2 (6 mo)\nNov→MAM | May→SON", "Lead 3 (9 mo)\nNov→JJA | May→DJF"], fontsize=7.5)
    ax.set_xlim(0.55, 3.55)
    ax.set_ylim(0.35, 1.09)
    ax.set_ylabel("Niño-3.4 Correlation vs. ERA5 (r)")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="lower left", frameon=True, framealpha=0.95, fontsize=6.6)
    ax.set_title("(a) 7-Model Operational NMME Niño-3.4 Skill (1982–2024)\n(Mean r = 0.80 at 9 mo Across Spring Barrier; CanSIPS 0.88–0.98)", loc="left", fontweight="bold")

    ax = axes[0, 1]
    nd = S3["nmme_direct_verification"]
    c_exp = V7["p2_nmme_rigor"]["nmme_causal_expanding_cv"]
    dyn_cases = [
        ("Feb→MAM P Daymet (5-model)", "Feb_L1_MAM_P_Daymet", "NMME_MME5", "Feb_L1_MAM_P_MME5"),
        ("Feb→MAM P Daymet (7-model)", "Feb_L1_MAM_P_Daymet", "NMME_MME_ALL", "Feb_L1_MAM_P_MME7"),
        ("Nov→DJF P Daymet (5-model)", "Nov_L1_DJF_P_Daymet", "NMME_MME5", "Nov_L1_DJF_P_MME5"),
        ("Oct→DJF P Daymet (6-mod ex-CFS)", "v7_oct6", None, "Oct_L1_DJF_P_MME6_exCFSv2"),
        ("Aug→SON T2m Frz (7-model)", "Aug_L1_SON_T_ERA5_frz", "NMME_MME_ALL", "Aug_L1_SON_T_MME7_ERA5_const"),
        ("Feb→MAM T2m Frz (7-model)", "Feb_L1_MAM_T_ERA5_frz", "NMME_MME_ALL", "Feb_L1_MAM_T_MME7_ERA5_const"),
        ("May→JJA T2m Det (7-model)", "May_L1_JJA_T_ERA5_det", "NMME_MME_ALL", "May_L1_JJA_T_MME7_ERA5_lin"),
        ("May→JJA T2m Det (SPEAR, N=34)", "May_L1_JJA_T_ERA5_det", "GFDL-SPEAR", "May_L1_JJA_T_SPEAR_ERA5_lin"),
        ("Nov→DJF RO East (Coupled-3)", "Nov_L1_DJF_RO_East_det", "NMME_Hydro3", "Nov_L1_DJF_RO_Hydro3_East_lin"),
        ("Nov→DJF RO All-8 (Coupled-3)", "Nov_L1_DJF_RO_All8_det", "NMME_Hydro3", None),
        ("Nov→DJF RO HCDN-6 (Coupled-3)", "Nov_L1_DJF_RO_HCDN6_det", "NMME_Hydro3", "Nov_L1_DJF_RO_Hydro3_HCDN6_lin"),
        ("Aug→DJF RO HCDN-6 (Coupled-3)", "Aug_L2_DJF_RO_HCDN6_det", "NMME_Hydro3", "Aug_L2_DJF_RO_Hydro3_HCDN6_const"),
        ("Nov→DJF Rain-to-Flow HCDN-6", "Nov_L1_DJF_P2Q_HCDN6_det", "NMME_MME_ALL", "Nov_L1_DJF_P2Q_MME7_HCDN6_const"),
        ("May→DJF RO HCDN-6 (Coupled-2)", "May_L3_DJF_RO_HCDN6_det", "NMME_Hydro2", "May_L3_DJF_RO_Hydro2_HCDN6_const"),
    ]
    yd = np.arange(len(dyn_cases))
    ax.axvline(0.0, color="0.25", ls="--", lw=1.0)
    ax.axhline(7.5, color="#334155", ls=":", lw=0.9)
    oct6_blk = V7["p2_nmme_rigor"]["oct_djf_p_ex_cfsv2"]["6model_exCFSv2_Daymet"]
    for i, (_lbl, ck, mk, exp_k) in enumerate(dyn_cases):
        blk = oct6_blk if ck == "v7_oct6" else nd[ck][mk]
        rh = blk["emos_mi"]["rpss"]
        rc = blk["r_ensmean"]["r"]
        ax.errorbar(
            rh["point"], i - 0.14, xerr=[[rh["point"] - rh["ci_lo"]], [rh["ci_hi"] - rh["point"]]],
            fmt="o", color="#0f766e", elinewidth=1.35, capsize=2.2, ms=4.7,
            label="Calibrated EMOS (Blocked CV)" if i == 0 else None, zorder=5,
        )
        if exp_k is not None and exp_k in c_exp:
            re = c_exp[exp_k]["rpss"]
            ax.errorbar(
                re["point"], i + 0.18, xerr=[[re["point"] - re["ci_lo"]], [re["ci_hi"] - re["point"]]],
                fmt="D", color="#7c3aed", mfc="white", elinewidth=1.1, capsize=2.0, ms=4.2,
                label="Causal Expanding EMOS (1998–24)" if i == 0 else None, zorder=4,
            )
        ax.text(0.695, i, f"r={rc:+.2f}", va="center", ha="right", fontsize=6.8, color="#334155")
    ax.set_yticks(yd)
    ax.set_yticklabels([c[0] for c in dyn_cases], fontsize=7.2)
    ax.invert_yaxis()
    ax.set_xlim(-0.30, 0.72)
    ax.set_xlabel("Calibrated EMOS RPSS [95% Block-Bootstrap CI]")
    ax.set_title(
        "(b) Deployable NMME EMOS Skill (Blocked vs. Causal Expanding CV)\n(Spring P +0.21/+0.30*, Coupled East RO +0.36/+0.34*, SPEAR JJA +0.17*)",
        loc="left", fontweight="bold",
    )
    ax.xaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="lower left", frameon=True, framealpha=0.95, fontsize=6.6)

    ax = axes[1, 0]
    diag = S3["nmme_cfsv2_vs_mme_diagnosis"]
    obs_r_n34_p = S3["c8_physical_mechanism_attribution"]["ERA5_obs"]["r_N34_P"]
    order = [
        ("COLA-CESM1", "COLA-CESM1"),
        ("COLA-CCSM4", "COLA-CCSM4"),
        ("ERA5 Obs.", None),
        ("CanSIPS", "CanSIPS-IC3"),
        ("NASA-GEOSS2S", "NASA-GEOSS2S"),
        ("GFDL-SPEAR", "GFDL-SPEAR"),
        ("GFDL-FLOR", "GFDL-FLOR-A06"),
        ("CFSv2", "NCEP-CFSv2"),
    ]
    xc = np.arange(len(order))
    wc = 0.34
    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    r_int_vals = [obs_r_n34_p if k is None else diag[k]["r_internal_N34_P"] for _, k in order]
    r_ext_vals = [np.nan if k is None else diag[k]["r_obs_N34_fcst_P"] for _, k in order]
    bar_cols = [
        "#d97706" if k is None else ("#dc2626" if k == "NCEP-CFSv2" else "#0f766e")
        for _, k in order
    ]
    b1 = ax.bar(xc - wc / 2, r_int_vals, width=wc, color=bar_cols, alpha=0.90, label="Internal r(Fcst Niño-3.4, Fcst DJF P)")
    b2 = ax.bar(
        xc + wc / 2, [0.0 if np.isnan(v) else v for v in r_ext_vals],
        width=wc, color="#64748b", alpha=0.65, label="External r(Obs Niño-3.4, Fcst DJF P)",
    )
    for idx_k, rect in enumerate(b2):
        if np.isnan(r_ext_vals[idx_k]):
            rect.set_visible(False)
    for rect, val in zip(b1, r_int_vals):
        ax.text(
            rect.get_x() + rect.get_width() / 2,
            val + (0.025 if val >= 0 else -0.032),
            f"{val:+.2f}", ha="center", va="bottom" if val >= 0 else "top",
            fontsize=6.8, fontweight="bold",
            color="#991b1b" if val < -0.3 else ("#92400e" if abs(val - obs_r_n34_p) < 1e-6 else "#0f766e"),
        )
    ax.annotate(
        "CFSv2 outlier: wrong-sign (-0.49)\n& 2011 CFSR→CDASv2 flip in\nr(fcst P, obs P): +0.17 → -0.24",
        xy=(7 - wc / 2, -0.49), xytext=(3.85, -0.58),
        fontsize=6.6, fontweight="bold", color="#991b1b", ha="center", va="center",
        bbox=dict(boxstyle="round,pad=0.25", fc="#fef2f2", ec="#dc2626", lw=0.95),
        arrowprops=dict(arrowstyle="->", color="#dc2626", lw=1.15),
    )
    ax.set_xticks(xc)
    ax.set_xticklabels([o[0] for o in order], fontsize=7.1, rotation=18, ha="right")
    ax.set_ylim(-0.76, 0.74)
    ax.set_ylabel("ENSO → Regional DJF Precip Correlation (r)")
    ax.set_title("(c) Oct-1 CFSv2 Diagnosis vs. 7-Model NMME Archive\n(CFSv2 Is a Wrong-Sign Outlier; COLA & CanSIPS Match ERA5)", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="upper right", frameon=True, framealpha=0.95, fontsize=6.6)

    ax = axes[1, 1]
    c8 = S3["c8_physical_mechanism_attribution"]
    n_cc = c8["Nov_L1_DJF"]["COLA-CCSM4"]
    n_ce = c8["Nov_L1_DJF"]["COLA-CESM1"]
    m_cc = c8["May_L3_DJF"]["COLA-CCSM4"]
    m_ce = c8["May_L3_DJF"]["COLA-CESM1"]
    obs = c8["ERA5_obs"]

    cats = [
        "Init Soil→RO\nr(soil, RO)",
        "Raw ENSO→RO\nr(N34, RO)",
        "Coupled ENSO→RO\npartial r | soil",
        "Non-Precip RO\npartial r | P",
        "Gulf→Regional P\nr(Gulf, P)",
    ]
    x4 = np.arange(len(cats))
    w4 = 0.19
    v_n_cc = [n_cc["r_sw0_RO"], n_cc["r_ensmean_N34_RO"], n_cc["partial_r_N34_RO_given_sw0"]["r"], n_cc["partial_r_N34_RO_given_P"]["r"], n_cc["r_ensmean_Gulf_P"]]
    v_n_ce = [n_ce["r_sw0_RO"], n_ce["r_ensmean_N34_RO"], n_ce["partial_r_N34_RO_given_sw0"]["r"], n_ce["partial_r_N34_RO_given_P"]["r"], n_ce["r_ensmean_Gulf_P"]]
    v_m_cc = [m_cc["r_sw0_RO"], m_cc["r_ensmean_N34_RO"], m_cc["partial_r_N34_RO_given_sw0"]["r"], m_cc["partial_r_N34_RO_given_P"]["r"]]
    v_m_ce = [m_ce["r_sw0_RO"], m_ce["r_ensmean_N34_RO"], m_ce["partial_r_N34_RO_given_sw0"]["r"], m_ce["partial_r_N34_RO_given_P"]["r"]]

    ax.axhline(0.0, color="0.25", ls="--", lw=0.9)
    ax.bar(x4 - 1.5 * w4, v_n_cc, width=w4, color="#93c5fd", edgecolor="#1d4ed8", lw=0.7, label="COLA-CCSM4 Nov-L1")
    ax.bar(x4 - 0.5 * w4, v_n_ce, width=w4, color="#1d4ed8", label="COLA-CESM1 Nov-L1")
    ax.bar(x4[:4] + 0.5 * w4, v_m_cc, width=w4, color="#5eead4", edgecolor="#0f766e", lw=0.7, label="COLA-CCSM4 May-L3")
    ax.bar(x4[:4] + 1.5 * w4, v_m_ce, width=w4, color="#0f766e", label="COLA-CESM1 May-L3")
    # Separate explicit legend entries for Gulf-SST bars!
    spear_g = c8["Nov_L1_DJF"]["GFDL-SPEAR"]["r_ensmean_Gulf_P"]
    obs_g = obs["r_Gulf_P"]
    ax.bar([4 + 0.5 * w4], [spear_g], width=w4, color="#a78bfa", edgecolor="#6d28d9", lw=0.7, label="GFDL-SPEAR Nov-L1 (Gulf)")
    ax.bar([4 + 1.5 * w4], [obs_g], width=w4, color="#f59e0b", edgecolor="#b45309", lw=0.7, label="ERA5 Obs. DJF (Gulf)")

    ax.text(0 - 0.5 * w4, v_n_ce[0] + 0.02, "+0.73", ha="center", va="bottom", fontsize=6.6, fontweight="bold", color="#1d4ed8")
    ax.text(2 - 1.5 * w4, v_n_cc[2] + 0.02, "+0.46", ha="center", va="bottom", fontsize=6.6, fontweight="bold", color="#1d4ed8")
    ax.text(2 + 1.5 * w4, v_m_ce[2] + 0.02, "+0.86", ha="center", va="bottom", fontsize=6.7, fontweight="bold", color="#0f766e")
    ax.text(4 + 0.45 * w4, spear_g + 0.02, "+0.56", ha="center", va="bottom", fontsize=6.5, fontweight="bold", color="#6d28d9")
    ax.text(4 + 1.65 * w4, obs_g + 0.02, "+0.41", ha="center", va="bottom", fontsize=6.5, fontweight="bold", color="#b45309")

    ax.set_xticks(x4)
    ax.set_xticklabels(cats, fontsize=6.8)
    ax.set_xlim(-0.55, 4.78)
    ax.set_ylim(-0.18, 1.06)
    ax.set_ylabel("DJF Mechanism Correlation (r)")
    ax.set_title("(d) Multi-Model Physical Mechanism Attribution\n(Dual Soil + ENSO at Nov-L1; Pure ENSO at May-L3; Gulf Gap)", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="upper left", ncol=2, frameon=True, framealpha=0.95, fontsize=6.1, columnspacing=0.8)

    fig.subplots_adjust(left=0.058, right=0.985, top=0.93, bottom=0.10)
    _save_all(fig, "fig4_nmme_multimodel_assessment")


# ===========================================================================
# Figure 5: Three-Way Drift, SYMMETRIC Prospective Shootout (+CIs), Lag Bias & Normals
# ===========================================================================
def make_fig5(S2: dict, V7: dict, era5_exact: dict, cpc_hy: dict, usgs_ex: dict) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(13.8, 8.9), gridspec_kw={"hspace": 0.39, "wspace": 0.25})

    # Panel (a): Three-Way Secular Winter Hydrology Drift
    ax = axes[0, 0]
    y_e, v_e = _seasonal_series(era5_exact["ssro_mm_day"], "DJF", 1983, 2024)
    y_c, v_c = _seasonal_series(cpc_hy["cpc_div_runoff_mm_day"], "DJF", 1983, 2024)
    y_u, v_u = _seasonal_series(usgs_ex["r_all8_avail_aw_mm_day"], "DJF", 1983, 2024)

    ze = (v_e - np.mean(v_e[y_e <= 2007])) / np.std(v_e[y_e <= 2007])
    zc = (v_c - np.mean(v_c[y_c <= 2007])) / np.std(v_c[y_c <= 2007])
    zu = (v_u - np.mean(v_u[y_u <= 2007])) / np.std(v_u[y_u <= 2007])

    se, ie = np.polyfit(y_e, ze, 1)
    sc, ic = np.polyfit(y_c, zc, 1)
    su, iu = np.polyfit(y_u, zu, 1)

    ax.axhline(0.0, color="0.5", ls=":", lw=0.8)
    ax.axvline(2007.0, color="#b45309", ls=":", lw=1.0, alpha=0.85)
    ax.axvline(2008.5, color="0.35", ls="-.", lw=0.95)
    ax.plot(y_e, ze, color="#b45309", lw=1.4, marker="s", ms=2.8, alpha=0.88,
            label="ERA5 DJF Subsurface RO (-10.2%; 09–23 [8,3,4])")
    ax.plot(y_e, se * y_e + ie, color="#b45309", lw=1.65, ls="--")
    ax.plot(y_c, zc, color="#7c3aed", lw=1.4, marker="^", ms=3.0, alpha=0.88,
            label="NOAA CPC Div. DJF Runoff (+20.7%; [4,4,7])")
    ax.plot(y_c, sc * y_c + ic, color="#7c3aed", lw=1.55, ls="--")
    ax.plot(y_u, zu, color="#0f766e", lw=1.6, marker="o", ms=3.1, alpha=0.94,
            label="USGS 8-Gauge DJF Flow (+22.8%; [3,3,9])")
    ax.plot(y_u, su * y_u + iu, color="#0f766e", lw=1.65, ls="--")
    ax.text(2006.3, 5.10, "2007\nASCAT", fontsize=6.5, color="#b45309", ha="right", va="top", fontweight="bold")
    ax.text(2009.2, 5.10, "2009–23\nprospective", fontsize=6.8, color="0.35", va="top")
    ax.set_xlim(1982, 2025)
    ax.set_ylim(-2.55, 5.40)
    ax.set_ylabel("DJF Standardized Anomaly (1983–2007 σ)")
    ax.set_xlabel("Year")
    ax.set_title("(a) Three-Way Winter Drift: Only Coupled ERA5 Dried\n(NOAA CPC & USGS Wetted; Non-Conservative ERA5 LDAS Sink)", loc="left", fontweight="bold")
    ax.grid(True, ls=":", lw=0.55, color="0.86")
    ax.legend(loc="lower left", frameon=True, framealpha=0.95, fontsize=6.7)

    # Panel (b): 100% SYMMETRIC Prospective 2009-2023 Winter Comparison on HCDN-6 WITH 95% CIs!
    ax = axes[0, 1]
    sp = V7["p4_drift_and_adaptive_normals"]["symmetric_prospective_2009_2023_hcdn6"]
    systems = [
        ("ONI +\nERA5 Soil", "ONI_ERA5_Soil"),
        ("ONI +\nCPC Soil", "ONI_CPC_Soil"),
        ("ONI +\nLagged Q", "ONI_Q"),
        ("Nov-1 NMME\nCoupled-3", "Nov1_NMME_Coupled3_RO"),
    ]
    xg = np.arange(len(systems))
    wg = 0.25
    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    reg_specs = [
        ("Frozen 1983–2007", "frozen", -wg, "#b91c1c"),
        ("Rolling 25-yr", "rolling25", 0.0, "#1d4ed8"),
        ("Causal Exp. Linear", "causal_expanding_linear", +wg, "#0f766e"),
    ]
    for rlbl, rkey, dx, col in reg_specs:
        pts = [sp[sk][rkey]["rpss"]["point"] for _, sk in systems]
        los = [sp[sk][rkey]["rpss"]["point"] - sp[sk][rkey]["rpss"]["ci_lo"] for _, sk in systems]
        his = [sp[sk][rkey]["rpss"]["ci_hi"] - sp[sk][rkey]["rpss"]["point"] for _, sk in systems]
        sigs = [sp[sk][rkey]["rpss"]["sig_pos_95"] for _, sk in systems]
        bars = ax.bar(xg + dx, pts, width=wg * 0.90, color=col, alpha=0.88, label=rlbl, zorder=3)
        ax.errorbar(xg + dx, pts, yerr=[los, his], fmt="none", ecolor="0.18", elinewidth=1.0, capsize=2.4, zorder=4)
        for rect, pt, hi_e, sg in zip(bars, pts, his, sigs):
            st = "*" if sg else ""
            ypos = pt + hi_e + 0.022 if pt >= 0 else pt - los[bars.index(rect)] - 0.026
            ax.text(
                rect.get_x() + rect.get_width() / 2, ypos,
                f"{pt:+.2f}{st}", ha="center", va="bottom" if pt >= 0 else "top",
                fontsize=6.3, fontweight="bold", color=col,
            )
    ax.set_xticks(xg)
    ax.set_xticklabels([s[0] for s in systems], fontsize=7.8)
    ax.set_xlim(-0.55, 3.55)
    ax.set_ylim(-0.46, 0.72)
    ax.set_ylabel("Prospective 2009–2023 HCDN-6 RPSS [95% CI]")
    ax.set_title("(b) Symmetric Prospective Winter Comparison (HCDN-6, n=15)\nAll 3 Normal Regimes with 95% CIs (2009–23 Wet Regime [3,3,9])", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="lower right", frameon=True, framealpha=0.95, fontsize=6.7)

    # Panel (c): 60-Season-Year ERA5 T2m Lag-Bias Audit
    ax = axes[1, 0]
    lb = S2["c1_all_seasons_normal_lag_bias"]["ERA5"]["temp"]
    norm_keys = [
        ("Frozen\n83–07", "frozen"),
        ("Roll\nW=30", "rolling_W30"),
        ("Roll\nW=25", "rolling_W25"),
        ("Roll\nW=15", "rolling_W15"),
        ("Roll\nW=10", "rolling_W10"),
        ("Causal\nExp.Lin.", "expanding_linear"),
    ]
    xn = np.arange(len(norm_keys))
    wn = 0.25
    lo = [lb[k][0] for _, k in norm_keys]
    nr = [lb[k][1] for _, k in norm_keys]
    hi = [lb[k][2] for _, k in norm_keys]
    ax.axhline(20.0, color="0.25", ls="--", lw=1.0, label="Stationary target (20/60)")
    ax.bar(xn - wn, lo, width=wn, color="#1d4ed8", label="Cool (lower)")
    ax.bar(xn, nr, width=wn, color="#94a3b8", label="Near-normal")
    ax.bar(xn + wn, hi, width=wn, color="#b91c1c", label="Hot (upper)")
    for xi, vh in zip(xn, hi):
        ax.text(xi + wn, vh + 0.6, f"{vh}", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color="#991b1b")
    ax.set_xticks(xn)
    ax.set_xticklabels([n[0] for n in norm_keys], fontsize=7.6)
    ax.set_ylim(0, 46)
    ax.set_ylabel("Count out of 60 Season-Years (2009–2023)")
    ax.set_title("(c) ERA5 T2m Normal Lag-Bias Audit (All 4 Seasons)\nW=25 Still Labels 52% Hot; Causal Linear Restores [21,17,22]", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="upper right", ncol=2, frameon=True, framealpha=0.95, fontsize=6.8)

    # Panel (d): Adaptive Normal Holdout Skill Across All Regimes (2009-2023)
    ax = axes[1, 1]
    regimes = [
        ("Frozen\n83–07", "frozen_1983_2007"),
        ("Roll\nW=30", "rolling_W30"),
        ("Roll\nW=25", "rolling_W25"),
        ("Roll\nW=15", "rolling_W15"),
        ("Roll\nW=10", "rolling_W10"),
        ("Causal\nExp.Lin.", "causal_expanding_linear"),
    ]
    xr = np.arange(len(regimes))
    ns_e_p = S2["c1_nao_factorial_and_normals"]["ERA5"]["normal_sweep_djf_oni_precip_lead1_ordinal"]
    ns_d_p = S2["c1_nao_factorial_and_normals"]["Daymet"]["normal_sweep_djf_oni_precip_lead1_ordinal"]
    ns_e_t = S2["c1_nao_factorial_and_normals"]["ERA5"]["normal_sweep_djf_nao_lead0_ordinal"]
    ns_d_t = S2["c1_nao_factorial_and_normals"]["Daymet"]["normal_sweep_djf_nao_lead0_ordinal"]

    yp_e = [ns_e_p[k]["rpss"]["point"] for _, k in regimes]
    yp_d = [ns_d_p[k]["rpss"]["point"] for _, k in regimes]
    yt_e = [ns_e_t[k]["rpss"]["point"] for _, k in regimes]
    yt_d = [ns_d_t[k]["rpss"]["point"] for _, k in regimes]

    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    ax.plot(xr, yp_d, "-s", color="#0f766e", lw=2.1, ms=5.5, label="Lead-1 DJF ONI→Precip (Daymet)")
    ax.plot(xr, yp_e, "--o", color="#14b8a6", lw=1.7, ms=5.1, mfc="white", label="Lead-1 DJF ONI→Precip (ERA5)")
    ax.plot(xr, yt_d, "-D", color="#1d4ed8", lw=1.9, ms=5.1, label="Lead-0 Diag. NAO→T2m (Daymet)")
    ax.plot(xr, yt_e, ":^", color="#7c3aed", lw=1.7, ms=5.3, label="Lead-0 Diag. NAO→T2m (ERA5)")

    ax.annotate(f"{yp_d[-1]:+.2f}", xy=(5, yp_d[-1]), xytext=(4.85, yp_d[-1] + 0.028), fontsize=7.0, fontweight="bold", color="#0f766e", ha="center")
    ax.annotate(f"{yp_d[4]:+.2f}", xy=(4, yp_d[4]), xytext=(4.0, yp_d[4] - 0.032), fontsize=6.9, fontweight="bold", color="#991b1b", ha="center")
    ax.annotate(f"{yt_e[2]:+.2f}", xy=(2, yt_e[2]), xytext=(2.0, yt_e[2] + 0.018), fontsize=6.9, fontweight="bold", color="#7c3aed", ha="center")

    ax.set_xticks(xr)
    ax.set_xticklabels([r[0] for r in regimes], fontsize=7.6)
    ax.set_ylim(-0.12, 0.25)
    ax.set_ylabel("2009–2023 Holdout Ordinal RPSS (n=15; CIs in Table 5)")
    ax.set_title("(d) Adaptive Normal Holdout Skill (Lag Bias vs. Variance)\nCausal Linear Avoids W=10 Noise (Lead-0 T2m Is Diagnostic)", loc="left", fontweight="bold")
    ax.grid(True, ls=":", lw=0.6, color="0.85")
    ax.legend(loc="lower left", ncol=1, frameon=True, framealpha=0.95, fontsize=6.6)

    fig.subplots_adjust(left=0.06, right=0.985, top=0.93, bottom=0.09)
    _save_all(fig, "fig5_nonstationarity_three_regimes")


# ===========================================================================
# Supplementary Figure S1: Purged 2x2 Factorial Ablation (ERA5 & Daymet)
# ===========================================================================
def make_figS1(S2: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13.2, 4.9), gridspec_kw={"wspace": 0.24})
    cells = [
        ("FF\n(Frz Norm\nFrz Mod)", "FF_FrozenNorm_FrozenModel"),
        ("FR\n(Frz Norm\nRoll Mod)", "FR_FrozenNorm_RollingModel"),
        ("RF\n(Roll Norm\nFrz Mod)", "RF_RollingNorm_FrozenModel"),
        ("RR\n(Roll Norm\nRoll Mod)", "RR_RollingNorm_RollingModel"),
    ]
    xf = np.arange(len(cells))
    wf = 0.25

    for idx, (ds, sub_title) in enumerate([
        ("ERA5", "(a) ERA5 2-m Temperature (2009–2023, n=15)"),
        ("Daymet", "(b) Daymet V4 1-km Temperature (2009–2023, n=15)"),
    ]):
        ax = axes[idx]
        fe = S2["c1_nao_factorial_and_normals"][ds]["factorial_2x2_djf_nao_lead0"]
        v_mul_bss = [fe["multinomial"][k]["bss_multi"]["point"] for _, k in cells]
        v_ord_bss = [fe["ordinal"][k]["bss_multi"]["point"] for _, k in cells]
        v_ord_rpss = [fe["ordinal"][k]["rpss"]["point"] for _, k in cells]
        v_emo_rpss = [fe["emos"][k]["rpss"]["point"] for _, k in cells]
        ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
        b1 = ax.bar(xf - wf, v_mul_bss, width=wf, color="#dc2626", alpha=0.82, label="Unordered Multinomial (BSS)")
        b2 = ax.bar(xf, v_ord_bss, width=wf, color="#0f766e", label="Ordinal Prop.-Odds (BSS)")
        b3 = ax.bar(xf + wf, v_ord_rpss, width=wf, color="#1d4ed8", label="Ordinal Prop.-Odds (RPSS)")
        ax.scatter(xf + wf, v_emo_rpss, color="#f59e0b", edgecolor="#92400e", marker="D", s=48, zorder=6, label="Ordinal EMOS (RPSS)")
        for bars in (b1, b2, b3):
            for r in bars:
                v = r.get_height()
                ax.text(
                    r.get_x() + r.get_width() / 2,
                    v + (0.009 if v >= 0 else -0.012),
                    f"{v:+.2f}", ha="center", va="bottom" if v >= 0 else "top",
                    fontsize=6.8, fontweight="bold",
                )
        ax.set_xticks(xf)
        ax.set_xticklabels([c[0] for c in cells], fontsize=7.6)
        ax.set_ylim(-0.19, 0.35)
        ax.set_ylabel("2009–2023 Holdout Skill")
        ax.set_title(sub_title, loc="left", fontweight="bold")
        ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
        ax.set_axisbelow(True)
        if idx == 0:
            ax.legend(loc="upper right", frameon=True, framealpha=0.95, fontsize=6.7)

    fig.suptitle(
        "Supplementary Figure S1: Purged 2×2 Factorial Ablation on Contemporaneous (Lead-0) DJF NAO → T2m",
        fontsize=10.2, fontweight="bold", y=0.98,
    )
    fig.subplots_adjust(left=0.065, right=0.985, top=0.86, bottom=0.14)
    _save_all(fig, "figS1_nao_factorial_ablation")


def main() -> int:
    S3 = json.loads(V3_MAIN_JSON.read_text(encoding="utf-8"))
    U3 = json.loads(V3_USGS_JSON.read_text(encoding="utf-8"))
    S2 = json.loads(V2_MAIN_JSON.read_text(encoding="utf-8"))
    V7 = json.loads(V7_ADD_JSON.read_text(encoding="utf-8"))

    era5_exact = _load_monthly_csv(STAGED_DIR / "era5_tva_exact_monthly_hydro_1980_2025.csv", time_col="month")
    cpc_hy = _load_monthly_csv(STAGED_DIR / "cpc_tva_monthly_hydro_1980_2025.csv", time_col="ym")
    usgs_ex = _load_monthly_csv(STAGED_DIR / "usgs_tva_expanded_monthly_1980_2024.csv", time_col="month")

    make_fig1(era5_exact, cpc_hy, usgs_ex)
    make_fig2(S2, S3, U3, V7)
    make_fig3(S3)
    make_fig4(S3, V7)
    make_fig5(S2, V7, era5_exact, cpc_hy, usgs_ex)
    make_figS1(S2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
