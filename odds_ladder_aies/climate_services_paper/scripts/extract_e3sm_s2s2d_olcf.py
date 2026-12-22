#!/usr/bin/env python3
"""
Lux-native (torch-gfx950, zero pandas/netCDF4 required!) OLCF extraction script for the
*Climate Services* seasonal-to-annual paper.

Compliant with HEADWATER/AGENTS.md Rule 7:
  - Uses pure numpy + stdlib csv + headwater.nc_reader.NetCDFReader (with hw_h5 on
    PYTHONPATH) to read E3SMv3 CDF-5 / HDF5 files cleanly on Lux `torch-gfx950`.
  - Handles BOTH 2D regular (time, lat, lon) and 1D unstructured (time, ncol) ELM grids
    automatically (matching HEADWATER wave3 jobC_e3sm_spatial_cube.py).
  - Falls back to netCDF4 if run outside Lux where NetCDFReader isn't present.
  - Auto-sizes ProcessPoolExecutor workers from SLURM_CPUS_ON_NODE (16 CPUs auto-granted
    per 1 Lux GPU slice; never pass -c/--cpus-per-task).

Extracts two compact (< 2 MB total) CSVs for local Mac verification:
  1. E3SMv3 S2S2D 24-month initialized hindcasts (/lustre/orion/lrn105/proj-shared/shix/S2S2D):
     ALL complete 1980-2018 May/Nov cases x ALL 10 ensemble members (EN00-EN09) x 24 months:
       - ELM land history (elm.h0): TSA (C), RAIN+SNOW (mm/day), QRUNOFF, QOVER (surface),
         QDRAI (subsurface), SOILWATER_10CM (mm), root-zone H2OSOI (m3/m3), TWS (mm).
       - Paired EAM atm history (eam.h0): internal Niño 3.4 SST (nino34_C) & Gulf SST (gulf_C)
         for verifying E3SM internal ENSO-TVA teleconnection fidelity.
  2. ERA5 TVA monthly hydroclimate table (1980-2025) from HEADWATER's verified Wave-7
     gap-free cube (`era5_fm_v2_1980_2025_cube.npz`): T2m_C, tp_mm_day, sro_mm_day,
     ssro_mm_day, ro_tot_mm_day, swvl1, sw23_tva, sw4_tva, soil_root, snow_swe_mm,
     nino34_C, gulf_sst_C, pdo_np, tcwv_gulf.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import re
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np

# Auto-wire HEADWATER + hw_h5 on OLCF Lux if present
for _p in (
    os.environ.get("HEADWATER_REPO_ROOT", ""),
    "/lustre/orion/geo172/proj-shared/water4energy/HEADWATER",
    "/lustre/orion/geo172/proj-shared/water4energy/lux-python/hw_h5",
):
    if _p and Path(_p).is_dir() and _p not in sys.path:
        sys.path.insert(0, _p)

# Tennessee Valley bounding box (matches ERA5/Daymet/CFSv2 seasonal benchmark)
LAT_S, LAT_N = 34.0, 37.8
LON_W, LON_E = -90.5, -81.0

CASE_RE = re.compile(r"(\d{4})(\d{2})(\d{2})00$")
ELM_H0_RE = re.compile(r"\.elm\.h0\.(\d{4})-(\d{2})\.nc$")
EAM_H0_RE = re.compile(r"\.eam\.h0\.(\d{4})-(\d{2})\.nc$")
MEMBER_RE = re.compile(r"(EN\d{2})")

ELM_SCALAR_VARS = [
    "TSA",             # K -> C
    "RAIN",            # mm/s -> mm/day
    "SNOW",            # mm/s -> mm/day
    "QRUNOFF",         # mm/s -> mm/day
    "QOVER",           # mm/s -> mm/day (surface storm runoff)
    "QDRAI",           # mm/s -> mm/day (subsurface drainage)
    "SOILWATER_10CM",  # kg/m^2 (= mm)
    "TWS",             # mm
]


class _UnifiedNC:
    """Thin adapter preferring headwater.nc_reader.NetCDFReader (Lux native), else netCDF4."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._mode = ""
        self._ds: Any = None

    def __enter__(self) -> "_UnifiedNC":
        try:
            from headwater.nc_reader import NetCDFReader

            self._ds = NetCDFReader(self.path)
            self._mode = "hw"
        except Exception:
            from netCDF4 import Dataset

            self._ds = Dataset(str(self.path), "r")
            self._mode = "nc4"
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._ds is not None:
            self._ds.close()

    def has(self, name: str) -> bool:
        if self._mode == "hw":
            return bool(self._ds.has(name))
        return name in self._ds.variables

    def shape(self, name: str) -> tuple[int, ...]:
        if self._mode == "hw":
            return tuple(self._ds.shape(name))
        return tuple(self._ds.variables[name].shape)

    def read_var(self, name: str, take_first_time: bool = False) -> np.ndarray:
        if self._mode == "hw":
            arr = self._ds.read(name, rec_index=0) if take_first_time else self._ds.read(name)
            return np.asarray(arr, dtype=np.float64)
        v = self._ds.variables[name]
        arr = v[0] if take_first_time else v[:]
        if np.ma.isMaskedArray(arr):
            arr = np.ma.filled(arr, np.nan)
        return np.asarray(arr, dtype=np.float64)


