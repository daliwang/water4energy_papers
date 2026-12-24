#!/usr/bin/env python3
"""Fast IRI Data Library fetcher for operational multi-model NOAA NMME hindcasts & forecasts.

Uses server-side Ingrid `S/12/STEP` month filtering (~12x faster, zero server timeouts)
plus local caching in /tmp/nmme_v3_cache/ for instant resumability.

100% public, published, public operational operational datasets (Kirtman et al. 2014; Becker et al. 2020):
- COLA-CCSM4      (1982-2024, M=10, L=12): prec, tref, nino34, gulf_sst, runoff, soilw
- COLA-CESM1      (1982-2024, M=10, L=12): prec, tref, nino34, gulf_sst, runoff, soilw
- NCEP-CFSv2      (1982-2010 HC + 2011-2024 FC, M=24, L=10): prec, tref, nino34, gulf_sst
- CanSIPS-IC3     (1982-2021 HC + 2022-2024 FC, M=20, L=12): prec, tref, nino34, gulf_sst
- NASA-GEOSS2S    (1982-2016 HC M=4 + 2017-2024 FC M=10, L=9): prec, tref, nino34, gulf_sst, runoff
- GFDL-FLOR-A06   (1982-2020, M=12, L=12): prec, tref, nino34, gulf_sst
- GFDL-SPEAR      (1991-2020 HC M=15 + 2021-2024 FC M=30, L=12): prec, tref, nino34, gulf_sst

Issue months retained: Feb (2), May (5), Aug (8), Oct (10), Nov (11).
Writes:
- data_staged/nmme_tva_multimodel_members_1982_2024.csv.gz
- data_staged/nmme_tva_multimodel_ensmean_1982_2024.csv
"""
from __future__ import annotations

import concurrent.futures as cf
import csv
import gzip
import hashlib
import pathlib
import subprocess
import time
from collections import defaultdict
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT_MEM = ROOT / "data_staged" / "nmme_tva_multimodel_members_1982_2024.csv.gz"
OUT_ENS = ROOT / "data_staged" / "nmme_tva_multimodel_ensmean_1982_2024.csv"
CACHE_DIR = pathlib.Path("/tmp/nmme_v3_cache")
CACHE_DIR.mkdir(parents=True, exist_ok=True)

INIT_MONTHS = [(2, "Feb"), (5, "May"), (8, "Aug"), (10, "Oct"), (11, "Nov")]
VARS_ORDER = ["prec", "tref", "nino34", "gulf_sst", "runoff", "soilw"]

REGIONS = {
    "tva":  (34.0, 38.0, 270.0, 279.0),
    "n34":  (-5.0,  5.0, 190.0, 240.0),
    "gulf": (20.0, 30.0, 263.0, 279.0),
}

