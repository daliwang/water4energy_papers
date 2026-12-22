#!/usr/bin/env python3
"""
Generate prototype publication figures for the *Climate Services* manuscript
strictly from verified results/option_a_verification_summary.json.

Outputs (saved in climate_services_paper/figures/):
  1. fig_nonstationarity_and_nao_diagnostic.png
  2. fig_seasonal_rpss_and_rev.png
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
JSON_PATH = ROOT / "results" / "option_a_verification_summary.json"
FIG_DIR = ROOT / "figures"
FIG_DIR.mkdir(parents=True, exist_ok=True)

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["DejaVu Sans"],
        "font.size": 8.5,
        "axes.titlesize": 9.8,
        "axes.labelsize": 8.8,
        "xtick.labelsize": 8.0,
        "ytick.labelsize": 8.0,
        "legend.fontsize": 7.5,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "savefig.dpi": 300,
    }
)


def make_fig_nonstationarity_and_nao(data: dict) -> None:
    fig, axes = plt.subplots(
        1, 3, figsize=(12.4, 4.1),
        gridspec_kw={"width_ratios": [1.15, 1.15, 1.1], "wspace": 0.28}
    )

    seasons = ["DJF\n(Winter)", "MAM\n(Spring)", "JJA\n(Summer)", "SON\n(Autumn)"]
    skeys = ["DJF", "MAM", "JJA", "SON"]
    x = np.arange(len(skeys))

    # Panel (a): 2009-2023 frozen tercile counts — Precipitation (ERA5)
    ax = axes[0]
    ns_e = data["nonstationarity_audit"]["ERA5"]
    lo = np.array([ns_e[f"{s}_precip"]["late_tercile_counts_frozen_low_near_high"][0] for s in skeys])
    nr = np.array([ns_e[f"{s}_precip"]["late_tercile_counts_frozen_low_near_high"][1] for s in skeys])
    hi = np.array([ns_e[f"{s}_precip"]["late_tercile_counts_frozen_low_near_high"][2] for s in skeys])
    w = 0.26
    ax.axhline(5.0, color="0.3", ls="--", lw=1.0, label="Stationary expectation (5/15)")
    ax.bar(x - w, lo, width=w, color="#b45309", label="Dry (lower tercile)")
    ax.bar(x, nr, width=w, color="#94a3b8", label="Near-normal")
    ax.bar(x + w, hi, width=w, color="#0f766e", label="Wet (upper tercile)")
    for xi, v0, v2 in zip(x, lo, hi):
        ax.text(xi - w, v0 + 0.25, f"{v0}", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color="#92400e")
        ax.text(xi + w, v2 + 0.25, f"{v2}", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color="#0f766e")
    ax.set_xticks(x)
    ax.set_xticklabels(seasons)
    ax.set_ylim(0, 15.2)
    ax.set_yticks([0, 3, 6, 9, 12])
    ax.set_ylabel("Count out of 15 Seasons (2009–2023)")
    ax.set_title("(a) Precipitation Regime Shift (ERA5)\nWetter Winters vs. Drier Autumns", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="upper center", ncol=2, frameon=True, framealpha=0.95, fontsize=6.5, columnspacing=0.8)

    # Panel (b): 2009-2023 frozen tercile counts — Air Temperature (ERA5)
    ax = axes[1]
    lo_t = np.array([ns_e[f"{s}_temp"]["late_tercile_counts_frozen_low_near_high"][0] for s in skeys])
    nr_t = np.array([ns_e[f"{s}_temp"]["late_tercile_counts_frozen_low_near_high"][1] for s in skeys])
    hi_t = np.array([ns_e[f"{s}_temp"]["late_tercile_counts_frozen_low_near_high"][2] for s in skeys])
    ax.axhline(5.0, color="0.3", ls="--", lw=1.0, label="Stationary (5/15)")
    ax.bar(x - w, lo_t, width=w, color="#1d4ed8", label="Cool (lower)")
    ax.bar(x, nr_t, width=w, color="#94a3b8", label="Near-normal")
    ax.bar(x + w, hi_t, width=w, color="#b91c1c", label="Hot (upper)")
    for xi, v0, v2 in zip(x, lo_t, hi_t):
        ax.text(xi - w, v0 + 0.25, f"{v0}", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color="#1e3a8a")
        ax.text(xi + w, v2 + 0.25, f"{v2}", ha="center", va="bottom", fontsize=7.5, fontweight="bold", color="#991b1b")
    ax.set_xticks(x)
    ax.set_xticklabels(seasons)
    ax.set_ylim(0, 15.2)
    ax.set_yticks([0, 3, 6, 9, 12])
    ax.set_title("(b) Temperature Warming Shift (ERA5)\n9–11 of 15 Recent Seasons Are 'Hot'", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="upper center", ncol=2, frameon=True, framealpha=0.95, fontsize=6.5, columnspacing=0.8)

    # Panel (c): Resolving the Contemporaneous DJF NAO Paradox (ERA5 & Daymet)
    ax = axes[2]
    d_e = data["nao_anomaly_diagnosis"]["ERA5"]
    d_d = data["nao_anomaly_diagnosis"]["Daymet"]
    cats = ["Frozen\n2009–23\n(ERA5)", "Detrended\n2009–23\n(ERA5)", "Frozen\n41-yr CV\n(ERA5)", "Detrended\n2009–23\n(Daymet)"]
    hss_vals = [
        d_e["holdout_2009_2023_frozen"]["heidke"],
        d_e["holdout_2009_2023_detrended"]["heidke"],
        # use BSS_multi & RPSS cleanly across all 4
        d_e["blocked_cv_frozen"]["bss_multi"]["point"],
        d_d["holdout_2009_2023_detrended"]["heidke"],
    ]
    # Better: plot identical metrics (BSS_multi vs Ordered RPSS) across all 4 bars!
    bss_vals = [
        d_e["holdout_2009_2023_frozen"]["bss_multi"]["point"],
        d_e["holdout_2009_2023_detrended"]["bss_multi"]["point"],
        d_e["blocked_cv_frozen"]["bss_multi"]["point"],
        d_d["holdout_2009_2023_detrended"]["bss_multi"]["point"],
    ]
    rpss_vals = [
        d_e["holdout_2009_2023_frozen"]["rpss"]["point"],
        d_e["holdout_2009_2023_detrended"]["rpss"]["point"],
        d_e["blocked_cv_frozen"]["rpss"]["point"],
        d_d["holdout_2009_2023_detrended"]["rpss"]["point"],
    ]
    xc = np.arange(len(cats))
    wc = 0.34
    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    b1 = ax.bar(xc - wc / 2, bss_vals, width=wc, color="#64748b", label="Unordered BSS")
    b2 = ax.bar(xc + wc / 2, rpss_vals, width=wc, color="#0f766e", label="Ordered RPSS")
    for rect, val in list(zip(b1, bss_vals)) + list(zip(b2, rpss_vals)):
        yoff = val + 0.004 if val >= 0 else val - 0.006
        va = "bottom" if val >= 0 else "top"
        ax.text(rect.get_x() + rect.get_width() / 2, yoff, f"{val:+.3f}", ha="center", va=va, fontsize=6.9, fontweight="bold")
    ax.set_xticks(xc)
    ax.set_xticklabels(cats, fontsize=7.4)
    ax.set_ylim(-0.045, 0.135)
    ax.set_ylabel("Skill Score (DJF NAO → DJF Temp)")
    ax.set_title("(c) Contemporaneous NAO Paradox\n(r = +0.53 in 2009–23 Yet Frozen BSS < 0)", loc="left", fontweight="bold")
    ax.yaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="upper right", frameon=True, framealpha=0.94, fontsize=7.0)

    fig.suptitle(
        "Non-Stationarity in Tennessee Valley Seasonal Terciles (1983–2007 Baseline vs. 2009–2023)",
        fontsize=10.8, fontweight="bold", y=0.99
    )
    fig.subplots_adjust(left=0.055, right=0.985, top=0.82, bottom=0.17)
    out = FIG_DIR / "fig_nonstationarity_and_nao_diagnostic.png"
    fig.savefig(out, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"Wrote {out}")


def make_fig_rpss_and_rev(data: dict) -> None:
    fig, axes = plt.subplots(
        1, 2, figsize=(11.6, 4.4),
        gridspec_kw={"width_ratios": [1.35, 1.0], "wspace": 0.25}
    )

    # Panel (a): 42-year Purged Blocked-CV RPSS [95% MBB CI] across key seasonal cases (ERA5 vs Daymet)
    cases = [
        ("DJF Precip L1 (Detrended)", "DJF_precip_L1_detrended"),
        ("DJF Precip L1 (Frozen)", "DJF_precip_L1_frozen"),
        ("DJF Precip L2 (Detrended)", "DJF_precip_L2_detrended"),
        ("DJF Precip L3 (Detrended)", "DJF_precip_L3_detrended"),
        ("DJF Precip L4 / Yr-1 (Detr.)", "DJF_precip_L4_detrended"),
        ("DJF Temp L1 (Detrended)", "DJF_temp_L1_detrended"),
        ("MAM Precip L1 (Detrended)", "MAM_precip_L1_detrended"),
        ("JJA Precip L1 (Detrended)", "JJA_precip_L1_detrended"),
        ("JJA Temp L1 (Detrended)", "JJA_temp_L1_detrended"),
        ("SON Precip L1 (Detrended)", "SON_precip_L1_detrended"),
    ]
    ax = axes[0]
    y = np.arange(len(cases))
    ax.axvline(0.0, color="0.25", ls="--", lw=1.0, zorder=1)
    for idx, (_lbl, key) in enumerate(cases):
        re = data["blocked_cv_all_seasons_leads"]["ERA5"][key]["logistic_main"]["rpss"]
        rd = data["blocked_cv_all_seasons_leads"]["Daymet"][key]["logistic_main"]["rpss"]
        ax.errorbar(
            re["point"], idx - 0.16,
            xerr=[[re["point"] - re["ci_lo"]], [re["ci_hi"] - re["point"]]],
            fmt="o", color="#0f766e", ecolor="#0f766e", elinewidth=1.2, capsize=2.5, ms=5.0,
            label="ERA5 (1° reanalysis)" if idx == 0 else None, zorder=4
        )
        ax.errorbar(
            rd["point"], idx + 0.16,
            xerr=[[rd["point"] - rd["ci_lo"]], [rd["ci_hi"] - rd["point"]]],
            fmt="s", color="#1d4ed8", ecolor="#1d4ed8", elinewidth=1.2, capsize=2.5, ms=4.8, mfc="white",
            label="Daymet V4 (1 km gauge-based)" if idx == 0 else None, zorder=4
        )
    ax.axhline(4.5, color="0.82", lw=0.8)
    ax.set_yticks(y)
    ax.set_yticklabels([c[0] for c in cases], fontsize=7.9)
    ax.invert_yaxis()
    ax.set_xlim(-0.36, 0.22)
    ax.set_xlabel("Ranked Probability Skill Score (RPSS) with 95% Block-Bootstrap CI")
    ax.set_title("(a) 42-Year Purged Blocked-CV Skill (Strict Causal ONI/NAO)", loc="left", fontweight="bold")
    ax.xaxis.grid(True, ls=":", lw=0.6, color="0.85")
    ax.set_axisbelow(True)
    ax.legend(loc="center left", bbox_to_anchor=(0.01, 0.42), frameon=True, framealpha=0.96, fontsize=7.3)

    # Panel (b): Richardson (2000) Cost-Loss Relative Economic Value (REV) — DJF Precip Lead 1
    ax = axes[1]
    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    curves = [
        ("Daymet Detr. — Dry Winter (L1)", "Daymet", "DJF_precip_L1_detrended", "rev_low", "#b45309", "-"),
        ("Daymet Detr. — Wet Winter (L1)", "Daymet", "DJF_precip_L1_detrended", "rev_high", "#1d4ed8", "-"),
        ("ERA5 Detr. — Dry Winter (L1)", "ERA5", "DJF_precip_L1_detrended", "rev_low", "#d97706", "--"),
        ("ERA5 Frozen — Wet Winter (L1)", "ERA5", "DJF_precip_L1_frozen", "rev_high", "#0f766e", "--"),
    ]
    for lbl, ds, key, rkey, col, ls in curves:
        rev_obj = data["blocked_cv_all_seasons_leads"][ds][key]["logistic_main"][rkey]
        cl = np.asarray(rev_obj["cl_grid"], dtype=float)
        rv = np.asarray([np.nan if v is None else v for v in rev_obj["rev"]], dtype=float)
        ax.plot(cl, rv, color=col, ls=ls, lw=1.9, label=f"{lbl} (max={rev_obj['rev_max']:+.2f})")

    ax.axvline(1.0 / 3.0, color="0.5", ls=":", lw=0.9)
    ax.text(1.0 / 3.0 + 0.015, 0.345, "Base rate\n(1/3)", fontsize=7.0, color="0.4", va="top")
    ax.set_xlim(0.05, 0.70)
    ax.set_ylim(-0.14, 0.36)
    ax.set_xlabel("Operator Cost–Loss Ratio (C / L)")
    ax.set_ylabel("Relative Economic Value (REV)")
    ax.set_title("(b) Cost–Loss Value: DJF Precip (Lead 1)", loc="left", fontweight="bold")
    ax.grid(True, ls=":", lw=0.6, color="0.85")
    ax.legend(loc="lower right", frameon=True, framealpha=0.95, fontsize=6.7)

    fig.subplots_adjust(left=0.19, right=0.98, top=0.90, bottom=0.15)
    out = FIG_DIR / "fig_seasonal_rpss_and_rev.png"
    fig.savefig(out, dpi=300, facecolor="white")
    plt.close(fig)
    print(f"Wrote {out}")


def main() -> int:
    data = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    make_fig_nonstationarity_and_nao(data)
    make_fig_rpss_and_rev(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