def _lon_360(lon: np.ndarray) -> np.ndarray:
    return np.mod(lon, 360.0)


def _in_tva_lon(lon360: np.ndarray) -> np.ndarray:
    return (lon360 >= (LON_W % 360.0)) & (lon360 <= (LON_E % 360.0))


def _weighted_mean(vals: np.ndarray, weights: np.ndarray) -> float:
    valid = np.isfinite(vals) & (np.abs(vals) < 1e20) & np.isfinite(weights) & (weights > 0.0)
    if not np.any(valid):
        return float("nan")
    wsum = float(np.sum(weights[valid]))
    return float(np.sum(vals[valid] * weights[valid]) / wsum) if wsum > 0.0 else float("nan")


def _build_elm_tva_selector(ds: _UnifiedNC, probe_var: str) -> dict[str, Any]:
    """Support both 2D (time, lat, lon) and 1D unstructured (time, ncol) ELM grids."""
    lat = ds.read_var("lat")
    lon360 = _lon_360(ds.read_var("lon"))
    vshape = ds.shape(probe_var)
    is_2d = len(vshape) == 3  # (time, lat, lon) vs (time, ncol)

    if is_2d:
        lat_idx = np.where((lat >= LAT_S) & (lat <= LAT_N))[0]
        lon_idx = np.where(_in_tva_lon(lon360))[0]
        if ds.has("area"):
            a = ds.read_var("area")[np.ix_(lat_idx, lon_idx)]
            a = np.where(np.isfinite(a) & (np.abs(a) < 1e20) & (a > 0.0), a, 0.0)
        else:
            a = np.cos(np.deg2rad(lat[lat_idx]))[:, None] * np.ones((lat_idx.size, lon_idx.size))
        if ds.has("landfrac"):
            lf = ds.read_var("landfrac")[np.ix_(lat_idx, lon_idx)]
            lf = np.where(np.isfinite(lf) & (np.abs(lf) < 1e20), np.clip(lf, 0.0, 1.0), 0.0)
            a = a * lf
        return {"is_2d": True, "lat_idx": lat_idx, "lon_idx": lon_idx, "weights": a}

    # Unstructured 1D (ncol)
    idx = np.where((lat >= LAT_S) & (lat <= LAT_N) & _in_tva_lon(lon360))[0]
    if ds.has("area"):
        a = ds.read_var("area")[idx]
        a = np.where(np.isfinite(a) & (np.abs(a) < 1e20) & (a > 0.0), a, 0.0)
    else:
        a = np.cos(np.deg2rad(lat[idx]))
    if ds.has("landfrac"):
        lf = ds.read_var("landfrac")[idx]
        lf = np.where(np.isfinite(lf) & (np.abs(lf) < 1e20), np.clip(lf, 0.0, 1.0), 0.0)
        a = a * lf
    return {"is_2d": False, "idx": idx, "weights": a}


def _extract_elm_val(ds: _UnifiedNC, vname: str, sel: dict[str, Any]) -> float:
    if not ds.has(vname):
        return float("nan")
    arr = ds.read_var(vname, take_first_time=True)
    if sel["is_2d"]:
        sub = arr[np.ix_(sel["lat_idx"], sel["lon_idx"])]
    else:
        sub = arr[sel["idx"]]
    return _weighted_mean(sub, sel["weights"])


