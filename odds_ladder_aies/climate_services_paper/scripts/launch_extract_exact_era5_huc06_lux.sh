#!/usr/bin/env bash
# Lux Slurm launcher for *Climate Services* Co-Scientist revision tasks C3 & C4:
#   - C3: Exact calendar-month ERA5 hydroclimate (1980-2025) from standalone daily 1-deg Lustre archives
#         (eliminates 7-day midpoint bucketing & 00 UTC warm T2m offset; zero external downloads)
#   - C4: True HUC-06 Tennessee River watershed + Upper-East vs. Central-West sub-basin masking
#         for both ERA5 and all ~77 initialized E3SMv3 S2S2D cases (up to 10 members x 24 months)
#
# Strictly compliant with HEADWATER/AGENTS.md Rule 7:
#   - Requests 1 GPU slice (--gres=gpu:1), auto-granting 16 CPUs + ~377 GB RAM on Lux batch
#   - NEVER passes -c / --cpus-per-task
#   - Uses shared Lux torch-gfx950 Python + headwater.nc_reader.NetCDFReader + hw_h5
#   - Resolves repo paths via SLURM_SUBMIT_DIR (safe under Slurm spooling to /var/spool/slurmd)

#SBATCH -A geo172
#SBATCH -J cs_exact_era5_huc06
#SBATCH -p batch
#SBATCH --nodes=1
#SBATCH --gres=gpu:1
#SBATCH --ntasks=1
#SBATCH -t 00:30:00
#SBATCH --output=slurm-cs-exact-era5-huc06-%j.out
#SBATCH --error=slurm-cs-exact-era5-huc06-%j.err

set -euo pipefail

HW_ROOT="${HEADWATER_REPO_ROOT:-/lustre/orion/geo172/proj-shared/water4energy/HEADWATER}"

SUBMIT_DIR="${SLURM_SUBMIT_DIR:-$(pwd)}"
if [[ -n "${CLIMATE_SERVICES_DIR:-}" && -f "${CLIMATE_SERVICES_DIR}/scripts/extract_exact_era5_and_huc06_lux.py" ]]; then
  PAPER_DIR="${CLIMATE_SERVICES_DIR}"
elif [[ -f "${SUBMIT_DIR}/odds_ladder_aies/climate_services_paper/scripts/extract_exact_era5_and_huc06_lux.py" ]]; then
  PAPER_DIR="${SUBMIT_DIR}/odds_ladder_aies/climate_services_paper"
elif [[ -f "${SUBMIT_DIR}/climate_services_paper/scripts/extract_exact_era5_and_huc06_lux.py" ]]; then
  PAPER_DIR="${SUBMIT_DIR}/climate_services_paper"
elif [[ -f "${SUBMIT_DIR}/scripts/extract_exact_era5_and_huc06_lux.py" ]]; then
  PAPER_DIR="${SUBMIT_DIR}"
elif [[ -f "${SUBMIT_DIR}/extract_exact_era5_and_huc06_lux.py" ]]; then
  PAPER_DIR="$(cd "${SUBMIT_DIR}/.." && pwd)"
else
  echo "ERROR: Cannot locate scripts/extract_exact_era5_and_huc06_lux.py from SUBMIT_DIR=${SUBMIT_DIR}." >&2
  echo "Run sbatch from the Papers repo root (or pass --export=ALL,CLIMATE_SERVICES_DIR=/path/to/climate_services_paper)." >&2
  exit 1
fi

SCRIPT_PATH="${PAPER_DIR}/scripts/extract_exact_era5_and_huc06_lux.py"
OUT_DIR="${PAPER_DIR}/data_staged"
mkdir -p "${OUT_DIR}"

source "${HW_ROOT}/lux/env.sh"
export HEADWATER_REPO_ROOT="${HW_ROOT}"
export PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=1
export PYTHONPATH="${HW_ROOT}:/lustre/orion/geo172/proj-shared/water4energy/lux-python/hw_h5${PYTHONPATH:+:$PYTHONPATH}"

SHARD_IDX="${SHARD_IDX:-0}"
NUM_SHARDS="${NUM_SHARDS:-1}"
if (( NUM_SHARDS > 1 )); then
  OUT_S2D_CSV="${OUT_DIR}/_shard_${SHARD_IDX}_of_${NUM_SHARDS}_e3sm_s2s2d_huc06_monthly_10mem.csv"
else
  OUT_S2D_CSV="${OUT_DIR}/e3sm_s2s2d_huc06_monthly_10mem.csv"
fi

EXTRA_ARGS=(--shard-idx "${SHARD_IDX}" --num-shards "${NUM_SHARDS}")
if [[ "${SKIP_ERA5:-0}" == "1" ]]; then
  EXTRA_ARGS+=(--skip-era5)
fi
if [[ "${SKIP_S2D:-0}" == "1" ]]; then
  EXTRA_ARGS+=(--skip-s2d)
fi
if [[ "${PATCH_MISSING_EAM:-0}" == "1" ]]; then
  EXTRA_ARGS+=(--patch-missing-eam)
fi
if [[ -n "${HUC06_GEOJSON:-}" ]]; then
  EXTRA_ARGS+=(--geojson "${HUC06_GEOJSON}")
fi

echo "Running ${SCRIPT_PATH} (shard ${SHARD_IDX}/${NUM_SHARDS})"
"${PYTHON_BIN}" -u "${SCRIPT_PATH}" \
  --out-era5-csv "${OUT_DIR}/era5_tva_exact_monthly_hydro_1980_2025.csv" \
  --out-s2d-csv "${OUT_S2D_CSV}" \
  --out-qc-json "${OUT_DIR}/lux_exact_era5_huc06_qc.json" \
  --ref-exact-era5 "${OUT_DIR}/tva_monthly_means_1980_2024.csv" \
  "${EXTRA_ARGS[@]}"

ls -lh "${OUT_DIR}"/era5_tva_exact_monthly_hydro_1980_2025.csv "${OUT_S2D_CSV}" "${OUT_DIR}"/lux_exact_era5_huc06_qc.json 2>/dev/null || true