# (model_key, phase_tag, iri_base_path, (yr_start, mo_start), (yr_end, mo_end), variables_spec)
MODEL_SPECS = [
    (
        "COLA-CCSM4", "CONT", "COLA-RSMAS-CCSM4/.MONTHLY",
        (1982, 1), (2024, 12),
        [("prec", "prec", "tva"), ("tref", "tref", "tva"),
         ("nino34", "sst", "n34"), ("gulf_sst", "sst", "gulf"),
         ("runoff", "runoff", "tva"), ("soilw", "soilw", "tva")],
    ),
    (
        "COLA-CESM1", "CONT", "COLA-RSMAS-CESM1/.MONTHLY",
        (1982, 1), (2024, 12),
        [("prec", "prec", "tva"), ("tref", "tref", "tva"),
         ("nino34", "sst", "n34"), ("gulf_sst", "sst", "gulf"),
         ("runoff", "runoff", "tva"), ("soilw", "soilw", "tva")],
    ),
    (
        "NCEP-CFSv2", "HC", "NCEP-CFSv2/.HINDCAST/.MONTHLY",
        (1982, 1), (2010, 12),
        [("prec", "prec", "tva"), ("tref", "tref", "tva"),
         ("nino34", "sst", "n34"), ("gulf_sst", "sst", "gulf")],
    ),
    (
        "NCEP-CFSv2", "FC", "NCEP-CFSv2/.FORECAST/.PENTAD_SAMPLES/.MONTHLY",
        (2011, 4), (2024, 12),
        [("prec", "prec", "tva"), ("tref", "tref", "tva"),
         ("nino34", "sst", "n34"), ("gulf_sst", "sst", "gulf")],
    ),
    (
        "CanSIPS-IC3", "HC", "CanSIPS-IC3/.HINDCAST/.MONTHLY",
        (1982, 1), (2021, 11),
        [("prec", "prec", "tva"), ("tref", "tref", "tva"),
         ("nino34", "sst", "n34"), ("gulf_sst", "sst", "gulf")],
    ),
    (
        "CanSIPS-IC3", "FC", "CanSIPS-IC3/.FORECAST/.MONTHLY",
        (2021, 12), (2024, 6),
        [("prec", "prec", "tva"), ("tref", "tref", "tva"),
         ("nino34", "sst", "n34"), ("gulf_sst", "sst", "gulf")],
    ),
    (
        "NASA-GEOSS2S", "HC", "NASA-GEOSS2S/.HINDCAST/.MONTHLY",
        (1982, 1), (2017, 1),
        [("prec", "prec", "tva"), ("tref", "tref", "tva"),
         ("nino34", "sst", "n34"), ("gulf_sst", "sst", "gulf"),
         ("runoff", "runoff", "tva")],
    ),
    (
        "NASA-GEOSS2S", "FC", "NASA-GEOSS2S/.FORECAST/.MONTHLY",
        (2017, 2), (2024, 12),
        [("prec", "prec", "tva"), ("tref", "tref", "tva"),
         ("nino34", "sst", "n34"), ("gulf_sst", "sst", "gulf"),
         ("runoff", "runoff", "tva")],
    ),
    (
        "GFDL-FLOR-A06", "CONT", "GFDL-CM2p5-FLOR-A06/.MONTHLY",
        (1982, 1), (2020, 12),
        [("prec", "prec", "tva"), ("tref", "tref", "tva"),
         ("nino34", "sst", "n34"), ("gulf_sst", "sst", "gulf")],
    ),
    (
        "GFDL-SPEAR", "HC", "GFDL-SPEAR/.HINDCAST/.MONTHLY",
        (1991, 1), (2020, 12),
        [("prec", "prec", "tva"), ("tref", "tref", "tva"),
         ("nino34", "sst", "n34"), ("gulf_sst", "sst", "gulf")],
    ),
    (
        "GFDL-SPEAR", "FC", "GFDL-SPEAR/.FORECAST/.MONTHLY",
        (2021, 1), (2024, 12),
        [("prec", "prec", "tva"), ("tref", "tref", "tva"),
         ("nino34", "sst", "n34"), ("gulf_sst", "sst", "gulf")],
    ),
]


def valid_years_for_month(mo: int, ym0: tuple[int, int], ym1: tuple[int, int]) -> tuple[int, int] | None:
    y0 = ym0[0] if mo >= ym0[1] else ym0[0] + 1
    y1 = ym1[0] if mo <= ym1[1] else ym1[0] - 1
    if y0 > y1:
        return None
    return y0, y1


def fetch_one(task: tuple) -> tuple[str, str, str, str, list[tuple]]:
    model_key, phase_tag, iri_base, out_col, iri_var, reg_key, mo_num, mo_str, y0, y1 = task
    lat_s, lat_n, lon_w, lon_e = REGIONS[reg_key]
    url = (
        f"https://iridl.ldeo.columbia.edu/SOURCES/.Models/.NMME/.{iri_base}/.{iri_var}/"
        f"S/({mo_str}%20{y0})/({mo_str}%20{y1})/RANGE/S/12/STEP/"
        f"Y/({lat_s})/({lat_n})/RANGEEDGES/"
        f"X/({lon_w})/({lon_e})/RANGEEDGES/"
        "%5BX/Y%5Daverage/gridtable.tsv"
    )
    h = hashlib.md5(url.encode()).hexdigest()[:12]
    cpath = CACHE_DIR / f"{model_key}_{phase_tag}_{out_col}_{mo_str}_{y0}_{y1}_{h}.tsv"

    if cpath.exists() and cpath.stat().st_size > 20:
        txt = cpath.read_text()
    else:
        last_err = None
        for attempt in range(4):
            try:
                txt = subprocess.check_output(
                    ["curl", "-4sS", "--fail", "--max-time", "75", url],
                    text=True,
                )
                if len(txt.splitlines()) >= 3:
                    cpath.write_text(txt)
                    break
                raise RuntimeError("Empty TSV returned")
            except Exception as exc:
                last_err = exc
                time.sleep(2 * (attempt + 1))
        else:
            raise RuntimeError(f"Failed {model_key} {phase_tag} {out_col} {mo_str} {y0}..{y1}: {last_err}")

    lines = txt.splitlines()
    if len(lines) < 3:
        return model_key, phase_tag, out_col, "", []
    header = [h.strip() for h in lines[0].split("\t")]
    units_line = lines[1].split("\t")
    col_idx = {h: i for i, h in enumerate(header)}
    i_m = col_idx["M"]
    i_l = col_idx["L"]
    i_s = col_idx["S"]
    i_v = len(header) - 1
    unit_str = units_line[i_v].strip() if i_v < len(units_line) else ""

    rows = []
    for line in lines[2:]:
        parts = line.split("\t")
        if len(parts) <= i_v:
            continue
        v_str = parts[i_v].strip()
        if not v_str or v_str.lower() in ("nan", "missing", "none"):
            continue
        try:
            s_val = int(round(float(parts[i_s])))
            init_year = 1960 + s_val // 12
            init_month = 1 + (s_val % 12)
            if init_month != mo_num:
                continue
            lead_idx = int(round(float(parts[i_l]) - 0.5))
            member = int(round(float(parts[i_m])))
            val = float(v_str)
            if not np.isfinite(val) or abs(val) > 1e12:
                continue
            rows.append((init_year, init_month, lead_idx, member, val))
        except ValueError:
            continue
    return model_key, phase_tag, out_col, unit_str, rows