def _extract_elm_root_soil(ds: _UnifiedNC, sel: dict[str, Any]) -> float:
    if not ds.has("H2OSOI"):
        return float("nan")
    h2o = ds.read_var("H2OSOI", take_first_time=True)  # (levsoi, lat, lon) or (levsoi, ncol)
    h2o = np.where(np.abs(h2o) < 1e20, h2o, np.nan)
    if h2o.ndim >= 2 and h2o.shape[0] >= 6:
        root = np.nanmean(h2o[2:6], axis=0)
    else:
        root = np.nanmean(h2o, axis=0)
    sub = root[np.ix_(sel["lat_idx"], sel["lon_idx"])] if sel["is_2d"] else root[sel["idx"]]
    return _weighted_mean(sub, sel["weights"])


def _build_eam_sst_selector(ds: _UnifiedNC) -> dict[str, Any]:
    lat = ds.read_var("lat")
    lon360 = _lon_360(ds.read_var("lon"))
    area = ds.read_var("area") if ds.has("area") else np.cos(np.deg2rad(lat))
    area = np.where(np.isfinite(area) & (np.abs(area) < 1e20) & (area > 0.0), area, 0.0)
    n34_idx = np.where((lat >= -5.0) & (lat <= 5.0) & (lon360 >= 190.0) & (lon360 <= 240.0))[0]
    gulf_idx = np.where((lat >= 18.0) & (lat <= 30.0) & (lon360 >= 262.0) & (lon360 <= 280.0))[0]
    return {
        "n34_idx": n34_idx,
        "n34_w": area[n34_idx],
        "gulf_idx": gulf_idx,
        "gulf_w": area[gulf_idx],
    }


def _find_member_files(case_dir: Path) -> list[tuple[str, int, int, Path, Path | None]]:
    """Locate all valid monthly elm.h0 (and paired eam.h0) files for all members in one case."""
    found: list[tuple[str, int, int, Path, Path | None]] = []
    member_dirs = sorted([d for d in case_dir.iterdir() if d.is_dir() and MEMBER_RE.search(d.name)])
    search_roots = member_dirs if member_dirs else [case_dir]

    for root in search_roots:
        m_mem = MEMBER_RE.search(root.name)
        default_mem = m_mem.group(1) if m_mem else "EN00"

        lnd_cands = [root / "archive" / "lnd" / "hist", root / "run", root / "lnd" / "hist", root]
        lnd_dir = next((c for c in lnd_cands if c.is_dir() and any(c.glob("*.elm.h0.????-??.nc"))), None)
        lnd_files = sorted(lnd_dir.glob("*.elm.h0.????-??.nc")) if lnd_dir else sorted(root.rglob("*.elm.h0.????-??.nc"))

        atm_cands = [root / "archive" / "atm" / "hist", root / "run", root / "atm" / "hist"]
        atm_dir = next((c for c in atm_cands if c.is_dir() and any(c.glob("*.eam.h0.????-??.nc"))), None)
        atm_by_ym: dict[tuple[str, int, int], Path] = {}
        if atm_dir is not None:
            for afp in sorted(atm_dir.glob("*.eam.h0.????-??.nc")):
                am = EAM_H0_RE.search(afp.name)
                if not am:
                    continue
                fm = MEMBER_RE.search(afp.name)
                amid = fm.group(1) if fm else default_mem
                atm_by_ym[(amid, int(am.group(1)), int(am.group(2)))] = afp

        for fp in lnd_files:
            mm = ELM_H0_RE.search(fp.name)
            if not mm:
                continue  # strictly skips stray files like 1992-09.nc.512Gxw
            vy, vm = int(mm.group(1)), int(mm.group(2))
            fm = MEMBER_RE.search(fp.name)
            mem_id = fm.group(1) if fm else default_mem
            found.append((mem_id, vy, vm, fp, atm_by_ym.get((mem_id, vy, vm))))
    return found


def _fmt(v: float, nd: int = 5) -> str:
    return f"{v:.{nd}f}" if np.isfinite(v) else ""


