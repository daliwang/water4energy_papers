#!/usr/bin/env bash
# Lux Slurm launcher for E3SMv3 S2S2D (76 cases x 10 members x 24 months) + ERA5 hydro CSV extraction.
# Strictly compliant with HEADWATER/AGENTS.md Rule 7:
#   - Requests 1 GPU slice (--gres=gpu:1) which auto-grants 16 CPUs + ~377 GB RAM on Lux batch
#   - NEVER passes -c / --cpus-per-task
#   - Uses shared Lux torch-gfx950 Python + headwater.nc_reader.NetCDFReader + hw_h5 (zero pandas/netCDF4 needed)
#   - Resolves repo paths via SLURM_SUBMIT_DIR (safe under Slurm script spooling to /var/spool/slurmd)

#SBATCH -A geo172
#SBATCH -J cs_extract_s2s2d
#SBATCH -p batch
#SBATCH --nodes=1
#SBATCH --gres=gpu:1
#SBATCH --ntasks=1
#SBATCH -t 00:30:00
#SBATCH --output=slurm-cs-extract-s2s2d-%j.out
#SBATCH --error=slurm-cs-extract-s2s2d-%j.err

set -euo pipefail

# Locate HEADWATER on Lux (for lux/env.sh + headwater.nc_reader)
HW_ROOT="${HEADWATER_REPO_ROOT:-/lustre/orion/geo172/proj-shared/water4energy/HEADWATER}"

# Resolve climate_services_paper directory safely even when Slurm copies this script to /var/spool/slurmd
SUBMIT_DIR="${SLURM_SUBMIT_DIR:-$(pwd)}"
if [[ -n "${CLIMATE_SERVICES_DIR:-}" && -f "${CLIMATE_SERVICES_DIR}/scripts/extract_e3sm_s2s2d_olcf.py" ]]; then
  PAPER_DIR="${CLIMATE_SERVICES_DIR}"
elif [[ -f "${SUBMIT_DIR}/odds_ladder_aies/climate_services_paper/scripts/extract_e3sm_s2s2d_olcf.py" ]]; then
  PAPER_DIR="${SUBMIT_DIR}/odds_ladder_aies/climate_services_paper"
elif [[ -f "${SUBMIT_DIR}/climate_services_paper/scripts/extract_e3sm_s2s2d_olcf.py" ]]; then
  PAPER_DIR="${SUBMIT_DIR}/climate_services_paper"
elif [[ -f "${SUBMIT_DIR}/scripts/extract_e3sm_s2s2d_olcf.py" ]]; then
  PAPER_DIR="${SUBMIT_DIR}"
elif [[ -f "${SUBMIT_DIR}/extract_e3sm_s2s2d_olcf.py" ]]; then
  PAPER_DIR="$(cd "${SUBMIT_DIR}/.." && pwd)"
else
  echo "ERROR: Cannot locate scripts/extract_e3sm_s2s2d_olcf.py from SUBMIT_DIR=${SUBMIT_DIR}." >&2
  echo "Run sbatch from the Papers repo root (or pass --export=ALL,CLIMATE_SERVICES_DIR=/path/to/climate_services_paper)." >&2
  exit 1
fi

SCRIPT_PATH="${PAPER_DIR}/scripts/extract_e3sm_s2s2d_olcf.py"
OUT_DIR="${PAPER_DIR}/data_staged"
mkdir -p "${OUT_DIR}"

source "${HW_ROOT}/lux/env.sh"
export HEADWATER_REPO_ROOT="${HW_ROOT}"
export PYTHONUNBUFFERED=1
export OMP_NUM_THREADS=1
export PYTHONPATH="${HW_ROOT}:/lustre/orion/geo172/proj-shared/water4energy/lux-python/hw_h5${PYTHONPATH:+:$PYTHONPATH}"

# Verified Wave-7 gap-free ERA5 cube path on OLCF Lustre (override via ERA5_CUBE if needed)
ERA5_CUBE="${ERA5_CUBE:-}"
if [[ -z "${ERA5_CUBE}" ]]; then
  for cand in \
    "/lustre/orion/geo172/proj-shared/water4energy/HEADWATER/runs/wave7_20261218/era5_fm_v2_1980_2025_cube.npz" \
    "/lustre/orion/geo172/proj-shared/water4energy/HEADWATER/runs/wave6c_20261216/era5_fm_v2_1980_2022_cube.npz"
  do
    if [[ -f "${cand}" ]]; then
      ERA5_CUBE="${cand}"
      break
    fi
  done
fi

SHARD_IDX="${SHARD_IDX:-0}"
NUM_SHARDS="${NUM_SHARDS:-1}"
if (( NUM_SHARDS > 1 )); then
  OUT_S2D_CSV="${OUT_DIR}/_shard_${SHARD_IDX}_of_${NUM_SHARDS}_e3sm_s2s2d_tva_monthly_10mem.csv"
else
  OUT_S2D_CSV="${OUT_DIR}/e3sm_s2s2d_tva_monthly_10mem.csv"
fi

EXTRA_ARGS=(--shard-idx "${SHARD_IDX}" --num-shards "${NUM_SHARDS}")
if (( SHARD_IDX == 0 )) && [[ -n "${ERA5_CUBE}" && -f "${ERA5_CUBE}" ]]; then
  echo "Using ERA5 cube: ${ERA5_CUBE}"
  EXTRA_ARGS+=(--era5-cube "${ERA5_CUBE}" --out-era5-csv "${OUT_DIR}/era5_tva_monthly_hydro_1980_2025.csv")
elif (( SHARD_IDX == 0 )); then
  echo "NOTE: era5_fm_v2_1980_2025_cube.npz not found; extracting E3SM S2S2D only."
fi

echo "Running ${SCRIPT_PATH} (shard ${SHARD_IDX}/${NUM_SHARDS}) -> ${OUT_S2D_CSV}"
"${PYTHON_BIN}" -u "${SCRIPT_PATH}" \
  --s2d-root /lustre/orion/lrn105/proj-shared/shix/S2S2D \
  --out-csv "${OUT_S2D_CSV}" \
  "${EXTRA_ARGS[@]}"

ls -lh "${OUT_DIR}"/*.csv
