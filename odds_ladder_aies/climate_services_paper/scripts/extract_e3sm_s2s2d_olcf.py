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

    def read_var(self, name: str, take_first_time: bool = False, rec_index: int | None = None) -> np.ndarray:
        if take_first_time and rec_index is None:
            rec_index = 0
        if self._mode == "hw":
            arr = self._ds.read(name, rec_index=rec_index) if rec_index is not None else self._ds.read(name)
            return np.asarray(arr, dtype=np.float64)
        v = self._ds.variables[name]
        arr = v[rec_index] if rec_index is not None else v[:]
        if np.ma.isMaskedArray(arr):
            arr = np.ma.filled(arr, np.nan)
        return np.asarray(arr, dtype=np.float64)

    @property
    def classic_reader(self) -> Any | None:
        if self._mode == "hw" and not getattr(self._ds, "_is_h5", True):
            return self._ds
        return None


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
        return {
            "is_2d": True,
            "lat_idx": lat_idx,
            "lon_idx": lon_idx,
            "lo_lat": int(lat_idx[0]),
            "hi_lat": int(lat_idx[-1]) + 1,
            "rel_lat": lat_idx - int(lat_idx[0]),
            "nlat": len(lat),
            "nlon": len(lon360),
            "weights": a,
        }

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
    cr = ds.classic_reader
    if cr is not None and sel["is_2d"] and cr.vars[vname]["nc_type"] in _NC_FLOAT_DT:
        vmeta = cr.vars[vname]
        dt_str, isz = _NC_FLOAT_DT[vmeta["nc_type"]]
        nlon = int(sel["nlon"])
        lo_lat, hi_lat = int(sel["lo_lat"]), int(sel["hi_lat"])
        row_bytes = nlon * isz
        slab_bytes = (hi_lat - lo_lat) * row_bytes
        raw = os.pread(cr._fp.fileno(), slab_bytes, int(vmeta["begin"]) + lo_lat * row_bytes)
        slab = np.frombuffer(raw, dtype=dt_str).reshape(hi_lat - lo_lat, nlon)
        sub = slab[np.ix_(sel["rel_lat"], sel["lon_idx"])].astype(np.float64)
        return _weighted_mean(sub, sel["weights"])
    arr = ds.read_var(vname, take_first_time=True)
    if sel["is_2d"]:
        sub = arr[np.ix_(sel["lat_idx"], sel["lon_idx"])]
    else:
        sub = arr[sel["idx"]]
    return _weighted_mean(sub, sel["weights"])


def _extract_elm_root_soil(ds: _UnifiedNC, sel: dict[str, Any]) -> float:
    if not ds.has("H2OSOI"):
        return float("nan")
    cr = ds.classic_reader
    if cr is not None and sel["is_2d"] and cr.vars["H2OSOI"]["nc_type"] in _NC_FLOAT_DT:
        vmeta = cr.vars["H2OSOI"]
        dt_str, isz = _NC_FLOAT_DT[vmeta["nc_type"]]
        nlat, nlon = int(sel["nlat"]), int(sel["nlon"])
        lo_lat, hi_lat = int(sel["lo_lat"]), int(sel["hi_lat"])
        nlev = vmeta["shape"][1]
        lev_lo, lev_hi = (2, 6) if nlev >= 6 else (0, nlev)
        lev_bytes = nlat * nlon * isz
        row_bytes = nlon * isz
        slab_bytes = (hi_lat - lo_lat) * row_bytes
        start_off = int(vmeta["begin"]) + lev_lo * lev_bytes + lo_lat * row_bytes
        end_off = int(vmeta["begin"]) + (lev_hi - 1) * lev_bytes + lo_lat * row_bytes + slab_bytes
        buf = os.pread(cr._fp.fileno(), end_off - start_off, start_off)
        slabs = []
        for lev in range(lev_lo, lev_hi):
            rel = (lev - lev_lo) * lev_bytes
            slab = np.frombuffer(buf, dtype=dt_str, count=(hi_lat - lo_lat) * nlon, offset=rel).reshape(hi_lat - lo_lat, nlon)
            slabs.append(slab[np.ix_(sel["rel_lat"], sel["lon_idx"])].astype(np.float64))
        h2o_sub = np.stack(slabs, axis=0)
    else:
        h2o = ds.read_var("H2OSOI", take_first_time=True)
        h2o_lev = h2o[2:6] if (h2o.ndim >= 2 and h2o.shape[0] >= 6) else h2o
        h2o_sub = h2o_lev[:, sel["lat_idx"]][:, :, sel["lon_idx"]] if sel["is_2d"] else h2o_lev[:, sel["idx"]]
    ok = np.isfinite(h2o_sub) & (np.abs(h2o_sub) < 1e20)
    if not np.any(ok):
        return float("nan")
    cnt = np.sum(ok, axis=0)
    root = np.where(cnt > 0, np.sum(np.where(ok, h2o_sub, 0.0), axis=0) / np.where(cnt > 0, cnt, 1), np.nan)
    return _weighted_mean(root, sel["weights"])