def _process_one_case(case_dir_str: str) -> tuple[str, list[dict[str, Any]], str]:
    case_dir = Path(case_dir_str)
    m_case = CASE_RE.search(case_dir.name)
    if not m_case:
        return case_dir.name, [], "skipped_name_mismatch"
    iy, im, iday = int(m_case.group(1)), int(m_case.group(2)), int(m_case.group(3))
    init_date = f"{iy:04d}-{im:02d}-{iday:02d}"

    files = _find_member_files(case_dir)
    if not files:
        return case_dir.name, [], "empty_or_incomplete"

    rows: list[dict[str, Any]] = []
    elm_sel: dict[str, Any] | None = None
    eam_sel: dict[str, Any] | None = None

    for mem_id, vy, vm, lnd_fp, atm_fp in files:
        lead_month = (vy - iy) * 12 + (vm - im) + 1
        if lead_month < 1 or lead_month > 24:
            continue
        try:
            with _UnifiedNC(lnd_fp) as ds:
                if elm_sel is None:
                    probe = next((v for v in ("QRUNOFF", "TSA", "RAIN") if ds.has(v)), None)
                    if probe is None:
                        raise KeyError(f"None of QRUNOFF/TSA/RAIN in {lnd_fp.name}")
                    elm_sel = _build_elm_tva_selector(ds, probe)
                vals = {vname: _extract_elm_val(ds, vname, elm_sel) for vname in ELM_SCALAR_VARS}
                sw_root = _extract_elm_root_soil(ds, elm_sel)

            n34_c = float("nan")
            gulf_c = float("nan")
            if atm_fp is not None:
                try:
                    with _UnifiedNC(atm_fp) as fa:
                        if eam_sel is None:
                            eam_sel = _build_eam_sst_selector(fa)
                        ts_var = "TS" if fa.has("TS") else ("TREFHT" if fa.has("TREFHT") else None)
                        if ts_var is not None:
                            ts = fa.read_var(ts_var, take_first_time=True)
                            if ts.ndim == 1:
                                n34_c = _weighted_mean(ts[eam_sel["n34_idx"]], eam_sel["n34_w"]) - 273.15
                                gulf_c = _weighted_mean(ts[eam_sel["gulf_idx"]], eam_sel["gulf_w"]) - 273.15
                except Exception:
                    pass
        except Exception as exc:
            rows.append(
                {
                    "init_date": init_date, "init_year": iy, "init_month": im,
                    "member": mem_id, "lead_month": lead_month, "valid_ym": f"{vy:04d}-{vm:02d}",
                    "t2m_C": "", "tp_mm_day": "", "qrunoff_mm_day": "", "qover_mm_day": "",
                    "qdrai_mm_day": "", "sw10_mm": "", "sw_root_m3m3": "", "tws_mm": "",
                    "nino34_C": "", "gulf_C": "",
                    "status": f"read_error:{type(exc).__name__}",
                }
            )
            continue

        t2m_c = vals["TSA"] - 273.15 if np.isfinite(vals["TSA"]) else float("nan")
        rain = vals["RAIN"] * 86400.0 if np.isfinite(vals["RAIN"]) else float("nan")
        snow = vals["SNOW"] * 86400.0 if np.isfinite(vals["SNOW"]) else 0.0
        tp = rain + snow if np.isfinite(rain) else float("nan")
        qrunoff = vals["QRUNOFF"] * 86400.0 if np.isfinite(vals["QRUNOFF"]) else float("nan")
        qover = vals["QOVER"] * 86400.0 if np.isfinite(vals["QOVER"]) else float("nan")
        qdrai = vals["QDRAI"] * 86400.0 if np.isfinite(vals["QDRAI"]) else float("nan")

        rows.append(
            {
                "init_date": init_date,
                "init_year": iy,
                "init_month": im,
                "member": mem_id,
                "lead_month": lead_month,
                "valid_ym": f"{vy:04d}-{vm:02d}",
                "t2m_C": _fmt(t2m_c, 5),
                "tp_mm_day": _fmt(tp, 5),
                "qrunoff_mm_day": _fmt(qrunoff, 5),
                "qover_mm_day": _fmt(qover, 5),
                "qdrai_mm_day": _fmt(qdrai, 5),
                "sw10_mm": _fmt(vals["SOILWATER_10CM"], 4),
                "sw_root_m3m3": _fmt(sw_root, 5),
                "tws_mm": _fmt(vals["TWS"], 4),
                "nino34_C": _fmt(n34_c, 4),
                "gulf_C": _fmt(gulf_c, 4),
                "status": "ok",
            }
        )

    members_found = sorted({r["member"] for r in rows if r["status"] == "ok"})
    grid_tag = "2D" if (elm_sel and elm_sel["is_2d"]) else "1D"
    return case_dir.name, rows, f"ok:{grid_tag}:{len(members_found)}_members_{len(rows)}_rows"


