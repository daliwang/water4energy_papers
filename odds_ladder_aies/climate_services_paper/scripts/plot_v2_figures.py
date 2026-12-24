#!/usr/bin/env python3
"""Generate all 5 publication-grade v2 figures directly from results_v2/ and data_staged/.

Saves exclusively to ../figures_v2/ (leaving v1 figures/ untouched).
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MAIN_JSON = ROOT / "results_v2" / "v2_verification_summary.json"
USGS_JSON = ROOT / "results_v2" / "v2_usgs_validation.json"
STAGED_DIR = ROOT / "data_staged"
FIG_DIR = ROOT / "figures_v2"
FIG_DIR.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["DejaVu Sans"],
    "font.size": 8.2,
    "axes.titlesize": 9.1,
    "axes.labelsize": 8.3,
    "xtick.labelsize": 7.5,
    "ytick.labelsize": 7.5,
    "legend.fontsize": 6.8,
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

# Approximate gauge coordinates (from USGS NWIS site service)
GAUGE_COORDS = [
    ("Clinch", -83.40, 36.43, True, "east"),
    ("French Broad*", -83.16, 35.98, False, "east"),
    ("Little", -83.71, 35.66, True, "east"),
    ("Powell", -83.10, 36.66, True, "east"),
    ("Emory", -84.56, 35.98, True, "cw"),
    ("Sequatchie", -85.50, 35.21, True, "cw"),
    ("Paint Rock", -86.31, 34.62, True, "cw"),
    ("Buffalo", -87.83, 35.50, True, "cw"),
]


def _load_monthly_csv(path: Path) -> dict[str, dict[tuple[int, int], float]]:
    cols: dict[str, dict[tuple[int, int], float]] = defaultdict(dict)
    with path.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ym = r["month"].strip()
            yr, mm = int(ym[:4]), int(ym[5:7])
            for k, v in r.items():
                if k != "month" and v not in (None, ""):
                    try:
                        cols[k][(yr, mm)] = float(v)
                    except ValueError:
                        pass
    return dict(cols)


def _seasonal_series(m_map: dict[tuple[int, int], float], seas: str, y0: int = 1983, y1: int = 2024) -> tuple[np.ndarray, np.ndarray]:
    yrs, vals = [], []
    for y in range(y0, y1 + 1):
        ks = [(y + dy, mm) for dy, mm in SEASON_MONTHS[seas]]
        if all(k in m_map for k in ks):
            yrs.append(y)
            vals.append(float(np.mean([m_map[k] for k in ks])))
    return np.asarray(yrs, dtype=int), np.asarray(vals, dtype=float)


# ===========================================================================
# Figure 1: Domain, 8-Gauge Network Inset & ERA5 vs USGS Hydroclimate Scale
# ===========================================================================
def make_fig1(era5_ex: dict, era5_hy: dict, usgs_ex: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12.6, 4.5), gridspec_kw={"width_ratios": [1.55, 1.0], "wspace": 0.25})

    ax = axes[0]
    ax.set_facecolor("#e8f3fa")
    for poly in CONTINENTS:
        ax.add_patch(mpatches.Polygon(poly, closed=True, facecolor="#dce6e0", edgecolor="#7f968b", lw=0.7, zorder=2))

    ax.set_xlim(-180, 24)
    ax.set_ylim(-18, 72)
    ax.set_xticks([-180, -150, -120, -90, -60, -30, 0])
    ax.set_xticklabels(["180°", "150°W", "120°W", "90°W", "60°W", "30°W", "0°"])
    ax.set_yticks([-15, 0, 15, 30, 45, 60])
    ax.set_yticklabels(["15°S", "0°", "15°N", "30°N", "45°N", "60°N"])
    ax.grid(True, ls=":", lw=0.55, color="#9ab2c4", zorder=1)
    ax.axhline(0.0, color="#6d8ca3", ls="-", lw=0.7, zorder=1)

    ax.add_patch(mpatches.Rectangle((-170, -5), 50, 10, facecolor="#f59e0b", alpha=0.35, edgecolor="#b45309", lw=1.6, zorder=4))
    ax.text(-145, -9.0, "Niño-3.4 / ONI\n(5°S–5°N, 170°–120°W)", ha="center", va="top", fontsize=7.0, fontweight="bold", color="#92400e",
            bbox=dict(boxstyle="round,pad=0.20", fc="white", ec="#d97706", alpha=0.93), zorder=6)

    ax.add_patch(mpatches.Rectangle((-98, 18), 18, 12, facecolor="#14b8a6", alpha=0.30, edgecolor="#0f766e", lw=1.4, ls="--", zorder=4))
    ax.text(-104, 15.5, "Gulf SST\n(E3SM C8 diag.)", ha="right", va="top", fontsize=6.8, color="#0f766e", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="#0f766e", alpha=0.92), zorder=6)

    ax.scatter([-22, -26], [64, 38], s=70, c=["#1d4ed8", "#3b82f6"], edgecolors="white", lw=1.0, zorder=6)
    ax.annotate("", xy=(-22.5, 62.5), xytext=(-25.5, 39.8), arrowprops=dict(arrowstyle="<->", color="#1d4ed8", lw=1.4, ls="--"), zorder=5)
    ax.text(-15, 51, "NAO Dipole\n(Lead-0 diag.)", ha="left", va="center", fontsize=6.9, fontweight="bold", color="#1e3a8a",
            bbox=dict(boxstyle="round,pad=0.20", fc="white", ec="#3b82f6", alpha=0.92), zorder=6)

    ax.add_patch(mpatches.Rectangle((-90.5, 34.0), 9.5, 3.8, facecolor="#dc2626", alpha=0.45, edgecolor="#991b1b", lw=1.8, zorder=7))
    ax.annotate(
        "TVA Regional Box (3.4× watershed)\n+ 8 USGS Gauges (5,690 mi², 13.9% TVA)",
        xy=(-85.5, 37.9), xytext=(-114, 54),
        ha="center", va="bottom", fontsize=7.0, fontweight="bold", color="#991b1b",
        bbox=dict(boxstyle="round,pad=0.24", fc="#fef2f2", ec="#dc2626", lw=1.0),
        arrowprops=dict(arrowstyle="->", color="#991b1b", lw=1.3, connectionstyle="arc3,rad=-0.15"), zorder=8,
    )
    ax.annotate("", xy=(-91.0, 35.5), xytext=(-138, 5.5),
                arrowprops=dict(arrowstyle="->", color="#b45309", lw=1.2, ls=":", connectionstyle="arc3,rad=-0.22"), zorder=5)

    # Regional zoom inset showing the 8 USGS gauges inside the bounding box
    ax_in = ax.inset_axes([0.52, 0.06, 0.45, 0.36])
    ax_in.set_facecolor("#f8fafc")
    ax_in.add_patch(mpatches.Rectangle((-90.5, 34.0), 9.5, 3.8, facecolor="#fee2e2", alpha=0.35, edgecolor="#991b1b", lw=1.2))
    for nm, lon, lat, hcdn, sb in GAUGE_COORDS:
        col = "#0f766e" if sb == "east" else "#1d4ed8"
        mk = "o" if hcdn else "s"
        ax_in.scatter([lon], [lat], s=28, c=col, marker=mk, edgecolors="white", lw=0.6, zorder=5)
    ax_in.text(-83.4, 37.1, "East (4)", fontsize=6.0, color="#0f766e", fontweight="bold", ha="center")
    ax_in.text(-86.5, 36.4, "Central/West (4)", fontsize=6.0, color="#1d4ed8", fontweight="bold", ha="center")
    ax_in.text(-90.2, 34.15, "● HCDN-2009 (7)  ■ Min. reg. (1)", fontsize=5.5, color="0.25")
    ax_in.set_xlim(-91.0, -80.5)
    ax_in.set_ylim(33.7, 38.1)
    ax_in.set_xticks([-90, -86, -82])
    ax_in.set_xticklabels(["90°W", "86°W", "82°W"], fontsize=5.6)
    ax_in.set_yticks([34, 36, 38])
    ax_in.set_yticklabels(["34°N", "36°N", "38°N"], fontsize=5.6)
    ax_in.set_title("8 USGS Gauges in Box", fontsize=6.4, fontweight="bold", pad=2)
    for sp in ax_in.spines.values():
        sp.set_visible(True)
        sp.set_linewidth(0.7)

    ax.set_title("(a) Study Domain, Teleconnection Regions, and 8-Gauge Network", loc="left", fontweight="bold")
    ax.spines["top"].set_visible(True)
    ax.spines["right"].set_visible(True)

    # Panel (b): ERA5 vs USGS HCDN-6 seasonal hydroclimate climatology
    ax = axes[1]
    skeys = ["DJF", "MAM", "JJA", "SON"]
    x = np.arange(4)
    p_m = [np.mean(_seasonal_series(era5_ex["tp_mm_day"], s)[1]) for s in skeys]
    ssro_m = [np.mean(_seasonal_series(era5_hy["ssro_mm_day"], s)[1]) for s in skeys]
    sro_m = [np.mean(_seasonal_series(era5_hy["sro_mm_day"], s)[1]) for s in skeys]
    usgs_m = [np.mean(_seasonal_series(usgs_ex["r_all8_avail_aw_mm_day"], s)[1]) for s in skeys]
    t_m = [np.mean(_seasonal_series(era5_ex["t2m_C"], s)[1]) for s in skeys]

    w = 0.26
    ax.bar(x - w, p_m, width=w, color="#0284c7", alpha=0.85, label="ERA5 Precip (mm d⁻¹)")
    ax.bar(x, ssro_m, width=w, color="#0f766e", label="ERA5 ssro (75% of R_tot)")
    ax.bar(x, sro_m, bottom=ssro_m, width=w, color="#99f6e4", edgecolor="#0f766e", lw=0.6, label="ERA5 sro")
    ax.bar(x + w, usgs_m, width=w, color="#d97706", alpha=0.88, label="USGS 8-Gauge AW Q")

    ax.set_xticks(x)
    ax.set_xticklabels(["DJF\n(Winter)", "MAM\n(Spring)", "JJA\n(Summer)", "SON\n(Autumn)"])
    ax.set_ylim(0, 5.6)
    ax.set_ylabel("Water Flux (mm day⁻¹)")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)

    ax2 = ax.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.plot(x, t_m, color="#b91c1c", marker="o", lw=1.8, ms=5.0, label="ERA5 T2m (°C)")
    ax2.set_ylabel("2-m Air Temperature (°C)", color="#b91c1c")
    ax2.tick_params(axis="y", colors="#b91c1c")
    ax2.set_ylim(0, 32)

    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", frameon=True, framealpha=0.95, fontsize=6.2)
    ax.set_title("(b) Basin Seasonal Water & Thermal Regime\n(ERA5 Box vs. USGS Tributary Specific Runoff)", loc="left", fontweight="bold")

    fig.subplots_adjust(left=0.055, right=0.94, top=0.87, bottom=0.13)
    out = FIG_DIR / "fig1_domain_and_teleconnections.png"
    fig.savefig(out, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"Wrote {out}")


# ===========================================================================
# Figure 2: Atmospheric & Expanded 8-Gauge Hydrological Skill Matrix
# ===========================================================================
def make_fig2(S: dict, U: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13.0, 5.6), gridspec_kw={"width_ratios": [0.95, 1.25], "wspace": 0.34})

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
        re = S["blocked_cv_atmospheric"]["ERA5"][k]["ordinal_main"]["rpss"]
        rd = S["blocked_cv_atmospheric"]["Daymet"][k]["ordinal_main"]["rpss"]
        rp = S["blocked_cv_atmospheric"]["ERA5"][k]["ordinal_persistence"]["rpss"]
        ax.errorbar(re["point"], i - 0.17, xerr=[[re["point"] - re["ci_lo"]], [re["ci_hi"] - re["point"]]],
                    fmt="o", color="#0f766e", elinewidth=1.1, capsize=2.1, ms=4.3, label="ERA5 (Ordinal ONI/NAO)" if i == 0 else None, zorder=4)
        ax.errorbar(rd["point"], i + 0.04, xerr=[[rd["point"] - rd["ci_lo"]], [rd["ci_hi"] - rd["point"]]],
                    fmt="s", color="#1d4ed8", mfc="white", elinewidth=1.1, capsize=2.1, ms=4.2, label="Daymet V4 1-km (Ordinal)" if i == 0 else None, zorder=4)
        ax.plot(rp["point"], i + 0.24, "^", color="#94a3b8", ms=4.0, label="Ordinal Persistence (ERA5)" if i == 0 else None, zorder=3)
    ax.axhline(3.5, color="0.82", lw=0.8)
    ax.set_yticks(y)
    ax.set_yticklabels([c[0] for c in atm_cases], fontsize=7.4)
    ax.invert_yaxis()
    ax.set_xlim(-0.26, 0.23)
    ax.set_xlabel("RPSS [95% Gap-Respecting Block-Bootstrap CI]")
    ax.set_title("(a) Atmospheric Targets (Ordinal CV, Sym. Detrended)\nZero BH-FDR Significant Cells Beyond Noise", loc="left", fontweight="bold")
    ax.xaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="lower left", frameon=True, framealpha=0.95, fontsize=6.6)

    # Panel (b): ERA5 Runoff vs Expanded USGS Network (incl. ONI+Lagged Q baseline!)
    hyd_cases = [
        ("ERA5 DJF ro_tot L1", "era5", "DJF_ro_tot_L1_detrended_xy"),
        ("ERA5 DJF ssro   L1", "era5", "DJF_ssro_L1_detrended_xy"),
        ("ERA5 JJA ssro   L1", "era5", "JJA_ssro_L1_detrended_xy"),
        ("USGS East Subbasin DJF", "usgs", ("Subbasin_East_AW", "DJF_detrended_xy")),
        ("USGS Cent./West DJF", "usgs", ("Subbasin_CentralWest_AW", "DJF_detrended_xy")),
        ("USGS 3-Gauge AW DJF", "usgs", ("Comp_3Gauge_AW", "DJF_detrended_xy")),
        ("USGS HCDN-6 AW DJF", "usgs", ("Comp_HCDN6_AW", "DJF_detrended_xy")),
        ("USGS All-8 AW DJF", "usgs", ("Comp_All8_Avail_AW", "DJF_detrended_xy")),
        ("USGS French Broad JJA", "usgs", ("FrenchBroad_03455000", "JJA_detrended_xy")),
        ("USGS Little River JJA", "usgs", ("Little_03497300", "JJA_detrended_xy")),
        ("USGS HCDN-6 AW JJA", "usgs", ("Comp_HCDN6_AW", "JJA_detrended_xy")),
        ("USGS HCDN-6 AW MAM", "usgs", ("Comp_HCDN6_AW", "MAM_detrended_xy")),
        ("USGS HCDN-6 AW SON", "usgs", ("Comp_HCDN6_AW", "SON_detrended_xy")),
    ]
    ax = axes[1]
    y2 = np.arange(len(hyd_cases))
    ax.axvline(0.0, color="0.25", ls="--", lw=1.0, zorder=1)
    for i, (_lbl, src, k) in enumerate(hyd_cases):
        if src == "era5":
            blk = S["blocked_cv_era5_runoff"][k]
            r_os = blk["oni_plus_soil"]["rpss"]
            r_oq = blk["prob_persistence"]["rpss"]  # lagged ERA5 runoff persistence
            r_s = blk["soil_only"]["rpss"]
            ax.errorbar(r_s["point"], i - 0.16, xerr=[[r_s["point"] - r_s["ci_lo"]], [r_s["ci_hi"] - r_s["point"]]],
                        fmt="s", color="#0f766e", elinewidth=1.0, capsize=2.0, ms=4.0, label="ERA5 Soil-only" if i == 0 else None, zorder=3)
            ax.errorbar(r_os["point"], i + 0.04, xerr=[[r_os["point"] - r_os["ci_lo"]], [r_os["ci_hi"] - r_os["point"]]],
                        fmt="o", color="#b91c1c", elinewidth=1.2, capsize=2.1, ms=4.5, label="ONI + ERA5 Soil" if i == 0 else None, zorder=5)
            ax.plot(r_oq["point"], i + 0.22, "^", color="#64748b", mfc="white", ms=4.2, label="Lagged Q Persistence" if i == 0 else None, zorder=4)
        else:
            blk = U["seasonal_cv"][k[0]][k[1]]
            r_os = blk["oni_plus_soil"]["rpss"]
            r_oq = blk["oni_plus_q"]["rpss"]
            r_p = blk["usgs_persistence"]["rpss"]
            ax.errorbar(r_os["point"], i - 0.16, xerr=[[r_os["point"] - r_os["ci_lo"]], [r_os["ci_hi"] - r_os["point"]]],
                        fmt="o", color="#b91c1c", elinewidth=1.2, capsize=2.1, ms=4.5, zorder=5)
            ax.errorbar(r_oq["point"], i + 0.08, xerr=[[r_oq["point"] - r_oq["ci_lo"]], [r_oq["ci_hi"] - r_oq["point"]]],
                        fmt="D", color="#1d4ed8", elinewidth=1.15, capsize=2.0, ms=4.1, label="ONI + Lagged USGS Q (zero reanal.)" if i == 3 else None, zorder=4)
            ax.plot(r_p["point"], i + 0.26, "^", color="#64748b", mfc="white", ms=4.0, zorder=3)

    ax.axhline(2.5, color="#334155", ls=":", lw=1.0)
    ax.axhline(7.5, color="0.80", lw=0.8)
    ax.axhline(10.5, color="0.80", lw=0.8)
    ax.text(-0.42, 2.75, "Expanded USGS network (8 gauges) ↓", ha="left", va="top", fontsize=6.4, color="#334155", style="italic")
    ax.set_yticks(y2)
    ax.set_yticklabels([c[0] for c in hyd_cases], fontsize=7.2)
    ax.invert_yaxis()
    ax.set_xlim(-0.44, 0.73)
    ax.set_xlabel("RPSS [95% Gap-Respecting Block-Bootstrap CI]")
    ax.set_title("(b) Hydrological Runoff: ERA5 vs. 8-Gauge USGS (All 4 Seasons)\nEast–West Gradient, JJA Reanalysis Inflation & MAM/SON Nulls", loc="left", fontweight="bold")
    ax.xaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="lower right", frameon=True, framealpha=0.95, fontsize=6.3)

    fig.subplots_adjust(left=0.135, right=0.985, top=0.89, bottom=0.11)
    out = FIG_DIR / "fig2_seasonal_skill_matrix.png"
    fig.savefig(out, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"Wrote {out}")


# ===========================================================================
# Figure 3: Reliability, Strictly Matched Head-to-Head, & Bootstrapped Dry+Wet REV
# ===========================================================================
def make_fig3(S: dict, U: dict) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(13.8, 8.4), gridspec_kw={"hspace": 0.34, "wspace": 0.44})

    # Panel (a): Dry outer-tercile reliability diagram
    ax = axes[0, 0]
    ax.plot([0, 1], [0, 1], color="0.3", ls="--", lw=1.0, label="Perfect reliability")
    ax.axhline(1 / 3, color="0.78", ls=":", lw=0.8)
    ax.axvline(1 / 3, color="0.78", ls=":", lw=0.8)
    rel_series = [
        ("ERA5 DJF R_tot (ONI+Soil)", S["blocked_cv_era5_runoff"]["DJF_ro_tot_L1_detrended_xy"]["oni_plus_soil"]["murphy_low"], "#b91c1c", "o"),
        ("USGS HCDN-6 AW (ONI+Soil)", U["seasonal_cv"]["Comp_HCDN6_AW"]["DJF_detrended_xy"]["oni_plus_soil"]["murphy_low"], "#0f766e", "s"),
        ("USGS 3-Gauge AW (ONI+Q)", U["seasonal_cv"]["Comp_3Gauge_AW"]["DJF_detrended_xy"]["oni_plus_q"]["murphy_low"], "#1d4ed8", "D"),
        ("ERA5 Precip (CFSv2 EMOS)", S["cfsv2_diagnostics_c7"]["DJF_L1"]["ERA5"]["detrended_y"]["cfsv2_emos"]["murphy_low"], "#d97706", "^"),
    ]
    for lbl, m_obj, col, mk in rel_series:
        bins = [b for b in m_obj["bins"] if b["n"] >= 2]
        if not bins:
            continue
        px = [b["mean_p"] for b in bins]
        oy = [b["obs_freq"] for b in bins]
        sz = [max(22, b["n"] * 3.0) for b in bins]
        ax.plot(px, oy, color=col, lw=1.5, alpha=0.9, zorder=3)
        ax.scatter(px, oy, s=sz, color=col, marker=mk, edgecolors="white", lw=0.7,
                   label=f"{lbl} ({m_obj['reliability']:.3f}/{m_obj['resolution']:.3f})", zorder=4)
    ax.set_xlim(0, 1); ax.set_ylim(0, 1)
    ax.set_xlabel("Forecast Probability (Dry / Low-Flow Tercile)")
    ax.set_ylabel("Observed Relative Frequency")
    ax.set_title("(a) Dry-Tercile Reliability (REL / RES)", loc="left", fontweight="bold")
    ax.grid(True, ls=":", lw=0.55, color="0.86")
    ax.legend(loc="lower right", frameon=True, framealpha=0.95, fontsize=6.0)

    # Panel (b): FIXED Strictly Common-Period, Issue-Date-Matched Head-to-Head (C7!)
    ax = axes[0, 1]
    hp = S["e3sm_s2s2d"]["matched_head_to_head_c7"]["djf_precip"]
    hh = S["e3sm_s2s2d"]["matched_head_to_head_c7"]["usgs_hcdn6_aw"]
    hp_d = hp["detrended_y"]
    hh_f = hh["frozen"]
    hh_d = hh["detrended"]
    bench = [
        ("P: Oct-1 JAS ONI", hp_d["jas_oni_oct1"]["rpss"], "#0f766e"),
        ("P: Oct-1 CFSv2 EMOS", hp_d["cfsv2_oct_l1"]["rpss"], "#d97706"),
        ("P: Nov-1 ASO ONI", hp_d["aso_oni_nov1"]["rpss"], "#14b8a6"),
        ("P: Nov-1 E3SM L1", hp_d["e3sm_nov_l1"]["rpss"], "#1d4ed8"),
        ("P: May-1 E3SM L3", hp_d["e3sm_may_l3"]["rpss"], "#3b82f6"),
        ("Q: May-1 FMA ONI+Q", hh_f["may1_fma_oni_q"]["rpss"], "#64748b"),
        ("Q: May-1 FMA ONI+Soil", hh_f["may1_fma_oni_soil"]["rpss"], "#94a3b8"),
        ("Q: May-1 E3SM L3 (Frz)", hh_f["e3sm_may_l3_emos"]["rpss"], "#b91c1c"),
        ("Q: May-1 E3SM L3 (Det)", hh_d["e3sm_may_l3_emos"]["rpss"], "#dc2626"),
        ("Q: Nov-1 ASO ONI+Q", hh_d["nov1_aso_oni_q"]["rpss"], "#7c3aed"),
        ("Q: Nov-1 E3SM L1 (Det)", hh_d["e3sm_nov_l1_emos"]["rpss"], "#9333ea"),
    ]
    yb = np.arange(len(bench))
    ax.axvline(0.0, color="0.25", ls="--", lw=1.0)
    ax.axhline(4.5, color="#334155", ls=":", lw=0.9)
    ax.text(0.43, 0.4, "DJF Precip\n(1983–2019, N=34)", fontsize=6.0, color="0.35", style="italic", va="top", ha="right")
    ax.text(0.43, 5.1, "USGS HCDN-6 Q\n(1982–2019, N=34)", fontsize=6.0, color="0.35", style="italic", va="top", ha="right")
    for i, (_lbl, r_obj, col) in enumerate(bench):
        ax.errorbar(r_obj["point"], i, xerr=[[r_obj["point"] - r_obj["ci_lo"]], [r_obj["ci_hi"] - r_obj["point"]]],
                    fmt="o", color=col, elinewidth=1.25, capsize=2.3, ms=4.5, zorder=4)
        star = "*" if r_obj["sig_pos_95"] else ""
        ax.text(r_obj["ci_hi"] + 0.012, i, f"{r_obj['point']:+.3f}{star}", va="center", ha="left", fontsize=6.4, fontweight="bold", color=col)
    ax.set_yticks(yb)
    ax.set_yticklabels([b[0] for b in bench], fontsize=6.7)
    ax.invert_yaxis()
    ax.set_xlim(-0.18, 0.44)
    ax.set_xlabel("RPSS [95% Block-Bootstrap CI]")
    ax.set_title("(b) Strictly Common-Period, Issue-Date-Matched Head-to-Head\n(May-L3 E3SM Beats May-1 Statistical Baselines on HCDN-6, p≤0.03)", loc="left", fontweight="bold")
    ax.xaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)

    # Panel (c): DRY Outer-Tercile REV with Shaded 95% Block-Bootstrap CIs (C9)
    ax = axes[1, 0]
    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    ax.axvline(1 / 3, color="0.5", ls=":", lw=0.9)
    dry_curves = [
        ("USGS HCDN-6 AW DJF (ONI+Soil)", U["seasonal_cv"]["Comp_HCDN6_AW"]["DJF_detrended_xy"]["oni_plus_soil"]["rev_low"], "#b91c1c", "-"),
        ("USGS 3-Gauge AW DJF (ONI+Q)", U["seasonal_cv"]["Comp_3Gauge_AW"]["DJF_detrended_xy"]["oni_plus_q"]["rev_low"], "#0f766e", "--"),
        ("USGS HCDN-6 AW DJF (E3SM May-L3)", U["e3sm_vs_usgs_expanded"]["Comp_HCDN6_AW"]["May_DJF_L3"]["frozen_emos_hetero"]["rev_low"], "#7c3aed", "-."),
        ("Daymet DJF Precip (SON-ONI)", S["blocked_cv_atmospheric"]["Daymet"]["DJF_precip_L1_detrended_xy"]["ordinal_main"]["rev_low"], "#1d4ed8", ":"),
    ]
    for lbl, r_obj, col, ls in dry_curves:
        cl = np.asarray(r_obj["cl_grid"], dtype=float)
        rv = np.asarray([np.nan if v is None else v for v in r_obj["rev"]], dtype=float)
        lo = np.asarray([np.nan if v is None else v for v in r_obj["ci_lo"]], dtype=float)
        hi = np.asarray([np.nan if v is None else v for v in r_obj["ci_hi"]], dtype=float)
        ax.plot(cl, rv, color=col, ls=ls, lw=1.8, label=f"{lbl} (iREV={r_obj['integrated_pos_rev']:.2f})")
        if col in ("#b91c1c", "#0f766e"):
            ax.fill_between(cl, lo, hi, color=col, alpha=0.14)
    ax.set_xlim(0.05, 0.80); ax.set_ylim(-0.45, 0.98)
    ax.set_xlabel("Operator Cost–Loss Ratio (C / L)")
    ax.set_ylabel("Dry-Tercile REV [95% CI shaded]")
    ax.set_title("(c) Dry-Winter (c=0) Cost–Loss REV — Hydropower / Refill Risk\n(Statistically Positive CIs Across C/L = 0.10–0.60 for HCDN-6)", loc="left", fontweight="bold")
    ax.grid(True, ls=":", lw=0.6, color="0.85")
    ax.legend(loc="upper right", frameon=True, framealpha=0.95, fontsize=6.1)

    # Panel (d): WET Outer-Tercile REV with Shaded 95% Block-Bootstrap CIs (C9 — Flood-Control Reality Check!)
    ax = axes[1, 1]
    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    ax.axvline(1 / 3, color="0.5", ls=":", lw=0.9)
    wet_curves = [
        ("USGS HCDN-6 AW DJF Wet (ONI+Soil)", U["seasonal_cv"]["Comp_HCDN6_AW"]["DJF_detrended_xy"]["oni_plus_soil"]["rev_high"], "#b91c1c", "-"),
        ("USGS HCDN-6 AW DJF Wet (ONI+Q)", U["seasonal_cv"]["Comp_HCDN6_AW"]["DJF_detrended_xy"]["oni_plus_q"]["rev_high"], "#0f766e", "--"),
        ("USGS 3-Gauge AW DJF Wet (ONI+Q)", U["seasonal_cv"]["Comp_3Gauge_AW"]["DJF_detrended_xy"]["oni_plus_q"]["rev_high"], "#1d4ed8", ":"),
        ("USGS HCDN-6 AW DJF Wet (E3SM May-L3)", U["e3sm_vs_usgs_expanded"]["Comp_HCDN6_AW"]["May_DJF_L3"]["frozen_emos_hetero"]["rev_high"], "#7c3aed", "-."),
    ]
    for lbl, r_obj, col, ls in wet_curves:
        cl = np.asarray(r_obj["cl_grid"], dtype=float)
        rv = np.asarray([np.nan if v is None else v for v in r_obj["rev"]], dtype=float)
        lo = np.asarray([np.nan if v is None else v for v in r_obj["ci_lo"]], dtype=float)
        hi = np.asarray([np.nan if v is None else v for v in r_obj["ci_hi"]], dtype=float)
        ax.plot(cl, rv, color=col, ls=ls, lw=1.8, label=f"{lbl} (iREV={r_obj['integrated_pos_rev']:.2f})")
        if col in ("#b91c1c", "#0f766e"):
            ax.fill_between(cl, lo, hi, color=col, alpha=0.14)
    ax.axvspan(0.10, 0.35, color="#fef3c7", alpha=0.45, zorder=0)
    ax.text(0.225, -0.40, "Low C/L flood\nprotection zone", ha="center", va="bottom", fontsize=6.4, color="#92400e", style="italic")
    ax.set_xlim(0.05, 0.80); ax.set_ylim(-0.45, 0.98)
    ax.set_xlabel("Operator Cost–Loss Ratio (C / L)")
    ax.set_ylabel("Wet-Tercile REV [95% CI shaded]")
    ax.set_title("(d) Wet-Winter (c=2) Cost–Loss REV — Flood-Control Reality Check\n(95% CIs Span Zero Across Flood Zone; Decouple from Dry REV)", loc="left", fontweight="bold")
    ax.grid(True, ls=":", lw=0.6, color="0.85")
    ax.legend(loc="upper right", frameon=True, framealpha=0.95, fontsize=6.1)

    fig.subplots_adjust(left=0.06, right=0.98, top=0.93, bottom=0.08)
    out = FIG_DIR / "fig3_calibration_and_rev.png"
    fig.savefig(out, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"Wrote {out}")


# ===========================================================================
# Figure 4: E3SMv3 S2S2D — ENSO Skill, M_i-Aware EMOS & Weigel/Ferro, C8 Partial-r & Gulf SST
# ===========================================================================
def make_fig4(S: dict) -> None:
    e3 = S["e3sm_s2s2d"]
    fig = plt.figure(figsize=(14.6, 4.9))
    ax0 = fig.add_axes([0.048, 0.17, 0.215, 0.68])
    ax1 = fig.add_axes([0.395, 0.17, 0.245, 0.68])
    ax2 = fig.add_axes([0.705, 0.17, 0.280, 0.68])

    # Panel (a): Niño-3.4 Skill & Drift
    ax = ax0
    leads = np.array([1, 2, 3, 4, 5])
    nov_keys = ["init11_DJF_L1", "init11_MAM_L2", "init11_JJA_L3", "init11_SON_L4", "init11_DJF_Y2_L5"]
    may_keys = ["init05_JJA_L1", "init05_SON_L2", "init05_DJF_L3", "init05_MAM_L4", "init05_JJA_Y2_L5"]
    for lbl, ks, col, mk, off in [("1 Nov Init (N=37)", nov_keys, "#1d4ed8", "o", -0.07), ("1 May Init (N=35)", may_keys, "#0f766e", "s", +0.07)]:
        rp = [e3["enso_skill"][k]["corr_vs_era5_nino34"]["r"] for k in ks]
        rl = [e3["enso_skill"][k]["corr_vs_era5_nino34"]["ci_lo"] for k in ks]
        rh = [e3["enso_skill"][k]["corr_vs_era5_nino34"]["ci_hi"] for k in ks]
        ax.errorbar(leads + off, rp, yerr=[np.array(rp) - np.array(rl), np.array(rh) - np.array(rp)],
                    fmt=f"-{mk}", color=col, lw=1.7, capsize=2.6, ms=4.8, label=lbl, zorder=4)
    ax.axhline(0.5, color="0.65", ls=":", lw=0.9)
    ax.set_xticks(leads); ax.set_xticklabels(["L1\n(3m)", "L2\n(6m)", "L3\n(9m)", "L4\n(12m)", "L5\n(15m)"])
    ax.set_ylim(0.15, 1.05); ax.set_ylabel("Niño-3.4 Correlation vs. ERA5 (r)"); ax.set_xlabel("Forecast Lead (Seasons)")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax2t = ax.twinx(); ax2t.spines["top"].set_visible(False)
    ax2t.plot(leads, [e3["enso_skill"][k]["bias_C"] for k in nov_keys], color="#93c5fd", ls="--", lw=1.2, marker="x", ms=4, label="Nov bias (°C)")
    ax2t.plot(leads, [e3["enso_skill"][k]["bias_C"] for k in may_keys], color="#5eead4", ls="--", lw=1.2, marker="+", ms=5, label="May bias (°C)")
    ax2t.set_ylabel("Cold-Tongue Drift (°C)", color="0.45", labelpad=3); ax2t.tick_params(axis="y", colors="0.45"); ax2t.set_ylim(-4.5, 0.5)
    h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2t.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="lower left", frameon=True, framealpha=0.94, fontsize=5.8)
    ax.set_title("(a) E3SMv3 Niño-3.4 Skill & Drift\n(r > 0.55 Out to 15 Months)", loc="left", fontweight="bold")

    # Panel (b): Direct Dynamical Skill — Fair RPSS (Ferro/Weigel) vs M_i-Aware Heteroscedastic EMOS (C6)
    ax = ax1
    dyn_cases = [
        ("May→DJF L3 Precip", "init05_DJF_L3_precip_detrended_y"),
        ("May→DJF L3 ro_tot", "init05_DJF_L3_ro_tot_detrended_y"),
        ("May→DJF L3 sro", "init05_DJF_L3_sro_detrended_y"),
        ("May→JJA L1 ssro", "init05_JJA_L1_ssro_detrended_y"),
        ("Nov→DJF L1 Precip", "init11_DJF_L1_precip_detrended_y"),
        ("Nov→DJF L1 ro_tot (Frz)", "init11_DJF_L1_ro_tot_frozen"),
        ("Nov→DJF L1 ro_tot (Det)", "init11_DJF_L1_ro_tot_detrended_y"),
        ("Nov→DJF L1 ssro", "init11_DJF_L1_ssro_detrended_y"),
        ("Nov→JJA L3 Temp", "init11_JJA_L3_temp_detrended_y"),
        ("May→JJA_Y2 Precip (b=0)", "init05_JJA_Y2_L5_precip_detrended_y"),
    ]
    yd = np.arange(len(dyn_cases))
    ax.axvline(0.0, color="0.25", ls="--", lw=1.0)
    for i, (_lbl, k) in enumerate(dyn_cases):
        blk = e3["direct_dynamical"][k]
        rf = blk["empirical_eq_year"]["ferro_fair_rpss"]
        rh = blk["emos_hetero"]["rpss"]
        rc = blk["ensmean_corr"]["r"]
        ax.errorbar(rf["point"], i - 0.16, xerr=[[rf["point"] - rf["ci_lo"]], [rf["ci_hi"] - rf["point"]]],
                    fmt="s", color="#64748b", mfc="white", elinewidth=1.0, capsize=2.0, ms=4.1,
                    label="Eq.-Yr Ferro Fair RPSS" if i == 0 else None, zorder=3)
        ax.errorbar(rh["point"], i + 0.16, xerr=[[rh["point"] - rh["ci_lo"]], [rh["ci_hi"] - rh["point"]]],
                    fmt="o", color="#0f766e", elinewidth=1.3, capsize=2.3, ms=4.6,
                    label="M_i/Spread-Aware EMOS (b≥0)" if i == 0 else None, zorder=5)
        ax.text(0.45, i, f"r={rc:+.2f}", va="center", ha="right", fontsize=6.4, color="#334155")
    ax.set_yticks(yd); ax.set_yticklabels([c[0] for c in dyn_cases], fontsize=6.9); ax.invert_yaxis()
    ax.set_xlim(-0.46, 0.47); ax.set_xlabel("RPSS vs. ERA5 [95% CI]")
    ax.set_title("(b) Finite-Ensemble Fair RPSS & M_i-Aware EMOS\n(Uniform Detrending + Exact b=0 Invariance)", loc="left", fontweight="bold")
    ax.xaxis.grid(True, ls=":", lw=0.6, color="0.85"); ax.set_axisbelow(True)
    ax.legend(loc="lower left", frameon=True, framealpha=0.95, fontsize=5.9)

    # Panel (c): C8 Teleconnection Attribution — Partial r(| Land_init), Single-Member r, & Gulf SST!
    ax = ax2
    c8_n = e3["teleconnection_attribution_c8"]["NovInit_DJF_L1"]
    c8_m = e3["teleconnection_attribution_c8"]["MayInit_DJF_L3"]
    cats = [
        "Precip\nEns.Mean",
        "Precip\n1-Mem.",
        "Runoff\nRaw",
        "Runoff\n| Land_init",
        "Gulf SST\nr(N34,Gulf)",
    ]
    nov_v = [
        c8_n["ensmean_r_n34_to_precip"]["r"],
        c8_n["single_member_precip"]["r_eq_year_single_member"],
        c8_n["land_init_confound_check"]["raw_r_n34_to_runoff_on_sw_subset"]["r"],
        c8_n["land_init_confound_check"]["partial_r_n34_to_runoff_given_sw_init"]["r"],
        c8_n["gulf_sst_pathway"]["e3sm_r_n34_to_gulf"]["r"],
    ]
    may_v = [
        c8_m["ensmean_r_n34_to_precip"]["r"],
        c8_m["single_member_precip"]["r_eq_year_single_member"],
        c8_m["land_init_confound_check"]["raw_r_n34_to_runoff_on_sw_subset"]["r"],
        c8_m["land_init_confound_check"]["partial_r_n34_to_runoff_given_sw_init"]["r"],
        c8_m["gulf_sst_pathway"]["e3sm_r_n34_to_gulf"]["r"],
    ]
    obs_v = [
        c8_n["era5_r_n34_to_precip"]["r"],
        c8_n["era5_r_n34_to_precip"]["r"],
        c8_n["era5_r_n34_to_runoff"]["r"],
        np.nan,
        c8_n["gulf_sst_pathway"]["era5_r_n34_to_gulf"]["r"],
    ]
    xt = np.arange(len(cats))
    wt = 0.25
    ax.axhline(0.0, color="0.25", ls="--", lw=0.9)
    b1 = ax.bar(xt - wt, nov_v, width=wt, color="#93c5fd", edgecolor="#1d4ed8", lw=0.7, label="E3SM Nov-L1")
    b2 = ax.bar(xt, may_v, width=wt, color="#0f766e", label="E3SM May-L3")
    b3 = ax.bar(xt + wt, [0 if np.isnan(v) else v for v in obs_v], width=wt, color="#d97706", alpha=0.85, label="Observed ERA5")
    for idx_k, rect in enumerate(b3):
        if np.isnan(obs_v[idx_k]):
            rect.set_visible(False)
    # Annotate key C8 collapse: +0.34 -> +0.04 vs +0.68
    ax.text(3 - wt - 0.04, nov_v[3] + 0.03, "+0.04", ha="center", va="bottom", fontsize=6.4, fontweight="bold", color="#b91c1c")
    ax.text(3, may_v[3] + 0.025, "+0.68", ha="center", va="bottom", fontsize=6.5, fontweight="bold", color="#0f766e")
    ax.text(4, may_v[4] + 0.025, "+0.57", ha="center", va="bottom", fontsize=6.4, fontweight="bold", color="#0f766e")
    ax.set_xticks(xt); ax.set_xticklabels(cats, fontsize=6.4)
    ax.set_ylim(-0.12, 0.84)
    ax.set_ylabel("DJF Teleconnection Correlation (r)")
    ax.set_title("(c) Mechanism: Nov-L1 Land Memory vs. May-L3 Coupling\n(Partial r | Land_init & Gulf SST Pathway)", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85"); ax.set_axisbelow(True)
    ax.legend(loc="upper left", frameon=True, framealpha=0.95, fontsize=6.0)

    out = FIG_DIR / "fig4_e3sm_s2s2d_dual_assessment.png"
    fig.savefig(out, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"Wrote {out}")


# ===========================================================================
# Figure 5: Opposite-Sign ERA5 vs USGS Drift (C2), Lag Bias & 2x2 Ordinal NAO (C1)
# ===========================================================================
def make_fig5(S: dict, U: dict, era5_hy: dict, usgs_ex: dict) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(12.6, 8.0), gridspec_kw={"hspace": 0.36, "wspace": 0.25})

    # Panel (a): Opposite-Sign Secular Winter Runoff Drift — ERA5 ssro Drying vs USGS HCDN-6 Wetting (C2)
    ax = axes[0, 0]
    y_e, v_e = _seasonal_series(era5_hy["ssro_mm_day"], "DJF", 1983, 2024)
    y_u, v_u = _seasonal_series(usgs_ex["r_all8_avail_aw_mm_day"], "DJF", 1983, 2024)
    # Standardize to 1983-2007 z-scores so both sit on one clean dimensionless axis!
    ze = (v_e - np.mean(v_e[y_e <= 2007])) / np.std(v_e[y_e <= 2007])
    zu = (v_u - np.mean(v_u[y_u <= 2007])) / np.std(v_u[y_u <= 2007])
    se, ie = np.polyfit(y_e, ze, 1)
    su, iu = np.polyfit(y_u, zu, 1)
    ax.axhline(0.0, color="0.5", ls=":", lw=0.8)
    ax.axvline(2008.5, color="0.35", ls="-.", lw=0.9)
    ax.plot(y_e, ze, color="#b45309", lw=1.4, marker="s", ms=2.8, alpha=0.85, label=f"ERA5 DJF ssro (dried; 09–23 cnt [9,2,4])")
    ax.plot(y_e, se * y_e + ie, color="#b45309", lw=1.6, ls="--")
    ax.plot(y_u, zu, color="#0f766e", lw=1.5, marker="o", ms=3.0, alpha=0.9, label=f"USGS 8-Gauge AW DJF Q (wetted; cnt [3,3,9])")
    ax.plot(y_u, su * y_u + iu, color="#0f766e", lw=1.6, ls="--")
    ax.text(2009.2, 3.45, "2009–23\nprospective", fontsize=6.6, color="0.35", va="top")
    ax.set_xlim(1982, 2025); ax.set_ylim(-2.4, 3.7)
    ax.set_ylabel("DJF Standardized Anomaly (1983–2007 σ)")
    ax.set_xlabel("Year")
    ax.set_title("(a) Opposite-Sign Winter Drift: ERA5 Drying vs. USGS Wetting", loc="left", fontweight="bold")
    ax.grid(True, ls=":", lw=0.55, color="0.86")
    ax.legend(loc="lower left", frameon=True, framealpha=0.95, fontsize=6.3)

    # Panel (b): Prospective 2009-2023 USGS Winter Skill — ERA5 Soil Collapse vs Lagged Q Robustness (C2)
    ax = axes[0, 1]
    pd = U["prospective_2009_2023_drift_audit"]
    targets = [
        ("Clinch\n(HCDN)", "Clinch_03528000"),
        ("French\nBroad", "FrenchBroad_03455000"),
        ("Emory\n(HCDN)", "Emory_03540500"),
        ("HCDN-6\nAW", "Comp_HCDN6_AW"),
        ("All-8\nAW", "Comp_All8_Avail_AW"),
    ]
    xg = np.arange(len(targets))
    wg = 0.25
    os_frz = [pd[t[1]]["oni_plus_era5_soil"]["frozen_1983_2007"]["rpss"]["point"] for t in targets]
    oq_frz = [pd[t[1]]["oni_plus_lagged_q"]["frozen_1983_2007"]["rpss"]["point"] for t in targets]
    oq_rol = [pd[t[1]]["oni_plus_lagged_q"]["rolling_25yr_causal"]["rpss"]["point"] for t in targets]
    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    b1 = ax.bar(xg - wg, os_frz, width=wg, color="#b91c1c", alpha=0.88, label="ONI + ERA5 Soil (Frozen)")
    b2 = ax.bar(xg, oq_frz, width=wg, color="#1d4ed8", label="ONI + Lagged USGS Q (Frozen)")
    b3 = ax.bar(xg + wg, oq_rol, width=wg, color="#0f766e", label="ONI + Lagged USGS Q (Rolling 25-yr)")
    for bars in (b1, b2, b3):
        for r in bars:
            v = r.get_height()
            ax.text(r.get_x() + r.get_width() / 2, v + (0.015 if v >= 0 else -0.018), f"{v:+.2f}",
                    ha="center", va="bottom" if v >= 0 else "top", fontsize=6.1, fontweight="bold")
    ax.set_xticks(xg); ax.set_xticklabels([t[0] for t in targets], fontsize=7.2)
    ax.set_ylim(-0.56, 0.48)
    ax.set_ylabel("Prospective 2009–2023 Holdout RPSS")
    ax.set_title("(b) Prospective Winter Drift Impact (2009–2023, n=15)\nERA5 Soil Fails Live; Local-Gauge ONI+Q Stays Positive", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85"); ax.set_axisbelow(True)
    ax.legend(loc="lower right", frameon=True, framealpha=0.95, fontsize=6.2)

    # Panel (c): 60-Season-Year Temperature Tercile Counts Across Normals (Lag-Bias Audit, C1)
    ax = axes[1, 0]
    lb = S["c1_all_seasons_normal_lag_bias"]["ERA5"]["temp"]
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
        ax.text(xi + wn, vh + 0.6, f"{vh}", ha="center", va="bottom", fontsize=7.0, fontweight="bold", color="#991b1b")
    ax.set_xticks(xn); ax.set_xticklabels([n[0] for n in norm_keys], fontsize=7.0)
    ax.set_ylim(0, 46)
    ax.set_ylabel("Count out of 60 Season-Years (2009–2023)")
    ax.set_title("(c) ERA5 T2m Normal Lag-Bias Audit (All 4 Seasons)\nW=25 Still Labels 52% Hot; Causal Linear Normal Restores [21,17,22]", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85"); ax.set_axisbelow(True)
    ax.legend(loc="upper right", ncol=2, frameon=True, framealpha=0.95, fontsize=6.2)

    # Panel (d): C1 2x2 Factorial Ablation — Unordered Multinomial vs Ordinal vs EMOS (Lead-0 DJF NAO -> T2m)
    ax = axes[1, 1]
    fe = S["c1_nao_factorial_and_normals"]["ERA5"]["factorial_2x2_djf_nao_lead0"]
    cells = [
        ("FF\n(Frz Norm\nFrz Mod)", "FF_FrozenNorm_FrozenModel"),
        ("FR\n(Frz Norm\nRoll Mod)", "FR_FrozenNorm_RollingModel"),
        ("RF\n(Roll Norm\nFrz Mod)", "RF_RollingNorm_FrozenModel"),
        ("RR\n(Roll Norm\nRoll Mod)", "RR_RollingNorm_RollingModel"),
    ]
    xf = np.arange(len(cells))
    wf = 0.25
    v_mul_bss = [fe["multinomial"][k]["bss_multi"]["point"] for _, k in cells]
    v_ord_rpss = [fe["ordinal"][k]["rpss"]["point"] for _, k in cells]
    v_ord_bss = [fe["ordinal"][k]["bss_multi"]["point"] for _, k in cells]
    v_emo_rpss = [fe["emos"][k]["rpss"]["point"] for _, k in cells]
    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    b1 = ax.bar(xf - wf, v_mul_bss, width=wf, color="#dc2626", alpha=0.82, label="Unordered Multinomial (BSS)")
    b2 = ax.bar(xf, v_ord_bss, width=wf, color="#0f766e", label="Ordinal Prop.-Odds (BSS)")
    b3 = ax.bar(xf + wf, v_ord_rpss, width=wf, color="#1d4ed8", label="Ordinal Prop.-Odds (RPSS)")
    ax.scatter(xf + wf, v_emo_rpss, color="#f59e0b", edgecolor="#92400e", marker="D", s=45, zorder=6, label="Ordinal EMOS (RPSS)")
    for bars in (b1, b2, b3):
        for r in bars:
            v = r.get_height()
            ax.text(r.get_x() + r.get_width() / 2, v + (0.008 if v >= 0 else -0.010), f"{v:+.2f}",
                    ha="center", va="bottom" if v >= 0 else "top", fontsize=6.0, fontweight="bold")
    ax.set_xticks(xf); ax.set_xticklabels([c[0] for c in cells], fontsize=6.9)
    ax.set_ylim(-0.15, 0.33)
    ax.set_ylabel("2009–2023 Holdout Skill (ERA5)")
    ax.set_title("(d) Lead-0 DJF NAO→T2m 2×2 Factorial Ablation (Purged)\nOrdinal Model Eliminates Paradox; Retraining Drives FR > RR", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85"); ax.set_axisbelow(True)
    ax.legend(loc="upper right", frameon=True, framealpha=0.95, fontsize=5.9)

    fig.subplots_adjust(left=0.06, right=0.985, top=0.93, bottom=0.09)
    out = FIG_DIR / "fig5_nonstationarity_three_regimes.png"
    fig.savefig(out, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"Wrote {out}")


def main() -> int:
    S = json.loads(MAIN_JSON.read_text(encoding="utf-8"))
    U = json.loads(USGS_JSON.read_text(encoding="utf-8"))
    era5_ex = _load_monthly_csv(STAGED_DIR / "tva_monthly_means_1980_2024.csv")
    era5_hy = _load_monthly_csv(STAGED_DIR / "era5_tva_monthly_hydro_1980_2025.csv")
    usgs_ex = _load_monthly_csv(STAGED_DIR / "usgs_tva_expanded_monthly_1980_2024.csv")
    make_fig1(era5_ex, era5_hy, usgs_ex)
    make_fig2(S, U)
    make_fig3(S, U)
    make_fig4(S)
    make_fig5(S, U, era5_hy, usgs_ex)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
