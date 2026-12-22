#!/usr/bin/env python3
"""
Generate all 5 publication-grade figures for the *Climate Services* (Elsevier) manuscript
strictly from verified results/option_a_verification_summary.json and data_staged/ CSVs.

Outputs (saved in climate_services_paper/figures/):
  1. fig1_domain_and_teleconnections.png
  2. fig2_seasonal_skill_matrix.png
  3. fig3_calibration_and_rev.png
  4. fig4_nonstationarity_three_regimes.png
  5. fig5_e3sm_s2s2d_dual_assessment.png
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
JSON_PATH = ROOT / "results" / "option_a_verification_summary.json"
USGS_JSON_PATH = ROOT / "results" / "usgs_independent_validation.json"
STAGED_DIR = ROOT / "data_staged"
FIG_DIR = ROOT / "figures"
FIG_DIR.mkdir(parents=True, exist_ok=True)

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["DejaVu Sans"],
        "font.size": 8.4,
        "axes.titlesize": 9.4,
        "axes.labelsize": 8.6,
        "xtick.labelsize": 7.8,
        "ytick.labelsize": 7.8,
        "legend.fontsize": 7.2,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "savefig.dpi": 300,
    }
)

# Clean vector continent outlines for Figure 1 (lon in [-180, 180], lat in [-60, 80])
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
# Figure 1: Study Domain, Teleconnection Geography & Basin Hydroclimate
# ===========================================================================
def make_fig1(era5_ex: dict, era5_hy: dict) -> None:
    fig, axes = plt.subplots(
        1, 2, figsize=(12.2, 4.3),
        gridspec_kw={"width_ratios": [1.55, 1.0], "wspace": 0.24}
    )

    # Panel (a): Hemispheric map with exact target & teleconnection regions
    ax = axes[0]
    ax.set_facecolor("#e8f3fa")
    for poly in CONTINENTS:
        patch = mpatches.Polygon(poly, closed=True, facecolor="#dce6e0", edgecolor="#7f968b", lw=0.7, zorder=2)
        ax.add_patch(patch)

    # Gridlines
    ax.set_xlim(-180, 24)
    ax.set_ylim(-18, 72)
    ax.set_xticks([-180, -150, -120, -90, -60, -30, 0])
    ax.set_xticklabels(["180°", "150°W", "120°W", "90°W", "60°W", "30°W", "0°"])
    ax.set_yticks([-15, 0, 15, 30, 45, 60])
    ax.set_yticklabels(["15°S", "0°", "15°N", "30°N", "45°N", "60°N"])
    ax.grid(True, ls=":", lw=0.55, color="#9ab2c4", zorder=1)
    ax.axhline(0.0, color="#6d8ca3", ls="-", lw=0.7, zorder=1)

    # Predictor boxes (only predictors actually evaluated in the study!)
    # 1. Niño-3.4 / ONI
    r_n34 = mpatches.Rectangle((-170, -5), 50, 10, facecolor="#f59e0b", alpha=0.35, edgecolor="#b45309", lw=1.7, zorder=4)
    ax.add_patch(r_n34)
    ax.text(-145, -9.5, "Niño-3.4 / ONI\n(5°S–5°N, 170°–120°W)", ha="center", va="top",
            fontsize=7.3, fontweight="bold", color="#92400e",
            bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#d97706", alpha=0.92), zorder=6)

    # 2. Gulf of Mexico SST / moisture source (tracked in E3SM & ERA5 diagnostics)
    r_gulf = mpatches.Rectangle((-98, 18), 18, 12, facecolor="#14b8a6", alpha=0.28, edgecolor="#0f766e", lw=1.3, ls="--", zorder=4)
    ax.add_patch(r_gulf)
    ax.text(-104, 15.2, "Gulf SST\n(18°–30°N)", ha="right", va="top", fontsize=6.9, color="#0f766e", fontweight="bold",
            bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="#0f766e", alpha=0.90), zorder=6)

    # 3. NAO Dipole (Icelandic Low & Azores High)
    ax.scatter([-22, -26], [64, 38], s=75, c=["#1d4ed8", "#3b82f6"], edgecolors="white", linewidths=1.1, zorder=6)
    ax.annotate("", xy=(-22.5, 62.5), xytext=(-25.5, 39.8),
                arrowprops=dict(arrowstyle="<->", color="#1d4ed8", lw=1.5, ls="--"), zorder=5)
    ax.text(-15, 51, "NAO Dipole\n(Iceland–Azores)", ha="left", va="center",
            fontsize=7.1, fontweight="bold", color="#1e3a8a",
            bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#3b82f6", alpha=0.92), zorder=6)

    # 4. Tennessee Valley Target Box (34.0-37.8 N, 90.5-81.0 W)
    r_tva = mpatches.Rectangle((-90.5, 34.0), 9.5, 3.8, facecolor="#dc2626", alpha=0.55, edgecolor="#991b1b", lw=2.0, zorder=7)
    ax.add_patch(r_tva)
    ax.annotate(
        "Tennessee Valley Testbed\n(34.0°–37.8°N, 90.5°–81.0°W)\n+ Antecedent Root/Deep Soil Memory",
        xy=(-85.5, 37.9), xytext=(-115, 53),
        ha="center", va="bottom", fontsize=7.3, fontweight="bold", color="#991b1b",
        bbox=dict(boxstyle="round,pad=0.26", fc="#fef2f2", ec="#dc2626", lw=1.1),
        arrowprops=dict(arrowstyle="->", color="#991b1b", lw=1.4, connectionstyle="arc3,rad=-0.15"),
        zorder=8,
    )

    # Subtle stylized Rossby pathway arrow (Niño-3.4 -> TVA)
    ax.annotate("", xy=(-91.0, 35.5), xytext=(-138, 5.5),
                arrowprops=dict(arrowstyle="->", color="#b45309", lw=1.25, ls=":", connectionstyle="arc3,rad=-0.22"), zorder=5)
    ax.text(-126, 23, "ENSO\nteleconnection", fontsize=6.7, color="#92400e", style="italic", ha="center", zorder=6)

    ax.set_title("(a) Tennessee Valley Testbed and Causal Predictor Regions", loc="left", fontweight="bold")
    ax.spines["top"].set_visible(True)
    ax.spines["right"].set_visible(True)

    # Panel (b): Seasonal Hydroclimate Climatology (1983-2024 ERA5)
    ax = axes[1]
    skeys = ["DJF", "MAM", "JJA", "SON"]
    x = np.arange(4)
    p_m = [np.mean(_seasonal_series(era5_ex["tp_mm_day"], s)[1]) for s in skeys]
    ssro_m = [np.mean(_seasonal_series(era5_hy["ssro_mm_day"], s)[1]) for s in skeys]
    sro_m = [np.mean(_seasonal_series(era5_hy["sro_mm_day"], s)[1]) for s in skeys]
    t_m = [np.mean(_seasonal_series(era5_ex["t2m_C"], s)[1]) for s in skeys]

    w = 0.34
    ax.bar(x - w / 2, p_m, width=w, color="#0284c7", alpha=0.85, label="Precipitation (mm d⁻¹)")
    ax.bar(x + w / 2, ssro_m, width=w, color="#0f766e", label="Subsurface runoff ssro (75%)")
    ax.bar(x + w / 2, sro_m, bottom=ssro_m, width=w, color="#99f6e4", edgecolor="#0f766e", lw=0.7, label="Surface runoff sro (25%)")

    for xi, sr, ss in zip(x, sro_m, ssro_m):
        tot = sr + ss
        pct = 100.0 * ss / max(tot, 1e-6)
        ax.text(xi + w / 2, tot + 0.10, f"{pct:.0f}%\nssro", ha="center", va="bottom", fontsize=6.6, color="#0f766e", fontweight="bold")

    ax.set_xticks(x)
    ax.set_xticklabels(["DJF\n(Winter)", "MAM\n(Spring)", "JJA\n(Summer)", "SON\n(Autumn)"])
    ax.set_ylim(0, 5.4)
    ax.set_ylabel("Water Flux (mm day⁻¹)")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)

    ax2 = ax.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.plot(x, t_m, color="#b91c1c", marker="o", lw=1.9, ms=5.5, label="2-m Temperature (°C)")
    ax2.set_ylabel("2-m Air Temperature (°C)", color="#b91c1c")
    ax2.tick_params(axis="y", colors="#b91c1c")
    ax2.set_ylim(0, 32)

    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", frameon=True, framealpha=0.95, fontsize=6.6)
    ax.set_title("(b) Basin Seasonal Water & Thermal Regime\n(ERA5 1983–2024; Subsurface Storage Dominates)", loc="left", fontweight="bold")

    fig.subplots_adjust(left=0.055, right=0.94, top=0.87, bottom=0.14)
    out = FIG_DIR / "fig1_domain_and_teleconnections.png"
    fig.savefig(out, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"Wrote {out}")


# ===========================================================================
# Figure 2: Multi-Season x Multi-Lead Probabilistic Skill (Atmosphere vs Runoff)
# ===========================================================================
def make_fig2(data: dict) -> None:
    fig, axes = plt.subplots(
        1, 2, figsize=(12.6, 5.0),
        gridspec_kw={"width_ratios": [1.0, 1.12], "wspace": 0.30}
    )

    # Panel (a): Atmospheric Targets (Precip & Temp), Dual-Truth ERA5 vs Daymet (42-yr CV, Detrended)
    atm_cases = [
        ("DJF Precip  L1 (3 mo)", "DJF_precip_L1_detrended"),
        ("DJF Precip  L2 (6 mo)", "DJF_precip_L2_detrended"),
        ("DJF Precip  L3 (9 mo)", "DJF_precip_L3_detrended"),
        ("DJF Precip  L4 (12 mo)", "DJF_precip_L4_detrended"),
        ("DJF Temp   L1 (3 mo)", "DJF_temp_L1_detrended"),
        ("MAM Precip L1 (3 mo)", "MAM_precip_L1_detrended"),
        ("MAM Temp  L1 (3 mo)", "MAM_temp_L1_detrended"),
        ("JJA Precip  L1 (3 mo)", "JJA_precip_L1_detrended"),
        ("JJA Temp   L1 (3 mo)", "JJA_temp_L1_detrended"),
        ("SON Precip L1 (3 mo)", "SON_precip_L1_detrended"),
        ("SON Temp  L1 (3 mo)", "SON_temp_L1_detrended"),
    ]
    ax = axes[0]
    y = np.arange(len(atm_cases))
    ax.axvline(0.0, color="0.25", ls="--", lw=1.0, zorder=1)
    for i, (_lbl, k) in enumerate(atm_cases):
        re = data["blocked_cv_all_seasons_leads"]["ERA5"][k]["logistic_main"]["rpss"]
        rd = data["blocked_cv_all_seasons_leads"]["Daymet"][k]["logistic_main"]["rpss"]
        rp = data["blocked_cv_all_seasons_leads"]["ERA5"][k]["prob_persistence"]["rpss"]
        ax.errorbar(
            re["point"], i - 0.18,
            xerr=[[re["point"] - re["ci_lo"]], [re["ci_hi"] - re["point"]]],
            fmt="o", color="#0f766e", elinewidth=1.15, capsize=2.2, ms=4.5,
            label="ERA5 (ONI/NAO Logistic)" if i == 0 else None, zorder=4
        )
        ax.errorbar(
            rd["point"], i + 0.04,
            xerr=[[rd["point"] - rd["ci_lo"]], [rd["ci_hi"] - rd["point"]]],
            fmt="s", color="#1d4ed8", mfc="white", elinewidth=1.15, capsize=2.2, ms=4.4,
            label="Daymet V4 1-km (ONI/NAO)" if i == 0 else None, zorder=4
        )
        ax.plot(rp["point"], i + 0.24, "^", color="#94a3b8", ms=4.2,
                label="Prob. Persistence (ERA5)" if i == 0 else None, zorder=3)

    ax.axhline(3.5, color="0.82", lw=0.8)
    ax.set_yticks(y)
    ax.set_yticklabels([c[0] for c in atm_cases], fontsize=7.6)
    ax.invert_yaxis()
    ax.set_xlim(-0.36, 0.22)
    ax.set_xlabel("Ranked Probability Skill Score (RPSS, 95% Block-Bootstrap CI)")
    ax.set_title("(a) Atmospheric Targets (42-Yr Blocked CV, Detrended)\nThin Precip/Temp Skill Beyond Winter ENSO", loc="left", fontweight="bold")
    ax.xaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="lower left", frameon=True, framealpha=0.95, fontsize=6.9)

    # Panel (b): Hydrological Runoff Targets (ERA5 + Independent Unimpaired USGS Gauges)
    usgs_d = json.loads(USGS_JSON_PATH.read_text(encoding="utf-8"))["seasonal_cv"]
    hyd_cases = [
        ("ERA5 DJF ro_tot L1", "era5", "DJF_ro_tot_L1_detrended"),
        ("ERA5 DJF ssro   L1", "era5", "DJF_ssro_L1_detrended"),
        ("ERA5 DJF ssro   L2", "era5", "DJF_ssro_L2_detrended"),
        ("ERA5 DJF sro    L1", "era5", "DJF_sro_L1_detrended"),
        ("ERA5 JJA ro_tot L1", "era5", "JJA_ro_tot_L1_detrended"),
        ("ERA5 JJA ssro   L1", "era5", "JJA_ssro_L1_detrended"),
        ("ERA5 JJA sro    L1", "era5", "JJA_sro_L1_detrended"),
        ("USGS French Broad DJF L1", "usgs", ("FrenchBroad_03455000", "DJF_detrended")),
        ("USGS Clinch River DJF L1", "usgs", ("Clinch_03528000", "DJF_detrended")),
        ("USGS Buffalo River DJF L1", "usgs", ("Buffalo_03604000", "DJF_detrended")),
        ("USGS 3-Gauge Comp. DJF L1", "usgs", ("Composite_3Gauge", "DJF_detrended")),
        ("USGS 3-Gauge Comp. JJA L1", "usgs", ("Composite_3Gauge", "JJA_detrended")),
    ]
    ax = axes[1]
    y2 = np.arange(len(hyd_cases))
    ax.axvline(0.0, color="0.25", ls="--", lw=1.0, zorder=1)
    for i, (_lbl, src, k) in enumerate(hyd_cases):
        if src == "era5":
            blk = data["blocked_cv_runoff_and_soil"][k]
            r_oni = blk["oni_only"]["rpss"]
            r_soil = blk["soil_only"]["rpss"]
            r_both = blk["oni_plus_soil"]["rpss"]
            r_pers = blk["prob_persistence"]["rpss"]
        else:
            blk = usgs_d[k[0]][k[1]]
            r_oni = blk["oni_only"]["rpss"]
            r_soil = blk["era5_soil_only"]["rpss"]
            r_both = blk["oni_plus_soil"]["rpss"]
            r_pers = blk["usgs_persistence"]["rpss"]

        ax.errorbar(
            r_oni["point"], i - 0.22,
            xerr=[[r_oni["point"] - r_oni["ci_lo"]], [r_oni["ci_hi"] - r_oni["point"]]],
            fmt="d", color="#d97706", elinewidth=1.0, capsize=2.0, ms=4.0,
            label="ONI-only Logistic" if i == 0 else None, zorder=3
        )
        ax.errorbar(
            r_soil["point"], i,
            xerr=[[r_soil["point"] - r_soil["ci_lo"]], [r_soil["ci_hi"] - r_soil["point"]]],
            fmt="s", color="#0f766e", elinewidth=1.2, capsize=2.2, ms=4.5,
            label="ERA5 Antecedent Soil" if i == 0 else None, zorder=4
        )
        ax.errorbar(
            r_both["point"], i + 0.22,
            xerr=[[r_both["point"] - r_both["ci_lo"]], [r_both["ci_hi"] - r_both["point"]]],
            fmt="o", color="#b91c1c", elinewidth=1.25, capsize=2.2, ms=4.7,
            label="ONI + ERA5 Soil" if i == 0 else None, zorder=5
        )
        ax.plot(r_pers["point"], i + 0.22, "^", color="#64748b", mfc="white", ms=4.2,
                label="Prob. Persistence" if i == 0 else None, zorder=6)

    ax.axhline(3.5, color="0.86", lw=0.8)
    ax.axhline(6.5, color="#334155", ls=":", lw=1.0)
    ax.text(0.66, 6.72, "Independent USGS gauges ↓", ha="right", va="top", fontsize=6.7, color="#334155", style="italic")
    ax.set_yticks(y2)
    ax.set_yticklabels([c[0] for c in hyd_cases], fontsize=7.3)
    ax.invert_yaxis()
    ax.set_xlim(-0.36, 0.68)
    ax.set_xlabel("Ranked Probability Skill Score (RPSS, 95% Block-Bootstrap CI)")
    ax.set_title("(b) Hydrological Runoff: ERA5 vs. Independent USGS Gauges\nWinter Land Memory Confirmed; Reanalysis Inflates JJA Skill", loc="left", fontweight="bold")
    ax.xaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="lower right", frameon=True, framealpha=0.95, fontsize=6.7)

    fig.subplots_adjust(left=0.145, right=0.985, top=0.89, bottom=0.12)
    out = FIG_DIR / "fig2_seasonal_skill_matrix.png"
    fig.savefig(out, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"Wrote {out}")


# ===========================================================================
# Figure 3: Calibration, Dynamical Benchmarks & Cost-Loss Economic Value
# ===========================================================================
def make_fig3(data: dict) -> None:
    fig = plt.figure(figsize=(14.0, 4.6))
    ax0 = fig.add_axes([0.048, 0.14, 0.235, 0.72])
    ax1 = fig.add_axes([0.415, 0.14, 0.225, 0.72])
    ax2 = fig.add_axes([0.705, 0.14, 0.280, 0.72])

    # Panel (a): Reliability Diagram (Outer Dry/Low-Flow Tercile)
    ax = ax0
    ax.plot([0, 1], [0, 1], color="0.3", ls="--", lw=1.0, label="Perfect reliability")
    ax.axhline(1.0 / 3.0, color="0.75", ls=":", lw=0.9)
    ax.axvline(1.0 / 3.0, color="0.75", ls=":", lw=0.9)

    usgs_all = json.loads(USGS_JSON_PATH.read_text(encoding="utf-8"))
    rel_series = [
        ("ERA5 DJF ro_tot (ONI+Soil)", data["blocked_cv_runoff_and_soil"]["DJF_ro_tot_L1_detrended"]["oni_plus_soil"]["murphy_low"], "#b91c1c", "o"),
        ("USGS 3-Gauge DJF (ONI+Soil)", usgs_all["seasonal_cv"]["Composite_3Gauge"]["DJF_detrended"]["oni_plus_soil"]["murphy_low"], "#0f766e", "s"),
        ("Daymet DJF Precip (SON-ONI)", data["blocked_cv_all_seasons_leads"]["Daymet"]["DJF_precip_L1_detrended"]["logistic_main"]["murphy_low"], "#1d4ed8", "^"),
        ("ERA5 DJF Precip (CFSv2 EMOS)", data["cfsv2_probabilistic"]["DJF_L1"]["ERA5"]["detrended"]["cv_cfsv2_emos"]["murphy_low"], "#d97706", "d"),
    ]
    for lbl, m_obj, col, mk in rel_series:
        bins = [b for b in m_obj["bins"] if b["n"] >= 2]
        if not bins:
            continue
        px = [b["mean_p"] for b in bins]
        oy = [b["obs_freq"] for b in bins]
        sz = [max(22, b["n"] * 3.2) for b in bins]
        ax.plot(px, oy, color=col, lw=1.6, alpha=0.9, zorder=3)
        ax.scatter(px, oy, s=sz, color=col, marker=mk, edgecolors="white", lw=0.7,
                   label=f"{lbl}\n  (REL={m_obj['reliability']:.3f}, RES={m_obj['resolution']:.3f})", zorder=4)

    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(0.0, 1.0)
    ax.set_xlabel("Forecast Probability (Dry / Low-Flow Tercile)")
    ax.set_ylabel("Observed Relative Frequency")
    ax.set_title("(a) Reliability & Murphy Decomposition\n(Dry / Low-Flow Outer Tercile)", loc="left", fontweight="bold")
    ax.grid(True, ls=":", lw=0.55, color="0.86")
    ax.legend(loc="lower right", frameon=True, framealpha=0.95, fontsize=5.9)

    # Panel (b): Matched-Years Dynamical vs Statistical Benchmarks (incl. USGS 3-Gauge!)
    ax = ax1
    usgs_all = json.loads(USGS_JSON_PATH.read_text(encoding="utf-8"))
    h2h_f = data["e3sm_s2s2d"]["head_to_head_djf_precip_1983_2019"]["frozen"]
    h2h_d = data["e3sm_s2s2d"]["head_to_head_djf_precip_1983_2019"]["detrended"]
    cfs_mam = data["cfsv2_probabilistic"]["MAM_L2"]["ERA5"]["detrended"]
    e3_ro_frz = data["e3sm_s2s2d"]["direct_dynamical"]["init11_DJF_L1_ro_tot_frozen"]
    e3_usgs_nov = usgs_all["e3sm_vs_usgs_3gauge"]["Nov_DJF_L1"]["detrended_emos"]
    e3_usgs_may = usgs_all["e3sm_vs_usgs_3gauge"]["May_DJF_L3"]["detrended_emos"]
    e3_may_djf = data["e3sm_s2s2d"]["direct_dynamical"]["init05_DJF_L3_precip_detrended"]

    bench = [
        ("DJF Precip: ONI (Frz)", h2h_f["oni_logistic"]["rpss"], "#0f766e"),
        ("DJF Precip: ONI (Det)", h2h_d["oni_logistic"]["rpss"], "#14b8a6"),
        ("DJF Precip: CFSv2 EMOS", h2h_d["cfsv2_emos"]["rpss"], "#d97706"),
        ("DJF Precip: E3SM Nov-L1", h2h_d["e3sm_emos"]["rpss"], "#1d4ed8"),
        ("DJF Precip: E3SM May-L3", e3_may_djf["ensmean_emos"]["rpss"], "#3b82f6"),
        ("MAM Precip: CFSv2 L2", cfs_mam["cv_cfsv2_emos"]["rpss"], "#b45309"),
        ("DJF ERA5 ro_tot: E3SM (Frz)", e3_ro_frz["ensmean_emos"]["rpss"], "#7c3aed"),
        ("DJF USGS Q: E3SM Nov-L1", e3_usgs_nov["rpss"], "#9333ea"),
        ("DJF USGS Q: E3SM May-L3", e3_usgs_may["rpss"], "#b91c1c"),
    ]
    yb = np.arange(len(bench))
    ax.axvline(0.0, color="0.25", ls="--", lw=1.0)
    for i, (_lbl, r_obj, col) in enumerate(bench):
        ax.errorbar(
            r_obj["point"], i,
            xerr=[[r_obj["point"] - r_obj["ci_lo"]], [r_obj["ci_hi"] - r_obj["point"]]],
            fmt="o", color=col, elinewidth=1.35, capsize=2.6, ms=4.8, zorder=4
        )
        star = "*" if r_obj["sig_pos_95"] else ""
        ax.text(r_obj["ci_hi"] + 0.012, i, f"{r_obj['point']:+.3f}{star}", va="center", ha="left", fontsize=6.8, fontweight="bold", color=col)
    ax.set_yticks(yb)
    ax.set_yticklabels([b[0] for b in bench], fontsize=7.0)
    ax.invert_yaxis()
    ax.set_xlim(-0.22, 0.39)
    ax.set_xlabel("RPSS [95% Block-Bootstrap CI]")
    ax.set_title("(b) Statistical vs. Calibrated Dynamical\n(Normal-Quantile EMOS, b ≥ 0)", loc="left", fontweight="bold")
    ax.xaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)

    # Panel (c): Richardson (2000) Cost-Loss Relative Economic Value (REV) incl. USGS!
    ax = ax2
    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    ax.axvline(1.0 / 3.0, color="0.5", ls=":", lw=0.9)
    rev_curves = [
        ("ERA5 DJF ro_tot Dry (ONI+Soil)", data["blocked_cv_runoff_and_soil"]["DJF_ro_tot_L1_detrended"]["oni_plus_soil"]["rev_low"], "#b91c1c", "-"),
        ("USGS 3-Gauge DJF Dry (ONI+Soil)", usgs_all["seasonal_cv"]["Composite_3Gauge"]["DJF_detrended"]["oni_plus_soil"]["rev_low"], "#0f766e", "-"),
        ("USGS French Broad DJF Dry", usgs_all["seasonal_cv"]["FrenchBroad_03455000"]["DJF_detrended"]["oni_plus_soil"]["rev_low"], "#14b8a6", "--"),
        ("USGS French Broad JJA Dry (Pers.)", usgs_all["seasonal_cv"]["FrenchBroad_03455000"]["JJA_detrended"]["usgs_persistence"]["rev_low"], "#7c3aed", ":"),
        ("Daymet DJF Precip Dry (ONI)", data["blocked_cv_all_seasons_leads"]["Daymet"]["DJF_precip_L1_detrended"]["logistic_main"]["rev_low"], "#1d4ed8", "-"),
        ("ERA5 DJF Precip Dry (CFSv2)", data["cfsv2_probabilistic"]["DJF_L1"]["ERA5"]["detrended"]["cv_cfsv2_emos"]["rev_low"], "#d97706", "-."),
    ]
    for lbl, r_obj, col, ls in rev_curves:
        cl = np.asarray(r_obj["cl_grid"], dtype=float)
        rv = np.asarray([np.nan if v is None else v for v in r_obj["rev"]], dtype=float)
        ax.plot(cl, rv, color=col, ls=ls, lw=1.8, label=f"{lbl} ({r_obj['rev_max']:+.2f})")

    ax.text(1.0 / 3.0 + 0.015, -0.14, "Base rate (1/3)", fontsize=6.8, color="0.4", va="bottom")
    ax.set_xlim(0.05, 0.80)
    ax.set_ylim(-0.17, 1.08)
    ax.set_yticks([0.0, 0.2, 0.4, 0.6, 0.8])
    ax.set_xlabel("Operator Cost–Loss Ratio (C / L)")
    ax.set_ylabel("Relative Economic Value (REV)")
    ax.set_title("(c) Cost–Loss Decision Value (REV)\nERA5 vs. Independent USGS Streamflow", loc="left", fontweight="bold")
    ax.grid(True, ls=":", lw=0.6, color="0.85")
    ax.legend(loc="upper center", ncol=1, frameon=True, framealpha=0.95, fontsize=5.9, bbox_to_anchor=(0.56, 0.995))

    out = FIG_DIR / "fig3_calibration_and_rev.png"
    fig.savefig(out, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"Wrote {out}")


# ===========================================================================
# Figure 4: Non-Stationarity, Three Operational Regimes & NAO Paradox
# ===========================================================================
def make_fig4(data: dict, era5_ex: dict) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(11.8, 7.6), gridspec_kw={"hspace": 0.36, "wspace": 0.24})

    # Panel (a): 1983-2024 Secular Trajectories (DJF Precip + JJA Temp) with Frozen vs Rolling-25yr normal
    ax = axes[0, 0]
    yrs_p, djf_p = _seasonal_series(era5_ex["tp_mm_day"], "DJF", 1983, 2024)
    yrs_s, son_p = _seasonal_series(era5_ex["tp_mm_day"], "SON", 1983, 2024)
    q1_d, q2_d = np.percentile(djf_p[yrs_p <= 2007], [100 / 3, 200 / 3])

    sp_d, ip_d = np.polyfit(yrs_p, djf_p, 1)
    sp_s, ip_s = np.polyfit(yrs_s, son_p, 1)
    ax.axhspan(q1_d, q2_d, color="#cbd5e1", alpha=0.35, label="Frozen 1983–2007 DJF near-normal band")
    ax.plot(yrs_p, djf_p, color="#0f766e", lw=1.6, marker="o", ms=3.2, label=f"DJF Precip ({sp_d*10:+.2f} mm d⁻¹ dec⁻¹)")
    ax.plot(yrs_s, son_p, color="#b45309", lw=1.5, ls="--", marker="s", ms=2.8, alpha=0.85, label=f"SON Precip ({sp_s*10:+.2f} mm d⁻¹ dec⁻¹)")
    ax.plot(yrs_p, sp_d * yrs_p + ip_d, color="#0f766e", lw=1.2, ls=":")
    ax.plot(yrs_s, sp_s * yrs_s + ip_s, color="#b45309", lw=1.2, ls=":")
    ax.axvline(2008.5, color="0.4", ls="-.", lw=0.9)
    ax.text(2009.1, 6.95, "2009–23\nholdout", fontsize=6.9, color="0.35", va="top")
    ax.set_xlim(1982, 2025)
    ax.set_ylim(0.8, 7.3)
    ax.set_ylabel("Seasonal Precipitation (mm day⁻¹)")
    ax.set_xlabel("Year")
    ax.set_title("(a) Opposite-Sign Seasonal Hydroclimate Trends (ERA5 1983–2024)", loc="left", fontweight="bold")
    ax.grid(True, ls=":", lw=0.55, color="0.86")
    ax.legend(loc="upper left", frameon=True, framealpha=0.94, fontsize=6.6)

    # Panel (b): 2009-2023 Frozen Tercile Counts — Precipitation (ERA5)
    skeys = ["DJF", "MAM", "JJA", "SON"]
    slabels = ["DJF\n(Winter)", "MAM\n(Spring)", "JJA\n(Summer)", "SON\n(Autumn)"]
    x = np.arange(4)
    w = 0.25
    ns_e = data["nonstationarity_audit"]["ERA5"]

    ax = axes[0, 1]
    lo = [ns_e[f"{s}_precip"]["late_tercile_counts_frozen_low_near_high"][0] for s in skeys]
    nr = [ns_e[f"{s}_precip"]["late_tercile_counts_frozen_low_near_high"][1] for s in skeys]
    hi = [ns_e[f"{s}_precip"]["late_tercile_counts_frozen_low_near_high"][2] for s in skeys]
    ax.axhline(5.0, color="0.3", ls="--", lw=1.0, label="Stationary (5/15)")
    ax.bar(x - w, lo, width=w, color="#b45309", label="Dry (lower)")
    ax.bar(x, nr, width=w, color="#94a3b8", label="Near-normal")
    ax.bar(x + w, hi, width=w, color="#0f766e", label="Wet (upper)")
    for xi, v0, v2 in zip(x, lo, hi):
        ax.text(xi - w, v0 + 0.25, f"{v0}", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color="#92400e")
        ax.text(xi + w, v2 + 0.25, f"{v2}", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color="#0f766e")
    ax.set_xticks(x)
    ax.set_xticklabels(slabels)
    ax.set_ylim(0, 14.5)
    ax.set_ylabel("Count out of 15 Seasons (2009–2023)")
    ax.set_title("(b) Frozen Precipitation Tercile Drift (Wetter DJF/MAM, Drier SON)", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="upper center", ncol=2, frameon=True, framealpha=0.95, fontsize=6.7)

    # Panel (c): 2009-2023 Frozen Tercile Counts — Temperature (ERA5)
    ax = axes[1, 0]
    lo_t = [ns_e[f"{s}_temp"]["late_tercile_counts_frozen_low_near_high"][0] for s in skeys]
    nr_t = [ns_e[f"{s}_temp"]["late_tercile_counts_frozen_low_near_high"][1] for s in skeys]
    hi_t = [ns_e[f"{s}_temp"]["late_tercile_counts_frozen_low_near_high"][2] for s in skeys]
    ax.axhline(5.0, color="0.3", ls="--", lw=1.0, label="Stationary (5/15)")
    ax.bar(x - w, lo_t, width=w, color="#1d4ed8", label="Cool (lower)")
    ax.bar(x, nr_t, width=w, color="#94a3b8", label="Near-normal")
    ax.bar(x + w, hi_t, width=w, color="#b91c1c", label="Hot (upper)")
    for xi, v0, v2 in zip(x, lo_t, hi_t):
        ax.text(xi - w, v0 + 0.25, f"{v0}", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color="#1e3a8a")
        ax.text(xi + w, v2 + 0.25, f"{v2}", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color="#991b1b")
    ax.set_xticks(x)
    ax.set_xticklabels(slabels)
    ax.set_ylim(0, 14.8)
    ax.set_ylabel("Count out of 15 Seasons (2009–2023)")
    ax.set_title("(c) Frozen Temperature Tercile Drift (9–11 of 15 Seasons 'Hot')", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="upper center", ncol=2, frameon=True, framealpha=0.95, fontsize=6.7)

    # Panel (d): Three-Regime Operational Comparison & Resolved DJF NAO Paradox (2009-2023)
    ax = axes[1, 1]
    tr_e = data["three_regime_sensitivity"]["ERA5"]
    tr_d = data["three_regime_sensitivity"]["Daymet"]

    groups = [
        ("DJF NAO→T2m\n(ERA5)", tr_e["DJF_temp_contemp_NAO"]),
        ("DJF NAO→T2m\n(Daymet)", tr_d["DJF_temp_contemp_NAO"]),
        ("DJF ONI→Precip\n(ERA5)", tr_e["DJF_precip_SON_ONI"]),
        ("DJF ONI→Precip\n(Daymet)", tr_d["DJF_precip_SON_ONI"]),
    ]
    xg = np.arange(len(groups))
    wg = 0.24
    v_frz = [g[1]["frozen_1983_2007"]["rpss"]["point"] for g in groups]
    v_rol = [g[1]["rolling_25yr_causal"]["rpss"]["point"] for g in groups]
    v_det = [g[1]["detrended_fold"]["rpss"]["point"] for g in groups]
    b_frz_bss = [g[1]["frozen_1983_2007"]["bss_multi"]["point"] for g in groups]

    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    b1 = ax.bar(xg - wg, v_frz, width=wg, color="#64748b", label="Frozen 1983–2007 (RPSS)")
    b2 = ax.bar(xg, v_rol, width=wg, color="#0f766e", label="Causal Rolling 25-yr (RPSS)")
    b3 = ax.bar(xg + wg, v_det, width=wg, color="#d97706", label="Fold-Detrended (RPSS)")
    # Overlay unordered frozen BSS marker for the NAO paradox!
    ax.scatter(xg[:2] - wg, b_frz_bss[:2], color="#dc2626", marker="X", s=55, zorder=6, label="Frozen unordered BSS (NAO)")

    for bars in (b1, b2, b3):
        for rect in bars:
            val = rect.get_height()
            yo = val + 0.005 if val >= 0 else val - 0.006
            va = "bottom" if val >= 0 else "top"
            ax.text(rect.get_x() + rect.get_width() / 2, yo, f"{val:+.2f}", ha="center", va=va, fontsize=6.6, fontweight="bold")

    ax.set_xticks(xg)
    ax.set_xticklabels([g[0] for g in groups], fontsize=7.5)
    ax.set_ylim(-0.055, 0.215)
    ax.set_ylabel("Holdout Skill Score (2009–2023)")
    ax.set_title("(d) Three-Regime Baseline Sensitivity & NAO Paradox Resolution", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="upper right", frameon=True, framealpha=0.95, fontsize=6.3)

    fig.subplots_adjust(left=0.065, right=0.985, top=0.93, bottom=0.09)
    out = FIG_DIR / "fig5_nonstationarity_three_regimes.png"
    fig.savefig(out, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"Wrote {out}")


# ===========================================================================
# Figure 5: E3SMv3 S2S2D Year-1+ Coupled Hindcasts Dual Assessment
# ===========================================================================
def make_fig5(data: dict) -> None:
    e3 = data["e3sm_s2s2d"]
    fig = plt.figure(figsize=(14.6, 4.7))
    ax0 = fig.add_axes([0.048, 0.17, 0.215, 0.68])
    ax1 = fig.add_axes([0.415, 0.17, 0.235, 0.68])
    ax2 = fig.add_axes([0.715, 0.17, 0.270, 0.68])

    # Panel (a): Niño-3.4 Forecast Skill & Cold-Tongue Drift (Leads 1-5 Seasons / 3-15 Months)
    ax = ax0
    leads = np.array([1, 2, 3, 4, 5])
    nov_keys = ["init11_DJF_L1", "init11_MAM_L2", "init11_JJA_L3", "init11_SON_L4", "init11_DJF_Y2_L5"]
    may_keys = ["init05_JJA_L1", "init05_SON_L2", "init05_DJF_L3", "init05_MAM_L4", "init05_JJA_Y2_L5"]

    for lbl, ks, col, mk, off in [
        ("1 Nov Init (N=37)", nov_keys, "#1d4ed8", "o", -0.07),
        ("1 May Init (N=35)", may_keys, "#0f766e", "s", +0.07),
    ]:
        r_pts = [e3["enso_skill"][k]["corr_vs_era5_nino34"]["r"] for k in ks]
        r_lo = [e3["enso_skill"][k]["corr_vs_era5_nino34"]["ci_lo"] for k in ks]
        r_hi = [e3["enso_skill"][k]["corr_vs_era5_nino34"]["ci_hi"] for k in ks]
        ax.errorbar(
            leads + off, r_pts,
            yerr=[np.array(r_pts) - np.array(r_lo), np.array(r_hi) - np.array(r_pts)],
            fmt=f"-{mk}", color=col, lw=1.8, capsize=2.8, ms=5.0, label=lbl, zorder=4
        )
    ax.axhline(0.5, color="0.65", ls=":", lw=0.9)
    ax.set_xticks(leads)
    ax.set_xticklabels(["L1\n(3m)", "L2\n(6m)", "L3\n(9m)", "L4\n(12m)", "L5\n(15m)"])
    ax.set_ylim(0.15, 1.05)
    ax.set_ylabel("Niño-3.4 Correlation vs. ERA5 (r)")
    ax.set_xlabel("Forecast Lead (Seasons)")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")

    ax2_twin = ax.twinx()
    ax2_twin.spines["top"].set_visible(False)
    nov_bias = [e3["enso_skill"][k]["bias_C"] for k in nov_keys]
    may_bias = [e3["enso_skill"][k]["bias_C"] for k in may_keys]
    ax2_twin.plot(leads, nov_bias, color="#93c5fd", ls="--", lw=1.2, marker="x", ms=4, label="Nov SST bias (°C)")
    ax2_twin.plot(leads, may_bias, color="#5eead4", ls="--", lw=1.2, marker="+", ms=5, label="May SST bias (°C)")
    ax2_twin.set_ylabel("Cold-Tongue Drift (°C)", color="0.45", labelpad=4)
    ax2_twin.tick_params(axis="y", colors="0.45")
    ax2_twin.set_ylim(-4.5, 0.5)

    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2_twin.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="lower left", frameon=True, framealpha=0.94, fontsize=6.1)
    ax.set_title("(a) E3SMv3 Niño-3.4 Skill & Drift\n(r > 0.55 Out to 15 Months)", loc="left", fontweight="bold")

    # Panel (b): Direct Dynamical Skill over TVA (EmpMem vs Normal-Quantile EMOS)
    ax = ax1
    dyn_cases = [
        ("May→DJF L3 Precip", "init05_DJF_L3_precip_detrended"),
        ("May→DJF L3 ro_tot", "init05_DJF_L3_ro_tot_detrended"),
        ("May→DJF L3 ssro", "init05_DJF_L3_ssro_detrended"),
        ("May→JJA L1 ssro", "init05_JJA_L1_ssro_detrended"),
        ("Nov→DJF L1 Precip", "init11_DJF_L1_precip_detrended"),
        ("Nov→DJF L1 ro_tot", "init11_DJF_L1_ro_tot_detrended"),
        ("Nov→DJF L1 ssro", "init11_DJF_L1_ssro_detrended"),
        ("Nov→MAM L2 ro_tot", "init11_MAM_L2_ro_tot_detrended"),
        ("Nov→JJA L3 Temp", "init11_JJA_L3_temp_detrended"),
        ("Nov→DJF L5 ro_tot", "init11_DJF_Y2_L5_ro_tot_detrended"),
    ]
    yd = np.arange(len(dyn_cases))
    ax.axvline(0.0, color="0.25", ls="--", lw=1.0)
    for i, (_lbl, k) in enumerate(dyn_cases):
        blk = e3["direct_dynamical"][k]
        re = blk["empirical_members"]["rpss"]
        rm = blk["ensmean_emos"]["rpss"]
        rc = blk["ensmean_corr"]["r"]
        ax.errorbar(
            re["point"], i - 0.16,
            xerr=[[re["point"] - re["ci_lo"]], [re["ci_hi"] - re["point"]]],
            fmt="s", color="#94a3b8", mfc="white", elinewidth=1.0, capsize=2.0, ms=4.2,
            label="Empirical Members (3–10 mem)" if i == 0 else None, zorder=3
        )
        ax.errorbar(
            rm["point"], i + 0.16,
            xerr=[[rm["point"] - rm["ci_lo"]], [rm["ci_hi"] - rm["point"]]],
            fmt="o", color="#0f766e", elinewidth=1.3, capsize=2.3, ms=4.7,
            label="Normal-Quantile EMOS (b ≥ 0)" if i == 0 else None, zorder=5
        )
        ax.text(0.42, i, f"r={rc:+.2f}", va="center", ha="right", fontsize=6.7, color="#334155")

    ax.set_yticks(yd)
    ax.set_yticklabels([c[0] for c in dyn_cases], fontsize=7.2)
    ax.invert_yaxis()
    ax.set_xlim(-0.40, 0.44)
    ax.set_xlabel("RPSS vs. ERA5 [95% Block-Bootstrap CI]")
    ax.set_title("(b) Direct Basin Dynamical Skill\n(EMOS Fixes Small-Ensemble Spread)", loc="left", fontweight="bold")
    ax.xaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="lower left", frameon=True, framealpha=0.94, fontsize=6.1)

    # Panel (c): Internal Teleconnection Fidelity (E3SM Niño-3.4 -> TVA vs ERA5 Obs)
    ax = ax2
    tf = e3["internal_teleconnection_fidelity"]
    tf_items = [
        ("Nov→DJF\nL1\nPrecip", tf["NovInit_DJF_L1"]["precip"]),
        ("Nov→DJF\nL1\nro_tot", tf["NovInit_DJF_L1"]["ro_tot"]),
        ("Nov→DJF\nL1\nssro", tf["NovInit_DJF_L1"]["ssro"]),
        ("May→DJF\nL3\nPrecip", tf["MayInit_DJF_L3"]["precip"]),
        ("May→DJF\nL3\nro_tot", tf["MayInit_DJF_L3"]["ro_tot"]),
        ("Nov→MAM\nL2\nPrecip", tf["NovInit_MAM_L2"]["precip"]),
        ("Nov→MAM\nL2\nro_tot", tf["NovInit_MAM_L2"]["ro_tot"]),
    ]
    xt = np.arange(len(tf_items))
    wt = 0.25
    r_pool = [it[1]["e3sm_internal_pooled_r_n34_to_tva"]["r"] for it in tf_items]
    r_em = [it[1]["e3sm_internal_ensmean_r_n34_to_tva"]["r"] for it in tf_items]
    r_obs = [it[1]["era5_obs_r_n34_to_tva"]["r"] for it in tf_items]

    ax.axhline(0.0, color="0.25", ls="--", lw=0.9)
    ax.bar(xt - wt, r_pool, width=wt, color="#93c5fd", edgecolor="#1d4ed8", lw=0.6, label="E3SM internal (pooled mem)")
    ax.bar(xt, r_em, width=wt, color="#1d4ed8", label="E3SM internal (ens. mean)")
    ax.bar(xt + wt, r_obs, width=wt, color="#b45309", label="Observed ERA5 (Niño-3.4→TVA)")

    ax.set_xticks(xt)
    ax.set_xticklabels([it[0] for it in tf_items], fontsize=6.4)
    ax.set_ylim(-0.08, 0.82)
    ax.set_ylabel("Teleconnection r(Niño-3.4, TVA)")
    ax.set_title("(c) Internal Teleconnection Fidelity\n(Nov-L1 Precip Gap vs. Runoff Skill)", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="upper right", frameon=True, framealpha=0.95, fontsize=6.2)

    out = FIG_DIR / "fig4_e3sm_s2s2d_dual_assessment.png"
    fig.savefig(out, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"Wrote {out}")


def main() -> int:
    data = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    era5_ex = _load_monthly_csv(STAGED_DIR / "tva_monthly_means_1980_2024.csv")
    era5_hy = _load_monthly_csv(STAGED_DIR / "era5_tva_monthly_hydro_1980_2025.csv")
    make_fig1(era5_ex, era5_hy)
    make_fig2(data)
    make_fig3(data)
    make_fig4(data, era5_ex)
    make_fig5(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
