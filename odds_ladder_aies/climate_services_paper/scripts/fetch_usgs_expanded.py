#!/usr/bin/env python3
"""Download and stage expanded TVA unimpaired USGS monthly discharge (1980-2024).

Uses `curl` against the official USGS NWIS Monthly Statistics web service
(parameterCd=00060, statReportType=monthly, statTypeCd=mean) to build
`data_staged/usgs_tva_expanded_monthly_1980_2024.csv` without modifying the
original v1 3-gauge CSV (`usgs_tva_unimpaired_monthly_1980_2024.csv`).

Specific runoff depth conversion:
    1 cfs over A sq mi = 0.028316846592 m^3/s * 86400 s/day / (A * 2.589988110336e6 m^2) * 1000 mm/m
                       = 0.944626058 / A  [mm/day per cfs]
"""
from __future__ import annotations

import csv
import subprocess
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_CSV = ROOT / "data_staged" / "usgs_tva_expanded_monthly_1980_2024.csv"

CFS_TO_MM_DAY_NUM = 0.028316846592 * 86400.0 * 1000.0 / 2.589988110336e6  # 0.944626058...

# 8 unregulated / minimally regulated TVA tributary gauges spanning all major provinces
SITES = [
    ("03528000", "Clinch River above Tazewell, TN", 1474.0, "Upper-North (Valley & Ridge)", True, "east"),
    ("03455000", "French Broad River near Newport, TN", 1858.0, "Upper-East (Blue Ridge)", False, "east"),
    ("03497300", "Little River above Townsend, TN", 106.0, "Upper-East (Smoky Mtns / Blue Ridge)", True, "east"),
    ("03531500", "Powell River near Jonesville, VA", 319.0, "Upper-North (Valley & Ridge)", True, "east"),
    ("03540500", "Emory River at Oakdale, TN", 764.0, "Central (Cumberland Plateau)", True, "central_west"),
    ("03571000", "Sequatchie River near Whitwell, TN", 402.0, "South-Central (Sequatchie Valley)", True, "central_west"),
    ("03574500", "Paint Rock River near Woodville, AL", 320.0, "Southern (Highland Rim, AL)", True, "central_west"),
    ("03604000", "Buffalo River near Flat Woods, TN", 447.0, "Lower-West (Western Highland Rim)", True, "central_west"),
]


def fetch_nwis_monthly(site_ids: list[str]) -> dict[tuple[str, int, int], float]:
    url = (
        "https://waterservices.usgs.gov/nwis/stat/?format=rdb"
        f"&sites={','.join(site_ids)}"
        "&statReportType=monthly&statTypeCd=mean&parameterCd=00060"
    )
    proc = subprocess.run(
        ["curl", "-sS", "--max-time", "60", url],
        capture_output=True,
        text=True,
        check=True,
    )
    out: dict[tuple[str, int, int], float] = {}
    header: list[str] | None = None
    for line in proc.stdout.splitlines():
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if header is None:
            header = parts
            continue
        if parts[0].endswith("s") and parts[1].endswith("s"):
            continue
        rec = dict(zip(header, parts))
        sid = rec.get("site_no", "").strip()
        try:
            yr = int(rec["year_nu"])
            mo = int(rec["month_nu"])
            val = float(rec["mean_va"])
        except (KeyError, ValueError):
            continue
        if 1980 <= yr <= 2024:
            out[(sid, yr, mo)] = val
    return out


def main() -> int:
    site_ids = [s[0] for s in SITES]
    area_by_id = {s[0]: s[2] for s in SITES}
    hcdn_ids = [s[0] for s in SITES if s[4]]
    east_ids = [s[0] for s in SITES if s[5] == "east"]
    cw_ids = [s[0] for s in SITES if s[5] == "central_west"]
    orig3_ids = ["03528000", "03455000", "03604000"]

    data = fetch_nwis_monthly(site_ids)

    counts = defaultdict(int)
    for sid, yr, mo in data:
        counts[sid] += 1
    print("Monthly completeness (1980-2024, max 540):")
    for sid, name, area, prov, hcdn, reg in SITES:
        print(f"  {sid} ({area:6.0f} mi^2, hcdn={str(hcdn):5s}, {reg:12s}): {counts[sid]:3d}/540  {name}")

    fieldnames = ["month"]
    for sid in site_ids:
        fieldnames.append(f"q_{sid}_cfs")
    for sid in site_ids:
        fieldnames.append(f"r_{sid}_mm_day")
    fieldnames.extend([
        "r_3gauge_eq_mm_day",
        "r_3gauge_aw_mm_day",
        "r_3gauge_avail_aw_mm_day",
        "r_all8_eq_mm_day",
        "r_all8_aw_mm_day",
        "r_all8_avail_aw_mm_day",
        "r_hcdn7_eq_mm_day",
        "r_hcdn7_aw_mm_day",
        "r_east_aw_mm_day",
        "r_central_west_aw_mm_day",
    ])

    def _comp(r_map: dict[str, float], ids: list[str], area_weighted: bool, require_all: bool) -> str:
        avail = [i for i in ids if i in r_map]
        if require_all and len(avail) != len(ids):
            return ""
        if not avail:
            return ""
        if area_weighted:
            tot_a = sum(area_by_id[i] for i in avail)
            val = sum(r_map[i] * area_by_id[i] for i in avail) / tot_a
        else:
            val = sum(r_map[i] for i in avail) / len(avail)
        return f"{val:.5f}"

    rows_out = []
    for yr in range(1980, 2025):
        for mo in range(1, 13):
            row: dict[str, str] = {"month": f"{yr:04d}-{mo:02d}"}
            r_map: dict[str, float] = {}
            for sid in site_ids:
                q = data.get((sid, yr, mo))
                if q is not None:
                    r_val = q * CFS_TO_MM_DAY_NUM / area_by_id[sid]
                    row[f"q_{sid}_cfs"] = f"{q:.2f}"
                    row[f"r_{sid}_mm_day"] = f"{r_val:.5f}"
                    r_map[sid] = r_val
                else:
                    row[f"q_{sid}_cfs"] = ""
                    row[f"r_{sid}_mm_day"] = ""

            row["r_3gauge_eq_mm_day"] = _comp(r_map, orig3_ids, False, True)
            row["r_3gauge_aw_mm_day"] = _comp(r_map, orig3_ids, True, True)
            row["r_3gauge_avail_aw_mm_day"] = _comp(r_map, orig3_ids, True, False)
            row["r_all8_eq_mm_day"] = _comp(r_map, site_ids, False, True)
            row["r_all8_aw_mm_day"] = _comp(r_map, site_ids, True, True)
            row["r_all8_avail_aw_mm_day"] = _comp(r_map, site_ids, True, False)
            row["r_hcdn7_eq_mm_day"] = _comp(r_map, hcdn_ids, False, True)
            row["r_hcdn7_aw_mm_day"] = _comp(r_map, hcdn_ids, True, True)
            row["r_east_aw_mm_day"] = _comp(r_map, east_ids, True, False)
            row["r_central_west_aw_mm_day"] = _comp(r_map, cw_ids, True, False)
            rows_out.append(row)

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows_out)
    print(f"Wrote {OUT_CSV} ({OUT_CSV.stat().st_size:,} bytes, {len(rows_out)} months)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