def extract_s2d(s2d_root: Path, out_csv: Path, workers: int) -> None:
    if not s2d_root.is_dir():
        raise FileNotFoundError(f"S2S2D root not found: {s2d_root}")
    case_dirs = sorted([d for d in s2d_root.iterdir() if d.is_dir() and CASE_RE.search(d.name)])
    print(f"Found {len(case_dirs)} S2S2D case dirs under {s2d_root} (workers={workers})", flush=True)

    t0 = time.perf_counter()
    all_rows: list[dict[str, Any]] = []
    skipped: list[tuple[str, str]] = []

    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_process_one_case, str(d)): d.name for d in case_dirs}
        for i, fut in enumerate(as_completed(futs), 1):
            cname, rows, msg = fut.result()
            if rows:
                all_rows.extend(rows)
            else:
                skipped.append((cname, msg))
            if i % 10 == 0 or i == len(case_dirs):
                print(f"  [{i:2d}/{len(case_dirs)}] {cname}: {msg} ({time.perf_counter()-t0:.1f}s)", flush=True)

    all_rows.sort(key=lambda r: (r["init_date"], r["member"], int(r["lead_month"])))
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "init_date", "init_year", "init_month", "member", "lead_month", "valid_ym",
        "t2m_C", "tp_mm_day", "qrunoff_mm_day", "qover_mm_day", "qdrai_mm_day",
        "sw10_mm", "sw_root_m3m3", "tws_mm", "nino34_C", "gulf_C", "status",
    ]
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(all_rows)

    n_ok = sum(1 for r in all_rows if r["status"] == "ok")
    print(
        f"\nDONE S2S2D: {n_ok}/{len(all_rows)} ok rows -> {out_csv} "
        f"({out_csv.stat().st_size / 1e6:.2f} MB) in {time.perf_counter()-t0:.1f}s",
        flush=True,
    )
    if skipped:
        print(f"Skipped/incomplete cases ({len(skipped)}):")
        for cname, msg in skipped:
            print(f"  - {cname}: {msg}")