ELM_H1_RE = re.compile(r"\.elm\.h1\.(\d{4})-(\d{2})-(\d{2})-\d+\.nc$")
EAM_H1_RE = re.compile(r"\.eam\.h1\.(\d{4})-(\d{2})-(\d{2})-\d+\.nc$")

_NC_FLOAT_DT = {5: (">f4", 4), 6: (">f8", 8)}


def _noleap_prev_day_ym(yyyymmdd: int) -> tuple[int, int]:
    """Map E3SM end-of-interval daily timestamp YYYYMMDD to the averaged day's (year, month)."""
    y, m, d = yyyymmdd // 10000, (yyyymmdd // 100) % 100, yyyymmdd % 100
    if d > 1:
        return y, m
    if m > 1:
        return y, m - 1
    return y - 1, 12


def _build_eam_sst_selector(ds: _UnifiedNC) -> dict[str, Any]:
    lat = ds.read_var("lat")
    lon360 = _lon_360(ds.read_var("lon"))
    area = ds.read_var("area") if ds.has("area") else np.cos(np.deg2rad(lat))
    area = np.where(np.isfinite(area) & (np.abs(area) < 1e20) & (area > 0.0), area, 0.0)
    n34_idx = np.where((lat >= -5.0) & (lat <= 5.0) & (lon360 >= 190.0) & (lon360 <= 240.0))[0]
    gulf_idx = np.where((lat >= 18.0) & (lat <= 30.0) & (lon360 >= 262.0) & (lon360 <= 280.0))[0]
    tva_idx = np.where((lat >= LAT_S) & (lat <= LAT_N) & _in_tva_lon(lon360))[0]
    return {
        "n34_idx": n34_idx,
        "n34_w": area[n34_idx],
        "gulf_idx": gulf_idx,
        "gulf_w": area[gulf_idx],
        "tva_idx": tva_idx,
        "tva_w": area[tva_idx],
    }


def _discover_member_streams(root: Path, default_mem: str) -> dict[str, Any]:
    """Locate monthly h0 and daily h1 streams for ELM and EAM inside one member directory."""
    lnd_h0: dict[tuple[int, int], Path] = {}
    lnd_h1: list[Path] = []
    atm_h0: dict[tuple[int, int], Path] = {}
    atm_h1: list[Path] = []

    lnd_cands = [root / "archive" / "lnd" / "hist", root / "run", root / "lnd" / "hist", root]
    for c in lnd_cands:
        if not c.is_dir():
            continue
        for fp in sorted(c.glob("*.elm.h0.????-??.nc")):
            mm = ELM_H0_RE.search(fp.name)
            if not mm:
                continue
            fm = MEMBER_RE.search(fp.name)
            if fm and fm.group(1) != default_mem:
                continue
            ym = (int(mm.group(1)), int(mm.group(2)))
            lnd_h0.setdefault(ym, fp)
        for fp in sorted(c.glob("*.elm.h1.*.nc")):
            if not ELM_H1_RE.search(fp.name):
                continue
            fm = MEMBER_RE.search(fp.name)
            if fm and fm.group(1) != default_mem:
                continue
            lnd_h1.append(fp)
        if lnd_h0 or lnd_h1:
            break

    atm_cands = [root / "archive" / "atm" / "hist", root / "run", root / "atm" / "hist", root]
    for c in atm_cands:
        if not c.is_dir():
            continue
        for fp in sorted(c.glob("*.eam.h0.????-??.nc")):
            am = EAM_H0_RE.search(fp.name)
            if not am:
                continue
            fm = MEMBER_RE.search(fp.name)
            if fm and fm.group(1) != default_mem:
                continue
            ym = (int(am.group(1)), int(am.group(2)))
            atm_h0.setdefault(ym, fp)
        for fp in sorted(c.glob("*.eam.h1.*.nc")):
            if not EAM_H1_RE.search(fp.name):
                continue
            fm = MEMBER_RE.search(fp.name)
            if fm and fm.group(1) != default_mem:
                continue
            atm_h1.append(fp)
        if atm_h0 or atm_h1:
            break

    return {
        "lnd_h0": lnd_h0,
        "lnd_h1": sorted(set(lnd_h1)),
        "atm_h0": atm_h0,
        "atm_h1": sorted(set(atm_h1)),
    }


