#!/usr/bin/env python3
"""Generate v8 (R2 Verification Polish) publication figures (Figs. 1-5 + Fig. S1)
exclusively into ../figures_v8/ (300-DPI PNG, vector PDF, LZW TIFF).

R2 visual & governance upgrades over v7:
  - Fig. 3a: Strictly Frozen Blocked CV (1983-2024) reliability diagram + non-overlapping bin-count (n) offsets
  - Fig. 3c-d: Strictly Frozen Blocked CV REV over C/L in [0.05, 0.80] + direct USGS East (ONI+CPC Soil) dry-winter curve
  - Fig. 4b: Restored significance asterisk on '+0.21*' in title
  - Fig. 4d: Explicit 'Non-Precip RO partial r(N34,RO|P)' label on Bar Group 4
  - Fig. 5a: Accurate 'Implied Non-Runoff Shift (ET + LDAS)' phrasing
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import plot_v7_figures as p7

p7.FIG_DIR = ROOT / "figures_v8"
p7.FIG_DIR.mkdir(parents=True, exist_ok=True)
V8_ADD_JSON = ROOT / "results_v8" / "v8_r2_addendum.json"


def make_fig3_v8(S3: dict, V8: dict) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(14.4, 9.2), gridspec_kw={"hspace": 0.37, "wspace": 0.45})
    rv = V8["r2_p4_causal_rev_and_3cat"]["rev_and_3cat_by_regime"]

    # Panel (a): Strictly Frozen Blocked CV Dry-Tercile Reliability (non-overlapping bin counts!)
    ax = axes[0, 0]
    ax.plot([0, 1], [0, 1], color="0.3", ls="--", lw=1.0, label="Perfect reliability")
    ax.axhline(1 / 3, color="0.78", ls=":", lw=0.8)
    ax.axvline(1 / 3, color="0.78", ls=":", lw=0.8)
    rel_series = [
        ("HCDN-6 (ONI+CPC Soil)", rv["HCDN6__ONI_CPC_Soil__frozen"]["murphy_dry"], "#0f766e", "s", True),
        ("HCDN-6 (ONI+ERA5 Soil)", rv["HCDN6__ONI_ERA5_Soil__frozen"]["murphy_dry"], "#b91c1c", "o", False),
        ("HCDN-6 (Nov-1 Coupled-3 RO)", rv["HCDN6__Nov1_Coupled3_RO__frozen"]["murphy_dry"], "#7c3aed", "D", True),
        ("HCDN-6 (ONI+Lagged Q)", rv["HCDN6__ONI_Q__frozen"]["murphy_dry"], "#1d4ed8", "^", False),
        ("Daymet DJF P (Oct-1 CFSv2)", rv["Daymet_DJF_P__Oct1_CFSv2__frozen"]["murphy_dry"], "#d97706", "v", False),
    ]
    placed: list[tuple[float, float]] = []
    for lbl, m_obj, col, mk, show_n in rel_series:
        bins = [b for b in m_obj["bins"] if b["n"] >= 2]
        if not bins:
            continue
        px = [b["mean_p"] for b in bins]
        oy = [b["obs_freq"] for b in bins]
        sz = [max(30, b["n"] * 3.3) for b in bins]
        ax.plot(px, oy, color=col, lw=1.6, alpha=0.9, zorder=3)
        ax.scatter(
            px, oy, s=sz, color=col, marker=mk, edgecolors="white", lw=0.75,
            label=f"{lbl} ({m_obj['reliability']:.3f}/{m_obj['resolution']:.3f})", zorder=4,
        )
        if show_n:
            for b in bins:
                # Special clean placement to stay outside the lower-right legend box (x>0.55, y<0.28)
                if col == "#7c3aed" and b["obs_freq"] < 0.05 and b["mean_p"] > 0.50:
                    best_xy = (b["mean_p"] - 0.085, 0.055)
                elif col == "#0f766e" and 0.45 < b["mean_p"] < 0.58:
                    best_xy = (b["mean_p"] + 0.055, b["obs_freq"] - 0.045)
                else:
                    cands = (
                        [(0.0, 0.058), (-0.055, 0.048), (0.055, 0.048), (0.0, -0.060)]
                        if col == "#0f766e"
                        else [(0.0, -0.060), (-0.060, 0.045), (0.060, -0.045), (0.0, 0.055)]
                    )
                    best_xy = (float(np.clip(b["mean_p"], 0.05, 0.95)), float(np.clip(b["obs_freq"] + 0.05, 0.05, 0.95)))
                    for dx, dy in cands:
                        cx = float(np.clip(b["mean_p"] + dx, 0.045, 0.955))
                        cy = float(np.clip(b["obs_freq"] + dy, 0.045, 0.955))
                        in_leg = (cx > 0.54 and cy < 0.30)
                        if not in_leg and all(abs(cx - px0) > 0.085 or abs(cy - py0) > 0.055 for px0, py0 in placed):
                            best_xy = (cx, cy)
                            break
                placed.append(best_xy)
                ax.text(best_xy[0], best_xy[1], f"n={b['n']}", fontsize=6.4, fontweight="bold",
                        color=col, ha="center", va="center", zorder=6,
                        bbox=dict(boxstyle="round,pad=0.08", fc="white", ec="none", alpha=0.78))
    ax.text(0.03, 0.95, "Frozen Blocked CV (1983–2024, N=42)\nMarker size & labels show bin counts",
            fontsize=6.6, color="0.28", va="top", ha="left", style="italic")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_xlabel("Forecast Probability (Dry / Low-Flow Tercile)")
    ax.set_ylabel("Observed Relative Frequency")
    ax.set_title("(a) Dry-Tercile Reliability — Frozen CV (Reliability / Resolution)", loc="left", fontweight="bold")
    ax.grid(True, ls=":", lw=0.55, color="0.86")
    ax.legend(loc="lower right", frameon=True, framealpha=0.95, fontsize=6.6)

    # Panel (b): Common-Period Issue-Date-Matched Comparison (unchanged verified v3/v7 data)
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

    # Panel (c): Strictly Frozen Blocked CV Dry-Winter REV (HCDN-6 + Direct USGS East curve!)
    ax = axes[1, 0]
    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    ax.axvline(1 / 3, color="0.5", ls=":", lw=0.9)
    dry_curves = [
        ("East (ONI+CPC Soil, Frz)", rv["East__ONI_CPC_Soil__frozen"]["dry_rev_80"], "#047857", "-", True, 2.2),
        ("HCDN-6 (ONI+CPC Soil, Frz)", rv["HCDN6__ONI_CPC_Soil__frozen"]["dry_rev_80"], "#0f766e", "--", True, 1.9),
        ("HCDN-6 (Nov-1 Coupled-3, Frz)", rv["HCDN6__Nov1_Coupled3_RO__frozen"]["dry_rev_80"], "#7c3aed", "-.", False, 1.8),
        ("HCDN-6 (ONI+ERA5 Soil, Frz)", rv["HCDN6__ONI_ERA5_Soil__frozen"]["dry_rev_80"], "#b91c1c", ":", False, 1.7),
        ("HCDN-6 (ONI+Lagged Q, Frz)", rv["HCDN6__ONI_Q__frozen"]["dry_rev_80"], "#1d4ed8", (0, (3, 1, 1, 1)), False, 1.6),
    ]
    for lbl, r_obj, col, ls, shade, lw in dry_curves:
        cl = np.asarray(r_obj["cl_grid"], dtype=float)
        rv_y = np.asarray([np.nan if v is None else v for v in r_obj["rev"]], dtype=float)
        lo = np.asarray([np.nan if v is None else v for v in r_obj["ci_lo"]], dtype=float)
        hi = np.asarray([np.nan if v is None else v for v in r_obj["ci_hi"]], dtype=float)
        ax.plot(cl, rv_y, color=col, ls=ls, lw=lw, label=f"{lbl} (iREV={r_obj['integrated_pos_rev']:.2f})")
        if shade:
            ax.fill_between(cl, lo, hi, color=col, alpha=0.12)
    ax.text(0.065, -0.41, "95% CI > 0 (Frozen CV): East CPC [0.10–0.70],\nHCDN-6 CPC & Coupled-3 [0.15], ONI+Q [0.10–0.15], ERA5 none",
            fontsize=6.3, color="0.28", va="bottom", ha="left", style="italic")
    ax.set_xlim(0.05, 0.80)
    ax.set_ylim(-0.45, 0.96)
    ax.set_xlabel("Operator Cost–Loss Ratio (C / L)")
    ax.set_ylabel("Dry-Tercile REV [95% CI shaded]")
    ax.set_title(
        "(c) Dry-Winter (c=0) REV — Frozen Blocked CV (C/L ∈ [0.05, 0.80])\n(Low-Cost Preparedness on HCDN-6; Broad Hedging in East)",
        loc="left", fontweight="bold",
    )
    ax.grid(True, ls=":", lw=0.6, color="0.85")
    ax.legend(loc="upper right", frameon=True, framealpha=0.95, fontsize=6.4)

    # Panel (d): Strictly Frozen Blocked CV Wet-Winter REV
    ax = axes[1, 1]
    ax.axhline(0.0, color="0.25", ls="--", lw=1.0)
    ax.axvline(1 / 3, color="0.5", ls=":", lw=0.9)
    wet_curves = [
        ("HCDN-6 Wet (ONI+CPC Soil, Frz)", rv["HCDN6__ONI_CPC_Soil__frozen"]["wet_rev_80"], "#0f766e", "-", True),
        ("HCDN-6 Wet (Nov-1 Coupled-3, Frz)", rv["HCDN6__Nov1_Coupled3_RO__frozen"]["wet_rev_80"], "#7c3aed", "-.", True),
        ("HCDN-6 Wet (ONI+ERA5 Soil, Frz)", rv["HCDN6__ONI_ERA5_Soil__frozen"]["wet_rev_80"], "#b91c1c", "--", False),
        ("HCDN-6 Wet (ONI+Lagged Q, Frz)", rv["HCDN6__ONI_Q__frozen"]["wet_rev_80"], "#1d4ed8", ":", False),
    ]
    for lbl, r_obj, col, ls, shade in wet_curves:
        cl = np.asarray(r_obj["cl_grid"], dtype=float)
        rv_y = np.asarray([np.nan if v is None else v for v in r_obj["rev"]], dtype=float)
        lo = np.asarray([np.nan if v is None else v for v in r_obj["ci_lo"]], dtype=float)
        hi = np.asarray([np.nan if v is None else v for v in r_obj["ci_hi"]], dtype=float)
        ax.plot(cl, rv_y, color=col, ls=ls, lw=1.9, label=f"{lbl} (iREV={r_obj['integrated_pos_rev']:.2f})")
        if shade:
            ax.fill_between(cl, lo, hi, color=col, alpha=0.14)
    ax.axvspan(0.10, 0.35, color="#fef3c7", alpha=0.48, zorder=0)
    ax.text(0.225, -0.40, "Low C/L flood zone\n(0 CPC/NMME/Q CI > 0)", ha="center", va="bottom", fontsize=6.9, color="#92400e", style="italic")
    ax.set_xlim(0.05, 0.80)
    ax.set_ylim(-0.45, 0.96)
    ax.set_xlabel("Operator Cost–Loss Ratio (C / L)")
    ax.set_ylabel("Wet-Tercile REV [95% CI shaded]")
    ax.set_title(
        "(d) Wet-Winter (c=2) REV — Frozen Blocked CV (Flood-Control Check)\n(CPC Soil, Coupled-3 & ONI+Q CIs Span Zero Across Flood Zone)",
        loc="left", fontweight="bold",
    )
    ax.grid(True, ls=":", lw=0.6, color="0.85")
    ax.legend(loc="upper right", frameon=True, framealpha=0.95, fontsize=6.6)

    fig.subplots_adjust(left=0.06, right=0.985, top=0.93, bottom=0.08)
    p7._save_all(fig, "fig3_calibration_and_rev")


def make_fig4_v8(S3: dict, V7: dict) -> None:
    """Identical to v7 Fig. 4 with restored '+0.21*' significance asterisk in Panel (b)
    and explicit 'partial r(N34,RO|P)' label in Panel (d)."""
    src = Path(p7.__file__).read_text(encoding="utf-8")
    # Monkey-patch text strings cleanly by running a copy of make_fig4 with the 2 exact upgrades
    patched = src.replace(
        '"(b) Deployable NMME EMOS Skill (Blocked vs. Causal Expanding CV)\\n(Spring P +0.21/+0.30*, Coupled East RO +0.36/+0.34*, SPEAR JJA +0.17*)"',
        '"(b) Deployable NMME EMOS Skill (Blocked vs. Causal Expanding CV)\\n(Spring P +0.21*/+0.30*, East RO +0.36*/+0.34*, SPEAR +0.17*)"',
    ).replace(
        '"Non-Precip RO\\npartial r | P"',
        '"Non-Precip RO\\npartial r(N34,RO|P)"',
    )
    ns = dict(p7.__dict__)
    exec(compile(patched, "plot_v8_fig4_patch", "exec"), ns)
    ns["FIG_DIR"] = p7.FIG_DIR
    ns["make_fig4"](S3, V7)


def make_fig5_v8(S2: dict, V7: dict, era5_exact: dict, cpc_hy: dict, usgs_ex: dict) -> None:
    src = Path(p7.__file__).read_text(encoding="utf-8")
    patched = src.replace(
        '"(a) Three-Way Winter Drift: Only Coupled ERA5 Dried\\n(NOAA CPC & USGS Wetted; Non-Conservative ERA5 LDAS Sink)"',
        '"(a) Three-Way Winter Drift: Only Coupled ERA5 Dried\\n(NOAA CPC & USGS Wetted; Implied ERA5 Non-Runoff Shift)"',
    )
    ns = dict(p7.__dict__)
    exec(compile(patched, "plot_v8_fig5_patch", "exec"), ns)
    ns["FIG_DIR"] = p7.FIG_DIR
    ns["make_fig5"](S2, V7, era5_exact, cpc_hy, usgs_ex)


def main() -> int:
    S3 = json.loads(p7.V3_MAIN_JSON.read_text(encoding="utf-8"))
    U3 = json.loads(p7.V3_USGS_JSON.read_text(encoding="utf-8"))
    S2 = json.loads(p7.V2_MAIN_JSON.read_text(encoding="utf-8"))
    V7 = json.loads(p7.V7_ADD_JSON.read_text(encoding="utf-8"))
    V8 = json.loads(V8_ADD_JSON.read_text(encoding="utf-8"))

    era5_exact = p7._load_monthly_csv(p7.STAGED_DIR / "era5_tva_exact_monthly_hydro_1980_2025.csv", time_col="month")
    cpc_hy = p7._load_monthly_csv(p7.STAGED_DIR / "cpc_tva_monthly_hydro_1980_2025.csv", time_col="ym")
    usgs_ex = p7._load_monthly_csv(p7.STAGED_DIR / "usgs_tva_expanded_monthly_1980_2024.csv", time_col="month")

    p7.make_fig1(era5_exact, cpc_hy, usgs_ex)
    p7.make_fig2(S2, S3, U3, V7)
    make_fig3_v8(S3, V8)
    make_fig4_v8(S3, V7)
    make_fig5_v8(S2, V7, era5_exact, cpc_hy, usgs_ex)
    p7.make_figS1(S2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
