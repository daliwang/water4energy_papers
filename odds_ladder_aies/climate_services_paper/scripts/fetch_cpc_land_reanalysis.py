#!/usr/bin/env python3
"""Fetch independent NOAA CPC land-surface water-balance benchmarks for the Tennessee Valley (1980-2025).

Sources (100% public, published, zero authentication):
1. NOAA CPC Global Monthly Soil Moisture V2 (0.5 deg, Fan & van den Dool 2004, JGR) via IRI Data Library:
   - Full TVA bounding box (34-38N, 90-81W), East (85-81W), Central-West (90-85W)
2. NOAA CPC US Climate Division Leaky-Bucket Water Balance (Huang et al. 1996, J. Climate) via ftp.cpc.ncep.noaa.gov:
   - Area-weighted Tennessee Valley climate divisions (soil moisture w [mm], runoff r [mm/d],
     precip p [mm/d], temperature t [C], ET e [mm/d]).

Writes: data_staged/cpc_tva_monthly_hydro_1980_2025.csv
"""
from __future__ import annotations

import calendar
import csv
import pathlib
import subprocess
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT_CSV = ROOT / "data_staged" / "cpc_tva_monthly_hydro_1980_2025.csv"


def curl_get(url: str, timeout: int = 45) -> str:
    return subprocess.check_output(
        ["curl", "-4sS", "--fail", "--max-time", str(timeout), url],
        text=True,
    )


def fetch_cpc_gmsm_box(lat_s: float, lat_n: float, lon_w_360: float, lon_e_360: float) -> dict[tuple[int, int], float]:
    url = (
        "https://iridl.ldeo.columbia.edu/SOURCES/.NOAA/.NCEP/.CPC/.GMSM/.w/"
        f"T/(Jan%201980)/(Dec%202025)/RANGE/"
        f"Y/({lat_s})/({lat_n})/RANGEEDGES/"
        f"X/({lon_w_360})/({lon_e_360})/RANGEEDGES/"
        "%5BX/Y%5Daverage/gridtable.tsv"
    )
    txt = curl_get(url, timeout=60)
    rows: dict[tuple[int, int], float] = {}
    for line in txt.splitlines()[2:]:
        parts = line.split()
        if len(parts) < 2:
            continue
        t_months = float(parts[0])
        val = float(parts[1])
        m_int = int(np.floor(t_months))
        yr = 1960 + m_int // 12
        mo = 1 + (m_int % 12)
        if 1980 <= yr <= 2025 and np.isfinite(val):
            rows[(yr, mo)] = val
    return rows


def parse_cdldict() -> list[dict]:
    txt = curl_get("https://ftp.cpc.ncep.noaa.gov/wd51yf/us/cdldict.dat", timeout=30)
    recs = []
    for line in txt.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 6:
            continue
        try:
            cd = int(parts[0])
            st = int(parts[1])
            dv = int(parts[2])
            lat = float(parts[3])
            lon_w = float(parts[4])
            area = float(parts[5])
        except ValueError:
            continue
        recs.append({
            "cd": cd,
            "state_id": st,
            "div_id": dv,
            "lat": lat,
            "lon_w": lon_w,
            "area_sqmi": area,
        })
    return recs


def parse_friendly_file(fname: str, target_cds: set[int]) -> dict[int, dict[tuple[int, int], float]]:
    txt = curl_get(f"https://ftp.cpc.ncep.noaa.gov/wd51yf/us/{fname}", timeout=60)
    out: dict[int, dict[tuple[int, int], float]] = {cd: {} for cd in target_cds}
    cur_cd = None
    for line in txt.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("cd#="):
            cur_cd = int(s.replace("cd#=", " ").split()[0])
            continue
        if cur_cd not in target_cds:
            continue
        parts = s.split()
        if len(parts) == 13:
            yr = int(parts[0])
            if 1980 <= yr <= 2025:
                for mo in range(1, 13):
                    val = float(parts[mo])
                    if val > -900:
                        out[cur_cd][(yr, mo)] = val
    return out


def weighted_series(
    data_by_cd: dict[int, dict[tuple[int, int], float]],
    weights: dict[int, float],
    per_day: bool = False,
) -> dict[tuple[int, int], float]:
    res: dict[tuple[int, int], float] = {}
    for yr in range(1980, 2026):
        for mo in range(1, 13):
            num, den = 0.0, 0.0
            for cd, wt in weights.items():
                v = data_by_cd[cd].get((yr, mo), np.nan)
                if np.isfinite(v):
                    num += wt * v
                    den += wt
            if den > 0:
                val = num / den
                if per_day:
                    val /= calendar.monthrange(yr, mo)[1]
                res[(yr, mo)] = val
            else:
                res[(yr, mo)] = np.nan
    return res