def _read_elm_h1_monthly(
    h1_files: list[Path],
    needed_yms: set[tuple[int, int]],
    min_days: int = 25,
) -> dict[tuple[int, int], tuple[dict[str, float], float]]:
    """Fast TVA-slab monotonic-forward reader aggregating daily elm.h1 to exact monthly means."""
    if not h1_files or not needed_yms:
        return {}

    elm_sel: dict[str, Any] | None = None
    # Accumulate per-(vy, vm) sum and count on the tiny TVA grid (matches elm.h0 exactly)
    var_sums: dict[tuple[int, int], dict[str, np.ndarray]] = {}
    var_cnts: dict[tuple[int, int], dict[str, np.ndarray]] = {}
    h2o_sums: dict[tuple[int, int], np.ndarray] = {}
    h2o_cnts: dict[tuple[int, int], np.ndarray] = {}
    day_counts: dict[tuple[int, int], int] = defaultdict(int)

    for fp in h1_files:
        try:
            with _UnifiedNC(fp) as ds:
                if not ds.has("mcdate"):
                    continue
                mcdate = ds.read_var("mcdate").astype(np.int64)
                tb = ds.read_var("time_bounds") if ds.has("time_bounds") else None
                rec_yms: list[tuple[int, tuple[int, int]]] = []
                for rec in range(len(mcdate)):
                    if tb is not None and tb.ndim == 2 and (tb[rec, 1] - tb[rec, 0]) < 0.5:
                        continue  # skip t=0 30-min initial snapshot
                    ym = _noleap_prev_day_ym(int(mcdate[rec]))
                    if ym in needed_yms:
                        rec_yms.append((rec, ym))
                if not rec_yms:
                    continue

                if elm_sel is None:
                    probe = next((v for v in ("QRUNOFF", "TSA", "RAIN", "SNOW") if ds.has(v)), None)
                    if probe is None:
                        continue
                    elm_sel = _build_elm_tva_selector(ds, probe)
                    if elm_sel["is_2d"]:
                        elm_sel["nlat"] = len(ds.read_var("lat"))
                        elm_sel["nlon"] = len(ds.read_var("lon"))

                present_vars = [v for v in ELM_SCALAR_VARS if ds.has(v)]
                has_h2o = ds.has("H2OSOI")
                cr = ds.classic_reader

                # Order variables by file offset for a single monotonic forward pass per record
                read_items: list[tuple[int, str]] = []
                if cr is not None:
                    for vn in present_vars:
                        read_items.append((int(cr.vars[vn]["begin"]), vn))
                    if has_h2o:
                        read_items.append((int(cr.vars["H2OSOI"]["begin"]), "H2OSOI"))
                    read_items.sort()
                else:
                    read_items = [(i, vn) for i, vn in enumerate(present_vars)]
                    if has_h2o:
                        read_items.append((len(read_items), "H2OSOI"))

                is_2d = elm_sel["is_2d"]
                if is_2d:
                    lat_idx = elm_sel["lat_idx"]
                    lon_idx = elm_sel["lon_idx"]
                    lo_lat, hi_lat = int(elm_sel["lo_lat"]), int(elm_sel["hi_lat"])
                    nlat, nlon = int(elm_sel["nlat"]), int(elm_sel["nlon"])
                    rel_lat = elm_sel["rel_lat"]
                    grid_shape = (len(lat_idx), len(lon_idx))
                else:
                    idx1d = elm_sel["idx"]
                    grid_shape = (len(idx1d),)

                # Build coalesced byte-range read groups for classic 2D files (cuts Lustre RPCs 2.5x)
                use_coalesced = (
                    cr is not None
                    and is_2d
                    and all(cr.vars[vn]["nc_type"] in _NC_FLOAT_DT for _, vn in read_items)
                )
                coalesced_groups: list[tuple[int, int, list[tuple[str, int, str, int, int, int]]]] = []
                if use_coalesced:
                    # Each piece: (vn, start_in_rec, end_in_rec, dt_str, lev_lo, lev_hi, lev_bytes)
                    pieces: list[tuple[str, int, int, str, int, int, int]] = []
                    for _, vn in read_items:
                        vmeta = cr.vars[vn]
                        dt_str, isz = _NC_FLOAT_DT[vmeta["nc_type"]]
                        row_bytes = nlon * isz
                        slab_bytes = (hi_lat - lo_lat) * row_bytes
                        if vn == "H2OSOI":
                            nlev = vmeta["shape"][1]
                            lev_lo, lev_hi = (2, 6) if nlev >= 6 else (0, nlev)
                            lev_bytes = nlat * nlon * isz
                            for lev in range(lev_lo, lev_hi):
                                s_off = int(vmeta["begin"]) + lev * lev_bytes + lo_lat * row_bytes
                                pieces.append((f"H2OSOI:{lev}", s_off, s_off + slab_bytes, dt_str, lev, lev + 1, 0))
                        else:
                            s_off = int(vmeta["begin"]) + lo_lat * row_bytes
                            pieces.append((vn, s_off, s_off + slab_bytes, dt_str, 0, 1, 0))
                    pieces.sort(key=lambda x: x[1])
                    # Read exact 23 KB TVA slabs in strictly increasing offset order (zero gap-byte bloat)
                    coalesced_groups = [
                        (pc[1], pc[2] - pc[1], [(pc[0], 0, pc[3], pc[4], pc[5], pc[6])])
                        for pc in pieces
                    ]
                    fd = cr._fp.fileno()
                    recsize = int(cr.recsize)
                    slab_elems = (hi_lat - lo_lat) * nlon

                for rec, ym in rec_yms:
                    day_counts[ym] += 1
                    if ym not in var_sums:
                        var_sums[ym] = {}
                        var_cnts[ym] = {}

                    if use_coalesced:
                        rec_base = rec * recsize
                        h2o_day_slabs: list[np.ndarray] = []
                        for g_off, g_len, g_items in coalesced_groups:
                            buf = os.pread(fd, g_len, rec_base + g_off)
                            for vn, rel_off, dt_str, lev_lo, lev_hi, lev_bytes in g_items:
                                slab = np.frombuffer(buf, dtype=dt_str, count=slab_elems, offset=rel_off).reshape(hi_lat - lo_lat, nlon)
                                sub = slab[np.ix_(rel_lat, lon_idx)].astype(np.float64)
                                if vn.startswith("H2OSOI:"):
                                    h2o_day_slabs.append(sub)
                                else:
                                    ok = np.isfinite(sub) & (np.abs(sub) < 1e20)
                                    if vn not in var_sums[ym]:
                                        var_sums[ym][vn] = np.zeros(grid_shape, dtype=np.float64)
                                        var_cnts[ym][vn] = np.zeros(grid_shape, dtype=np.int64)
                                    var_sums[ym][vn] += np.where(ok, sub, 0.0)
                                    var_cnts[ym][vn] += ok.astype(np.int64)
                        if h2o_day_slabs:
                            h2o_sub = np.stack(h2o_day_slabs, axis=0)
                            ok_h = np.isfinite(h2o_sub) & (np.abs(h2o_sub) < 1e20)
                            if np.any(ok_h):
                                cnt_l = np.sum(ok_h, axis=0)
                                sum_l = np.sum(np.where(ok_h, h2o_sub, 0.0), axis=0)
                                valid_g = cnt_l > 0
                                root_day = np.where(valid_g, sum_l / np.where(valid_g, cnt_l, 1), 0.0)
                                if ym not in h2o_sums:
                                    h2o_sums[ym] = np.zeros(grid_shape, dtype=np.float64)
                                    h2o_cnts[ym] = np.zeros(grid_shape, dtype=np.int64)
                                h2o_sums[ym] += root_day
                                h2o_cnts[ym] += valid_g.astype(np.int64)
                        continue

                    for _, vn in read_items:
                        if vn == "H2OSOI":
                            h2o = ds.read_var("H2OSOI", rec_index=rec)
                            h2o_lev = h2o[2:6] if (h2o.ndim >= 2 and h2o.shape[0] >= 6) else h2o
                            h2o_sub = h2o_lev[:, lat_idx][:, :, lon_idx] if is_2d else h2o_lev[:, idx1d]
                            ok_h = np.isfinite(h2o_sub) & (np.abs(h2o_sub) < 1e20)
                            if np.any(ok_h):
                                cnt_l = np.sum(ok_h, axis=0)
                                sum_l = np.sum(np.where(ok_h, h2o_sub, 0.0), axis=0)
                                valid_g = cnt_l > 0
                                root_day = np.where(valid_g, sum_l / np.where(valid_g, cnt_l, 1), 0.0)
                                if ym not in h2o_sums:
                                    h2o_sums[ym] = np.zeros(grid_shape, dtype=np.float64)
                                    h2o_cnts[ym] = np.zeros(grid_shape, dtype=np.int64)
                                h2o_sums[ym] += root_day
                                h2o_cnts[ym] += valid_g.astype(np.int64)
                            continue

                        arr = ds.read_var(vn, rec_index=rec)
                        sub = arr[np.ix_(lat_idx, lon_idx)] if is_2d else arr[idx1d]
                        ok = np.isfinite(sub) & (np.abs(sub) < 1e20)
                        if vn not in var_sums[ym]:
                            var_sums[ym][vn] = np.zeros(grid_shape, dtype=np.float64)
                            var_cnts[ym][vn] = np.zeros(grid_shape, dtype=np.int64)
                        var_sums[ym][vn] += np.where(ok, sub, 0.0)
                        var_cnts[ym][vn] += ok.astype(np.int64)
        except Exception:
            continue

    if elm_sel is None:
        return {}

    out: dict[tuple[int, int], tuple[dict[str, float], float]] = {}
    weights = elm_sel["weights"]
    for ym, ndays in day_counts.items():
        if ndays < min_days:
            continue
        vals: dict[str, float] = {}
        for vn in ELM_SCALAR_VARS:
            if vn in var_sums.get(ym, {}):
                cnt = var_cnts[ym][vn]
                mean_grid = np.where(cnt > 0, var_sums[ym][vn] / np.where(cnt > 0, cnt, 1), np.nan)
                vals[vn] = _weighted_mean(mean_grid, weights)
            else:
                vals[vn] = float("nan")
        if ym in h2o_sums:
            cnt = h2o_cnts[ym]
            mean_h2o = np.where(cnt > 0, h2o_sums[ym] / np.where(cnt > 0, cnt, 1), np.nan)
            sw_root = _weighted_mean(mean_h2o, weights)
        else:
            sw_root = float("nan")
        out[ym] = (vals, sw_root)
    return out