def extract_era5_hydro_from_cube(cube_path: Path, out_csv: Path) -> None:
    """Extract monthly TVA hydroclimate means from HEADWATER's verified era5_fm_v2_1980_2025_cube.npz.

    Exact Wave-6C/Wave-7 schema (verified in step1a_v2_build_gapfree_era5_cube.py):
      - issues: (N,) ISO Saturdays, exact 7-day cadence (1980-04-05..2025-12-20)
      - tva_weights: (32, 40) land-masked cos-lat weights summing to 1.0 over TVA
      - target_y[:, 0, :, :, :] (horizon 'd1_7', days +1..+7, non-overlapping weekly blocks):
          ch 0 = T2m (K), ch 1 = Precip (mm/7d), ch 2 = sro (mm/7d), ch 3 = ssro (mm/7d)
      - core_reg_x: ch 9 = soil_root (m3/m3), ch 10 = snow_swe (mm)
      - extra_reg_x: ch 2 = swvl1 (m3/m3), ch 3 = swvl4 (m3/m3)
      - aux_b3_vals / aux_b3_names: oni, pdo_np, sw23_tva, sw4_tva, sd_se, msl_se, tcwv_gulf
      - slow_tokens / slow_token_names: [0]=nino34, [2]=gulf_sst, [3]=nwatl_sst, [7]=strat_u50_60n
    """
    with np.load(cube_path, allow_pickle=True) as z:
        keys = set(z.keys())
        required = {"issues", "tva_weights", "target_y", "target_horizon_mask", "core_reg_x", "extra_reg_x"}
        if not required.issubset(keys):
            raise KeyError(f"Unexpected ERA5 cube keys {sorted(keys)}; missing {sorted(required - keys)}")

        issues = [str(x) for x in z["issues"]]
        w_tva = np.asarray(z["tva_weights"], dtype=np.float64)
        w_tva = w_tva / float(np.sum(w_tva))

        hnames = [str(x) for x in z["horizon_names"]]
        tnames = [str(x) for x in z["target_names"]]
        cnames = [str(x) for x in z["core_reg_names"]]
        enames = [str(x) for x in z["extra_reg_names"]]
        hi_d17 = hnames.index("d1_7")
        hmask = np.asarray(z["target_horizon_mask"][:, hi_d17], dtype=bool)

        tgt = np.asarray(z["target_y"][:, hi_d17], dtype=np.float64)  # (N, 4, 32, 40)
        core_x = np.asarray(z["core_reg_x"], dtype=np.float64)
        extra_x = np.asarray(z["extra_reg_x"], dtype=np.float64)

        aux_names = [str(x) for x in z["aux_b3_names"]] if "aux_b3_names" in keys else []
        aux_vals = np.asarray(z["aux_b3_vals"], dtype=np.float64) if "aux_b3_vals" in keys else None
        slow_names = [str(x) for x in z["slow_token_names"]] if "slow_token_names" in keys else []
        slow_tok = np.asarray(z["slow_tokens"], dtype=np.float64) if "slow_tokens" in keys else None

    def _tva_mean_4d(arr3d: np.ndarray) -> np.ndarray:
        return np.tensordot(arr3d, w_tva, axes=([1, 2], [0, 1]))

    t2m_c = _tva_mean_4d(tgt[:, tnames.index("T2m")]) - 273.15
    tp_d = _tva_mean_4d(tgt[:, tnames.index("Precip")]) / 7.0
    sro_d = _tva_mean_4d(tgt[:, tnames.index("sro")]) / 7.0
    ssro_d = _tva_mean_4d(tgt[:, tnames.index("ssro")]) / 7.0
    rotot_d = sro_d + ssro_d

    soil_root = _tva_mean_4d(core_x[:, cnames.index("soil_root")])
    snow_swe = _tva_mean_4d(core_x[:, cnames.index("snow_swe")])
    swvl1 = _tva_mean_4d(extra_x[:, enames.index("swvl1")])
    swvl4 = _tva_mean_4d(extra_x[:, enames.index("swvl4")])

    weekly_cols: dict[str, np.ndarray] = {
        "t2m_C": t2m_c,
        "tp_mm_day": tp_d,
        "sro_mm_day": sro_d,
        "ssro_mm_day": ssro_d,
        "ro_tot_mm_day": rotot_d,
        "swvl1": swvl1,
        "soil_root": soil_root,
        "swvl4": swvl4,
        "snow_swe_mm": snow_swe,
    }
    if aux_vals is not None:
        for k in ("sw23_tva", "sw4_tva", "pdo_np", "tcwv_gulf"):
            if k in aux_names:
                weekly_cols[k] = aux_vals[:, aux_names.index(k)]
    if slow_tok is not None:
        for tok_name, col_name in (
            ("nino34", "nino34_C"),
            ("gulf_sst", "gulf_sst_C"),
            ("nwatl_sst", "nwatl_sst_C"),
            ("strat_u50_60n", "strat_u50_ms"),
        ):
            if tok_name in slow_names:
                arr = slow_tok[:, slow_names.index(tok_name), 0]
                if col_name.endswith("_C") and float(np.nanmean(arr)) > 100.0:
                    arr = arr - 273.15
                weekly_cols[col_name] = arr

    # Bucket each non-overlapping 7-day block (issue+1..issue+7) by its midpoint (issue+4 days)
    by_ym: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for i, iso in enumerate(issues):
        if not hmask[i]:
            continue
        mid = dt.date.fromisoformat(iso[:10]) + dt.timedelta(days=4)
        ym = f"{mid.year:04d}-{mid.month:02d}"
        for col, arr in weekly_cols.items():
            v = float(arr[i])
            if np.isfinite(v):
                by_ym[ym][col].append(v)

    col_order = list(weekly_cols.keys())
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["month", "n_weeks"] + col_order)
        for ym in sorted(by_ym):
            nw = len(by_ym[ym]["t2m_C"])
            row = [ym, nw] + [
                f"{float(np.mean(by_ym[ym][c])):.5f}" if by_ym[ym][c] else ""
                for c in col_order
            ]
            w.writerow(row)
    print(
        f"DONE ERA5 hydro: {len(by_ym)} months ({len(col_order)} vars) -> {out_csv} "
        f"({out_csv.stat().st_size / 1e3:.1f} KB)",
        flush=True,
    )


def main() -> int:
    default_workers = min(16, max(1, int(os.environ.get("SLURM_CPUS_ON_NODE", os.cpu_count() or 8))))
    p = argparse.ArgumentParser(description="Lux-native OLCF extractor for E3SM S2S2D & ERA5 TVA monthly tables")
    p.add_argument("--s2d-root", type=Path, default=Path("/lustre/orion/lrn105/proj-shared/shix/S2S2D"))
    p.add_argument("--out-csv", type=Path, default=Path("e3sm_s2s2d_tva_monthly_10mem.csv"))
    p.add_argument("--workers", type=int, default=default_workers)
    p.add_argument("--skip-s2d", action="store_true")
    p.add_argument("--era5-cube", type=Path, default=None)
    p.add_argument("--out-era5-csv", type=Path, default=Path("era5_tva_monthly_hydro_1980_2025.csv"))
    args = p.parse_args()

    if not args.skip_s2d:
        extract_s2d(args.s2d_root, args.out_csv, args.workers)
    if args.era5_cube is not None:
        extract_era5_hydro_from_cube(args.era5_cube, args.out_era5_csv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