def load_csv_by_ym(path: pathlib.Path, cols: list[str]) -> dict[tuple[int, int], dict[str, float]]:
    out = {}
    with path.open() as f:
        for r in csv.DictReader(f):
            if "ym" in r and "-" in r["ym"]:
                yr, mo = map(int, r["ym"].split("-")[:2])
            elif "month" in r and "-" in str(r["month"]):
                yr, mo = map(int, r["month"].split("-")[:2])
            else:
                yr, mo = int(r["year"]), int(r["month"])
            out[(yr, mo)] = {c: (float(r[c]) if r[c] not in ("", "nan", "NaN") else np.nan) for c in cols}
    return out


def corr_pair(a: list[float], b: list[float]) -> float:
    aa, bb = np.array(a, dtype=float), np.array(b, dtype=float)
    m = np.isfinite(aa) & np.isfinite(bb)
    return float(np.corrcoef(aa[m], bb[m])[0, 1])


def main() -> None:
    print("1. Fetching NOAA CPC Global Monthly Soil Moisture V2 (0.5 deg) from IRI DL...")
    gmsm_box = fetch_cpc_gmsm_box(34.0, 38.0, 270.0, 279.0)
    gmsm_east = fetch_cpc_gmsm_box(34.0, 38.0, 275.0, 279.0)
    gmsm_cw = fetch_cpc_gmsm_box(34.0, 38.0, 270.0, 275.0)
    print(f"   GMSM box: {len(gmsm_box)} months, mean={np.mean(list(gmsm_box.values())):.1f} mm")

    print("2. Fetching NOAA CPC US Climate Division dictionary...")
    cd_list = parse_cdldict()
    tva_divs = [
        r for r in cd_list
        if 34.0 <= r["lat"] <= 37.6 and 81.2 <= r["lon_w"] <= 89.5
    ]
    print(f"   Selected {len(tva_divs)} TVA-region US Climate Divisions (area={sum(r['area_sqmi'] for r in tva_divs):,.0f} sq mi):")
    for r in tva_divs:
        print(f"     cd={r['cd']:3d} state={r['state_id']:2d} div={r['div_id']} "
              f"lat={r['lat']:.2f} lon=-{r['lon_w']:.2f} area={r['area_sqmi']:.0f}")

    target_cds = {r["cd"] for r in tva_divs}
    w_all = {r["cd"]: r["area_sqmi"] for r in tva_divs}
    w_east = {r["cd"]: r["area_sqmi"] for r in tva_divs if r["lon_w"] <= 85.0}
    w_cw = {r["cd"]: r["area_sqmi"] for r in tva_divs if r["lon_w"] > 85.0}

    print("3. Downloading CPC US Climate Division Water Balance (w, r, p, t, e; 1980-2025)...")
    w_raw = parse_friendly_file("w.1896_2026.friendly", target_cds)
    r_raw = parse_friendly_file("r.1896_2026.friendly", target_cds)
    p_raw = parse_friendly_file("p.1896_2026.friendly", target_cds)
    t_raw = parse_friendly_file("t.1896_2026.friendly", target_cds)
    e_raw = parse_friendly_file("e.1896_2026.friendly", target_cds)

    series = {
        "cpc_gmsm_soilw_mm": gmsm_box,
        "cpc_gmsm_soilw_east_mm": gmsm_east,
        "cpc_gmsm_soilw_cw_mm": gmsm_cw,
        "cpc_div_soilw_mm": weighted_series(w_raw, w_all, per_day=False),
        "cpc_div_soilw_east_mm": weighted_series(w_raw, w_east, per_day=False),
        "cpc_div_soilw_cw_mm": weighted_series(w_raw, w_cw, per_day=False),
        "cpc_div_runoff_mm_day": weighted_series(r_raw, w_all, per_day=True),
        "cpc_div_runoff_east_mm_day": weighted_series(r_raw, w_east, per_day=True),
        "cpc_div_runoff_cw_mm_day": weighted_series(r_raw, w_cw, per_day=True),
        "cpc_div_precip_mm_day": weighted_series(p_raw, w_all, per_day=True),
        "cpc_div_t2m_C": weighted_series(t_raw, w_all, per_day=False),
        "cpc_div_et_mm_day": weighted_series(e_raw, w_all, per_day=True),
    }
    cols = ["ym", "year", "month"] + list(series.keys())
    with OUT_CSV.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for yr in range(1980, 2026):
            for mo in range(1, 13):
                vals = [series[k].get((yr, mo), np.nan) for k in series]
                w.writerow([f"{yr:04d}-{mo:02d}", yr, mo] + [f"{v:.5f}" if np.isfinite(v) else "" for v in vals])
    print(f"\nSaved {OUT_CSV} ({OUT_CSV.stat().st_size:,} bytes)")

    # QC against staged ERA5 & USGS
    era5 = load_csv_by_ym(ROOT / "data_staged" / "era5_tva_monthly_hydro_1980_2025.csv", ["soil_root", "ro_tot", "ssro"])
    usgs = load_csv_by_ym(ROOT / "data_staged" / "usgs_tva_expanded_monthly_1980_2024.csv", ["hcdn6_aw_mm_day", "all8_aw_mm_day"])
    yms = [(yr, mo) for yr in range(1980, 2025) for mo in range(1, 13) if (yr, mo) in era5 and (yr, mo) in usgs]
    print("\n=== QUICK QC CORRELATIONS (1980-2024 monthly) ===")
    print(f"  r(CPC GMSM soilw, CPC Div soilw) = {corr_pair([series['cpc_gmsm_soilw_mm'].get(ym, np.nan) for ym in yms], [series['cpc_div_soilw_mm'].get(ym, np.nan) for ym in yms]):+.4f}")
    print(f"  r(CPC GMSM soilw, ERA5 soil_root)= {corr_pair([series['cpc_gmsm_soilw_mm'].get(ym, np.nan) for ym in yms], [era5[ym]['soil_root'] for ym in yms]):+.4f}")
    print(f"  r(CPC Div runoff, ERA5 ro_tot)   = {corr_pair([series['cpc_div_runoff_mm_day'].get(ym, np.nan) for ym in yms], [era5[ym]['ro_tot'] for ym in yms]):+.4f}")
    print(f"  r(CPC Div runoff, USGS HCDN-6 Q) = {corr_pair([series['cpc_div_runoff_mm_day'].get(ym, np.nan) for ym in yms], [usgs[ym]['hcdn6_aw_mm_day'] for ym in yms]):+.4f}")

    # 1983-2007 vs 2009-2023 secular shift check (CRITICAL C2 DIAGNOSTIC!)
    print("\n=== 1983-2007 vs 2009-2023 SHIFT CHECK (CRITICAL C2 DIAGNOSTIC!) ===")
    for name, fn in [
        ("SON CPC GMSM soilw (mm)", lambda y: np.mean([series["cpc_gmsm_soilw_mm"].get((y, m), np.nan) for m in (9, 10, 11)])),
        ("SON CPC Div soilw  (mm)", lambda y: np.mean([series["cpc_div_soilw_mm"].get((y, m), np.nan) for m in (9, 10, 11)])),
        ("SON ERA5 soil_root     ", lambda y: np.mean([era5[(y, m)]["soil_root"] for m in (9, 10, 11)])),
    ]:
        p1 = float(np.nanmean([fn(y) for y in range(1982, 2007)]))
        p2 = float(np.nanmean([fn(y) for y in range(2008, 2023)]))
        print(f"  {name}: {p1:8.4f} -> {p2:8.4f} (diff={p2-p1:+.4f}, {(p2-p1)/p1*100:+.2f}%)")

    for name, fn in [
        ("DJF CPC Div runoff (mm/d)", lambda y: np.mean([series["cpc_div_runoff_mm_day"].get((y-1, 12), np.nan), series["cpc_div_runoff_mm_day"].get((y, 1), np.nan), series["cpc_div_runoff_mm_day"].get((y, 2), np.nan)])),
        ("DJF ERA5 ro_tot    (mm/d)", lambda y: np.mean([era5[(y-1, 12)]["ro_tot"], era5[(y, 1)]["ro_tot"], era5[(y, 2)]["ro_tot"]])),
        ("DJF ERA5 ssro      (mm/d)", lambda y: np.mean([era5[(y-1, 12)]["ssro"], era5[(y, 1)]["ssro"], era5[(y, 2)]["ssro"]])),
        ("DJF USGS HCDN-6 Q  (mm/d)", lambda y: np.mean([usgs[(y-1, 12)]["hcdn6_aw_mm_day"], usgs[(y, 1)]["hcdn6_aw_mm_day"], usgs[(y, 2)]["hcdn6_aw_mm_day"]])),
    ]:
        p1 = float(np.nanmean([fn(y) for y in range(1983, 2008)]))
        p2 = float(np.nanmean([fn(y) for y in range(2009, 2024)]))
        print(f"  {name}: {p1:8.4f} -> {p2:8.4f} (diff={p2-p1:+.4f}, {(p2-p1)/p1*100:+.2f}%)")


if __name__ == "__main__":
    main()