def _read_eam_h1_monthly(
    h1_files: list[Path],
    needed_yms: set[tuple[int, int]],
    need_tva_atm_yms: set[tuple[int, int]],
    min_days: int = 25,
) -> dict[tuple[int, int], dict[str, float]]:
    """Aggregate daily eam.h1 TS (nino34, gulf) + optional TREFHT/PRECT (TVA fallback) to monthly means."""
    if not h1_files or not needed_yms:
        return {}

    eam_sel: dict[str, Any] | None = None
    acc: dict[tuple[int, int], dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))

    for fp in h1_files:
        try:
            with _UnifiedNC(fp) as fa:
                if not fa.has("date"):
                    continue
                dates = fa.read_var("date").astype(np.int64)
                tb = fa.read_var("time_bnds") if fa.has("time_bnds") else None
                rec_yms: list[tuple[int, tuple[int, int]]] = []
                for rec in range(len(dates)):
                    if tb is not None and tb.ndim == 2 and (tb[rec, 1] - tb[rec, 0]) < 0.5:
                        continue  # skip t=0 initial snapshot
                    ym = _noleap_prev_day_ym(int(dates[rec]))
                    if ym in needed_yms:
                        rec_yms.append((rec, ym))
                if not rec_yms:
                    continue

                if eam_sel is None:
                    eam_sel = _build_eam_sst_selector(fa)

                ts_var = "TS" if fa.has("TS") else ("TREFHT" if fa.has("TREFHT") else None)
                need_atm_here = any(ym in need_tva_atm_yms for _, ym in rec_yms)
                has_tref = need_atm_here and fa.has("TREFHT")
                has_prect = need_atm_here and fa.has("PRECT")
                has_precc_l = need_atm_here and (not has_prect) and fa.has("PRECC") and fa.has("PRECL")

                want_vars: list[str] = []
                if ts_var:
                    want_vars.append(ts_var)
                if has_tref and "TREFHT" not in want_vars:
                    want_vars.append("TREFHT")
                if has_prect:
                    want_vars.append("PRECT")
                elif has_precc_l:
                    want_vars.extend(["PRECC", "PRECL"])

                cr = fa.classic_reader
                if cr is not None:
                    want_vars.sort(key=lambda vn: int(cr.vars[vn]["begin"]))

                for rec, ym in rec_yms:
                    rec_need_atm = ym in need_tva_atm_yms
                    rvals: dict[str, np.ndarray] = {}
                    for vn in want_vars:
                        if vn != ts_var and not rec_need_atm:
                            continue
                        rvals[vn] = fa.read_var(vn, rec_index=rec)

                    if ts_var and ts_var in rvals and rvals[ts_var].ndim == 1:
                        ts = rvals[ts_var]
                        n34 = _weighted_mean(ts[eam_sel["n34_idx"]], eam_sel["n34_w"]) - 273.15
                        glf = _weighted_mean(ts[eam_sel["gulf_idx"]], eam_sel["gulf_w"]) - 273.15
                        if np.isfinite(n34):
                            acc[ym]["nino34_C"].append(n34)
                        if np.isfinite(glf):
                            acc[ym]["gulf_C"].append(glf)

                    if rec_need_atm:
                        if "TREFHT" in rvals and rvals["TREFHT"].ndim == 1:
                            t2 = _weighted_mean(rvals["TREFHT"][eam_sel["tva_idx"]], eam_sel["tva_w"]) - 273.15
                            if np.isfinite(t2):
                                acc[ym]["t2m_C"].append(t2)
                        if "PRECT" in rvals and rvals["PRECT"].ndim == 1:
                            pr = _weighted_mean(rvals["PRECT"][eam_sel["tva_idx"]], eam_sel["tva_w"]) * 86400000.0
                            if np.isfinite(pr):
                                acc[ym]["tp_mm_day"].append(pr)
                        elif "PRECC" in rvals and "PRECL" in rvals and rvals["PRECC"].ndim == 1:
                            pr_arr = (rvals["PRECC"] + rvals["PRECL"]) * 86400000.0
                            pr = _weighted_mean(pr_arr[eam_sel["tva_idx"]], eam_sel["tva_w"])
                            if np.isfinite(pr):
                                acc[ym]["tp_mm_day"].append(pr)
        except Exception:
            continue

    out: dict[tuple[int, int], dict[str, float]] = {}
    for ym, d in acc.items():
        row: dict[str, float] = {}
        for k, vals in d.items():
            if len(vals) >= min_days:
                row[k] = float(np.mean(vals))
        if row:
            out[ym] = row
    return out