def normalize_unit_val(col: str, unit_str: str, med: float) -> tuple[float, float]:
    u = unit_str.lower()
    if col in ("tref", "nino34", "gulf_sst"):
        if "kelvin" in u or u == "k" or med > 150.0:
            return 1.0, -273.15
        return 1.0, 0.0
    if col in ("prec", "runoff"):
        if "mm/s" in u or "kg m-2 s-1" in u or "kg/m2/s" in u or abs(med) < 0.05:
            return 86400.0, 0.0
        return 1.0, 0.0
    return 1.0, 0.0


def main() -> None:
    t0 = time.time()
    tasks = []
    for model_key, phase_tag, iri_base, ym0, ym1, vars_spec in MODEL_SPECS:
        for out_col, iri_var, reg_key in vars_spec:
            for mo_num, mo_str in INIT_MONTHS:
                yr_rng = valid_years_for_month(mo_num, ym0, ym1)
                if yr_rng is None:
                    continue
                y0, y1 = yr_rng
                tasks.append((model_key, phase_tag, iri_base, out_col, iri_var, reg_key, mo_num, mo_str, y0, y1))

    print(f"Launching {len(tasks)} S/12/STEP IRI DL requests across 4 polite workers...", flush=True)
    unit_log: dict[tuple[str, str], set[str]] = defaultdict(set)
    col_data: dict[tuple[str, str], dict[tuple[int, int, int, int], tuple[int, float]]] = defaultdict(dict)

    done = 0
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(fetch_one, t) for t in tasks]
        for fut in cf.as_completed(futs):
            model_key, phase_tag, out_col, unit_str, rows = fut.result()
            done += 1
            unit_log[(model_key, out_col)].add(unit_str)
            rank = 2 if phase_tag == "FC" else 1
            d = col_data[(model_key, out_col)]
            for iy, im, lidx, mem, val in rows:
                k = (iy, im, lidx, mem)
                if k not in d or rank >= d[k][0]:
                    d[k] = (rank, val)
            if done % 20 == 0 or done == len(tasks):
                print(f"  Completed {done}/{len(tasks)} ({time.time()-t0:.1f}s)", flush=True)

    print("\n=== UNIT AUDIT & NORMALIZATION ===")
    master: dict[tuple[str, int, int, int, int], dict[str, float]] = defaultdict(dict)
    for (m, col), d in sorted(col_data.items()):
        vals = np.array([v for _, v in d.values()], dtype=float)
        ustr = ", ".join(sorted(unit_log[(m, col)]))
        raw_med = float(np.nanmedian(vals))
        scale, offset = normalize_unit_val(col, ustr, raw_med)
        norm_med = raw_med * scale + offset
        print(f"  {m:14s} {col:9s} | unit={ustr:18s} | raw_med={raw_med:10.5g} -> norm_med={norm_med:8.3f} | n={len(d):6d}")
        for (iy, im, lidx, mem), (_, v) in d.items():
            master[(m, iy, im, lidx, mem)][col] = v * scale + offset

    ens_bucket: dict[tuple[str, int, int, int], dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    ens_mems: dict[tuple[str, int, int, int], set[int]] = defaultdict(set)

    mem_header = [
        "model", "init_year", "init_month", "lead_idx", "target_year", "target_month",
        "member", *VARS_ORDER,
    ]
    n_mem_rows = 0
    with gzip.open(OUT_MEM, "wt", newline="") as gf:
        w = csv.writer(gf)
        w.writerow(mem_header)
        for key in sorted(master.keys()):
            m, iy, im, lidx, mem = key
            tot_m = (iy * 12 + (im - 1)) + lidx
            ty, tm = tot_m // 12, 1 + (tot_m % 12)
            row_d = master[key]
            w.writerow([m, iy, im, lidx, ty, tm, mem] + [
                f"{row_d[c]:.5f}" if c in row_d and np.isfinite(row_d[c]) else "" for c in VARS_ORDER
            ])
            n_mem_rows += 1
            ek = (m, iy, im, lidx)
            ens_mems[ek].add(mem)
            for c, v in row_d.items():
                if np.isfinite(v):
                    ens_bucket[ek][c].append(v)

    print(f"\nSaved member table: {OUT_MEM} ({n_mem_rows:,} rows, {OUT_MEM.stat().st_size:,} bytes)")

    ens_header = [
        "model", "init_year", "init_month", "lead_idx", "target_year", "target_month", "n_members",
    ]
    for c in VARS_ORDER:
        ens_header.extend([f"{c}_mean", f"{c}_std"])

    cfs_djf: dict[int, list[float]] = defaultdict(list)
    cfs_mam: dict[int, list[float]] = defaultdict(list)

    with OUT_ENS.open("w", newline="") as ef:
        w = csv.writer(ef)
        w.writerow(ens_header)
        for ek in sorted(ens_bucket.keys()):
            m, iy, im, lidx = ek
            tot_m = (iy * 12 + (im - 1)) + lidx
            ty, tm = tot_m // 12, 1 + (tot_m % 12)
            row = [m, iy, im, lidx, ty, tm, len(ens_mems[ek])]
            for c in VARS_ORDER:
                arr = ens_bucket[ek].get(c, [])
                if arr:
                    mu = float(np.mean(arr))
                    sd = float(np.std(arr, ddof=1)) if len(arr) > 1 else 0.0
                    row.extend([f"{mu:.5f}", f"{sd:.5f}"])
                    if m == "NCEP-CFSv2" and im == 10 and c == "prec":
                        if lidx in (2, 3, 4):
                            cfs_djf[iy].append(mu)
                        elif lidx in (5, 6, 7):
                            cfs_mam[iy].append(mu)
                else:
                    row.extend(["", ""])
            w.writerow(row)

    print(f"Saved ensmean table: {OUT_ENS} ({len(ens_bucket):,} rows, {OUT_ENS.stat().st_size:,} bytes)")

    old_djf, new_djf, old_mam, new_mam = [], [], [], []
    cfsv2_ref_path = ROOT / "data_staged" / "cfsv2_oct_tva_1982_2022.csv"
    if not cfsv2_ref_path.exists():
        return
    with cfsv2_ref_path.open() as f:
        for r in csv.DictReader(f):
            iy = int(r["init_year"])
            if len(cfs_djf[iy]) == 3 and len(cfs_mam[iy]) == 3:
                old_djf.append(float(r["djf_raw_mm_day"]))
                new_djf.append(float(np.mean(cfs_djf[iy])))
                old_mam.append(float(r["mam_raw_mm_day"]))
                new_mam.append(float(np.mean(cfs_mam[iy])))
    old_djf, new_djf = np.array(old_djf), np.array(new_djf)
    old_mam, new_mam = np.array(old_mam), np.array(new_mam)
    print("\n=== CROSS-CHECK NCEP-CFSv2 Oct-1 vs STAGED cfsv2_oct_tva_1982_2022.csv ===")
    print(f"  N={len(old_djf)} | r(DJF)={np.corrcoef(old_djf, new_djf)[0,1]:+.5f} (MAE={np.mean(np.abs(old_djf-new_djf)):.4f} mm/d)")
    print(f"  N={len(old_mam)} | r(MAM)={np.corrcoef(old_mam, new_mam)[0,1]:+.5f} (MAE={np.mean(np.abs(old_mam-new_mam)):.4f} mm/d)")
    print(f"Total elapsed: {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