def _fmt(v: float, nd: int = 5) -> str:
    return f"{v:.{nd}f}" if np.isfinite(v) else ""


def _process_one_member(task: tuple[str, str, str]) -> tuple[str, str, list[dict[str, Any]], str]:
    case_dir_str, member_dir_str, mem_id = task
    case_dir = Path(case_dir_str)
    member_dir = Path(member_dir_str)
    m_case = CASE_RE.search(case_dir.name)
    if not m_case:
        return case_dir.name, mem_id, [], "skipped_name_mismatch"
    iy, im, iday = int(m_case.group(1)), int(m_case.group(2)), int(m_case.group(3))
    init_date = f"{iy:04d}-{im:02d}-{iday:02d}"

    # Expected 24 lead months (lead 1..24)
    lead_to_ym: dict[int, tuple[int, int]] = {}
    ym_to_lead: dict[tuple[int, int], int] = {}
    for lm in range(1, 25):
        total_m = (iy * 12 + (im - 1)) + (lm - 1)
        vy, vm = divmod(total_m, 12)
        vm += 1
        lead_to_ym[lm] = (vy, vm)
        ym_to_lead[(vy, vm)] = lm
    all_yms = set(ym_to_lead.keys())

    streams = _discover_member_streams(member_dir, mem_id)
    lnd_h0 = {ym: fp for ym, fp in streams["lnd_h0"].items() if ym in all_yms}
    atm_h0 = {ym: fp for ym, fp in streams["atm_h0"].items() if ym in all_yms}
    lnd_h1 = streams["lnd_h1"]
    atm_h1 = streams["atm_h1"]

    if not lnd_h0 and not lnd_h1:
        return case_dir.name, mem_id, [], "empty"

    elm_sel: dict[str, Any] | None = None
    eam_sel: dict[str, Any] | None = None
    elm_monthly: dict[tuple[int, int], tuple[dict[str, float], float]] = {}
    eam_monthly: dict[tuple[int, int], dict[str, float]] = {}
    errors: dict[tuple[int, int], str] = {}

    # 1. Read available monthly elm.h0 files (fast primary path)
    for ym in sorted(lnd_h0):
        lnd_fp = lnd_h0[ym]
        try:
            with _UnifiedNC(lnd_fp) as ds:
                if elm_sel is None:
                    probe = next((v for v in ("QRUNOFF", "TSA", "RAIN") if ds.has(v)), None)
                    if probe is None:
                        raise KeyError(f"None of QRUNOFF/TSA/RAIN in {lnd_fp.name}")
                    elm_sel = _build_elm_tva_selector(ds, probe)
                vals = {vname: _extract_elm_val(ds, vname, elm_sel) for vname in ELM_SCALAR_VARS}
                sw_root = _extract_elm_root_soil(ds, elm_sel)
            elm_monthly[ym] = (vals, sw_root)
        except Exception as exc:
            errors[ym] = f"read_error:{type(exc).__name__}"

    # 2. Fall back to daily elm.h1 for any missing lead months
    missing_elm_yms = all_yms - set(elm_monthly.keys())
    n_h1_elm = 0
    if missing_elm_yms and lnd_h1:
        h1_res = _read_elm_h1_monthly(lnd_h1, missing_elm_yms)
        for ym, pair in h1_res.items():
            elm_monthly[ym] = pair
            errors.pop(ym, None)
            n_h1_elm += 1

    # 3. Read available monthly eam.h0 files for months we have ELM data
    present_yms = set(elm_monthly.keys())
    for ym in sorted(present_yms & set(atm_h0.keys())):
        atm_fp = atm_h0[ym]
        try:
            with _UnifiedNC(atm_fp) as fa:
                if eam_sel is None:
                    eam_sel = _build_eam_sst_selector(fa)
                ts_var = "TS" if fa.has("TS") else ("TREFHT" if fa.has("TREFHT") else None)
                d_atm: dict[str, float] = {}
                if ts_var is not None:
                    ts = fa.read_var(ts_var, take_first_time=True)
                    if ts.ndim == 1:
                        d_atm["nino34_C"] = _weighted_mean(ts[eam_sel["n34_idx"]], eam_sel["n34_w"]) - 273.15
                        d_atm["gulf_C"] = _weighted_mean(ts[eam_sel["gulf_idx"]], eam_sel["gulf_w"]) - 273.15
                vals_l = elm_monthly[ym][0]
                if not np.isfinite(vals_l.get("TSA", float("nan"))) and fa.has("TREFHT"):
                    tr = fa.read_var("TREFHT", take_first_time=True)
                    if tr.ndim == 1:
                        d_atm["t2m_C"] = _weighted_mean(tr[eam_sel["tva_idx"]], eam_sel["tva_w"]) - 273.15
                if not np.isfinite(vals_l.get("RAIN", float("nan"))):
                    if fa.has("PRECT"):
                        pr = fa.read_var("PRECT", take_first_time=True)
                        if pr.ndim == 1:
                            d_atm["tp_mm_day"] = _weighted_mean(pr[eam_sel["tva_idx"]], eam_sel["tva_w"]) * 86400000.0
                    elif fa.has("PRECC") and fa.has("PRECL"):
                        pr = fa.read_var("PRECC", take_first_time=True) + fa.read_var("PRECL", take_first_time=True)
                        if pr.ndim == 1:
                            d_atm["tp_mm_day"] = _weighted_mean(pr[eam_sel["tva_idx"]], eam_sel["tva_w"]) * 86400000.0
                if d_atm:
                    eam_monthly[ym] = d_atm
        except Exception:
            pass

    # 4. Fall back to daily eam.h1 for missing SSTs (or missing TSA/RAIN on compact 32-var elm.h1)
    missing_eam_yms = present_yms - set(eam_monthly.keys())
    need_tva_atm_yms = {
        ym for ym in missing_eam_yms
        if (not np.isfinite(elm_monthly[ym][0].get("TSA", float("nan"))))
        or (not np.isfinite(elm_monthly[ym][0].get("RAIN", float("nan"))))
    }
    n_h1_eam = 0
    if missing_eam_yms and atm_h1:
        h1_atm = _read_eam_h1_monthly(atm_h1, missing_eam_yms, need_tva_atm_yms)
        for ym, d_atm in h1_atm.items():
            eam_monthly[ym] = d_atm
            n_h1_eam += 1

    # Assemble sorted rows
    rows: list[dict[str, Any]] = []
    for lm in range(1, 25):
        ym = lead_to_ym[lm]
        vy, vm = ym
        if ym in errors and ym not in elm_monthly:
            rows.append(
                {
                    "init_date": init_date, "init_year": iy, "init_month": im,
                    "member": mem_id, "lead_month": lm, "valid_ym": f"{vy:04d}-{vm:02d}",
                    "t2m_C": "", "tp_mm_day": "", "qrunoff_mm_day": "", "qover_mm_day": "",
                    "qdrai_mm_day": "", "sw10_mm": "", "sw_root_m3m3": "", "tws_mm": "",
                    "nino34_C": "", "gulf_C": "",
                    "status": errors[ym],
                }
            )
            continue
        if ym not in elm_monthly:
            continue

        vals, sw_root = elm_monthly[ym]
        d_atm = eam_monthly.get(ym, {})
        t2m_c = vals["TSA"] - 273.15 if np.isfinite(vals["TSA"]) else d_atm.get("t2m_C", float("nan"))
        rain = vals["RAIN"] * 86400.0 if np.isfinite(vals["RAIN"]) else float("nan")
        snow = vals["SNOW"] * 86400.0 if np.isfinite(vals["SNOW"]) else 0.0
        tp = rain + snow if np.isfinite(rain) else d_atm.get("tp_mm_day", float("nan"))
        qrunoff = vals["QRUNOFF"] * 86400.0 if np.isfinite(vals["QRUNOFF"]) else float("nan")
        qover = vals["QOVER"] * 86400.0 if np.isfinite(vals["QOVER"]) else float("nan")
        qdrai = vals["QDRAI"] * 86400.0 if np.isfinite(vals["QDRAI"]) else float("nan")
        n34_c = d_atm.get("nino34_C", float("nan"))
        gulf_c = d_atm.get("gulf_C", float("nan"))

        rows.append(
            {
                "init_date": init_date,
                "init_year": iy,
                "init_month": im,
                "member": mem_id,
                "lead_month": lm,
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

    src_tag = f"h0={len(elm_monthly)-n_h1_elm},h1={n_h1_elm},atm_h1={n_h1_eam}"
    return case_dir.name, mem_id, rows, f"ok:{len(rows)}_rows({src_tag})"


def extract_s2d(
    s2d_root: Path,
    out_csv: Path,
    workers: int,
    shard_idx: int = 0,
    num_shards: int = 1,
) -> None:
    if not s2d_root.is_dir():
        raise FileNotFoundError(f"S2S2D root not found: {s2d_root}")
    if num_shards < 1 or not (0 <= shard_idx < num_shards):
        raise ValueError(f"Invalid shard spec: shard_idx={shard_idx}, num_shards={num_shards}")
    case_dirs = sorted([d for d in s2d_root.iterdir() if d.is_dir() and CASE_RE.search(d.name)])
    all_tasks: list[tuple[str, str, str]] = []
    for c in case_dirs:
        mdirs = sorted([d for d in c.iterdir() if d.is_dir() and MEMBER_RE.search(d.name)])
        if mdirs:
            for md in mdirs:
                m_mem = MEMBER_RE.search(md.name)
                all_tasks.append((str(c), str(md), m_mem.group(1) if m_mem else "EN00"))
        else:
            all_tasks.append((str(c), str(c), "EN00"))

    # Round-robin sharding balances h0 and h1_full members evenly across shards
    tasks = [t for i, t in enumerate(all_tasks) if i % num_shards == shard_idx]
    shard_note = f", shard {shard_idx}/{num_shards}" if num_shards > 1 else ""
    print(
        f"Found {len(case_dirs)} S2S2D case dirs ({len(tasks)}/{len(all_tasks)} member tasks{shard_note}) "
        f"under {s2d_root} (workers={workers})",
        flush=True,
    )

    t0 = time.perf_counter()
    all_rows: list[dict[str, Any]] = []
    case_row_counts: dict[str, int] = defaultdict(int)
    case_mem_counts: dict[str, int] = defaultdict(int)

    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_process_one_member, t): (Path(t[0]).name, t[2]) for t in tasks}
        for i, fut in enumerate(as_completed(futs), 1):
            cname, mem_id, rows, msg = fut.result()
            if rows:
                all_rows.extend(rows)
                case_row_counts[cname] += len(rows)
                case_mem_counts[cname] += 1
            if i % 50 == 0 or i == len(tasks):
                print(
                    f"  [{i:3d}/{len(tasks)}] {cname[-10:]}/{mem_id}: {msg} "
                    f"(total_rows={len(all_rows)}, {time.perf_counter()-t0:.1f}s)",
                    flush=True,
                )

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
    n_cases_nonempty = sum(1 for c in case_dirs if case_row_counts[c.name] > 0)
    empty_cases = [c.name for c in case_dirs if case_row_counts[c.name] == 0]
    print(
        f"\nDONE S2S2D: {n_ok}/{len(all_rows)} ok rows across {n_cases_nonempty}/{len(case_dirs)} cases "
        f"-> {out_csv} ({out_csv.stat().st_size / 1e6:.2f} MB) in {time.perf_counter()-t0:.1f}s",
        flush=True,
    )
    if empty_cases:
        print(f"Empty cases ({len(empty_cases)}):")
        for cname in empty_cases:
            print(f"  - {cname}")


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

    soil_key = "rz_soil" if "rz_soil" in cnames else "soil_root"
    snow_key = "sd" if "sd" in cnames else "snow_swe"
    soil_root = _tva_mean_4d(core_x[:, cnames.index(soil_key)])
    snow_swe = _tva_mean_4d(core_x[:, cnames.index(snow_key)])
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
    default_workers = min(64, max(1, int(os.environ.get("SLURM_CPUS_ON_NODE", os.cpu_count() or 8))))
    p = argparse.ArgumentParser(description="Lux-native OLCF extractor for E3SM S2S2D & ERA5 TVA monthly tables")
    p.add_argument("--s2d-root", type=Path, default=Path("/lustre/orion/lrn105/proj-shared/shix/S2S2D"))
    p.add_argument("--out-csv", type=Path, default=Path("e3sm_s2s2d_tva_monthly_10mem.csv"))
    p.add_argument("--workers", type=int, default=default_workers)
    p.add_argument("--shard-idx", type=int, default=0)
    p.add_argument("--num-shards", type=int, default=1)
    p.add_argument("--skip-s2d", action="store_true")
    p.add_argument("--era5-cube", type=Path, default=None)
    p.add_argument("--out-era5-csv", type=Path, default=Path("era5_tva_monthly_hydro_1980_2025.csv"))
    args = p.parse_args()

    if not args.skip_s2d:
        extract_s2d(args.s2d_root, args.out_csv, args.workers, args.shard_idx, args.num_shards)
    if args.era5_cube is not None:
        extract_era5_hydro_from_cube(args.era5_cube, args.out_era5_csv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
