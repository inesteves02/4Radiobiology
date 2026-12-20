#!/bin/bash
# Submit from this project's folder (4radiobiology-pipeline/):  sbatch run_pipeline.sh
# Adjust the #SBATCH resources to what your cluster account may use.
#SBATCH --job-name=vllm_pipeline
##SBATCH --nodelist=<node>    # optional: pin the job to one node (delete one '#' to enable)
#SBATCH --output=logs/combined_%j.txt
#SBATCH --error=logs/combined_%j.txt
#SBATCH --ntasks=1
#SBATCH --gres=gpu:2
#SBATCH --time=24:00:00
#SBATCH --partition=compute
#SBATCH --mem=64G
#SBATCH --cpus-per-task=8

# ═════════════════════════════════════════════════════════════════
# SETTINGS TO FILL IN (see README -> Configuration)
# ═════════════════════════════════════════════════════════════════
# Persistent folder for the model weights (~20 GB). NOT /tmp, which is wiped
# between jobs. Must be the same value as HF_CACHE_DIR in download_model.sh.
HF_CACHE_DIR=""
# Script that activates your Python environment, for example
# "$HOME/.venv/bin/activate". Leave empty if python is already the right one.
ENV_ACTIVATE=""
# This project's folder (4radiobiology-pipeline/) on the cluster.
# Empty = the folder you ran sbatch from.
PROJECT_ROOT=""
# ═════════════════════════════════════════════════════════════════

PROJECT_ROOT="${PROJECT_ROOT:-${SLURM_SUBMIT_DIR:-$(pwd)}}"
if [ -z "$HF_CACHE_DIR" ]; then
    echo "ERROR: HF_CACHE_DIR is empty. Fill it in at the top of run_pipeline.sh (see README)."
    exit 1
fi

echo "========================================"
echo "vLLM + PIPELINE 4RADIOBIOLOGY"
echo "========================================"
echo "Start: $(date)  Node: $(hostname)"

if [ -n "$ENV_ACTIVATE" ]; then
    source "$ENV_ACTIVATE"
fi

# ─────────────────────────────────────────────────────────────────
# FIX 2: HuggingFace cache on persistent project storage
# ─────────────────────────────────────────────────────────────────
# HF_HOME points at HF_CACHE_DIR (set at the top), a directory you control
# on persistent storage (NOT /tmp, which is wiped between SLURM jobs on most
# clusters). Mistral-7B-Instruct-v0.3 (~15 GB fp16) is read from it.
#
# IMPORTANT: download the model ONCE on the login node before submitting
# this job — see download_model.sh. Otherwise the first job will spend
# 10-30 min downloading.
export HF_HOME="$HF_CACHE_DIR"
mkdir -p "$HF_HOME"
echo "HF_HOME = $HF_HOME"

# ─────────────────────────────────────────────────────────────────
# Pre-flight: verify model weights are cached before starting the job.
# If not found, fail immediately with instructions rather than spending
# 10-30 min downloading inside the SLURM job.
# ─────────────────────────────────────────────────────────────────
MODEL_CACHE_DIR="$HF_HOME/hub/models--mistralai--Mistral-7B-Instruct-v0.3"
if [ ! -d "$MODEL_CACHE_DIR" ]; then
    echo "ERROR: Model weights not found in HF cache: $MODEL_CACHE_DIR"
    echo "Run this on the login node first:"
    echo "    bash $PROJECT_ROOT/download_model.sh"
    exit 1
fi
echo "✓ Model weights found in cache."

nvidia-smi --query-gpu=index,name,memory.total --format=csv

LOG_DIR="$PROJECT_ROOT/logs"
mkdir -p "$LOG_DIR"
VLLM_LOG="$LOG_DIR/vllm_${SLURM_JOB_ID}.log"
VLLM_PORT=8001

if [ -z "$CUDA_VISIBLE_DEVICES" ]; then
    echo "ERROR: CUDA_VISIBLE_DEVICES is empty -- SLURM did not allocate a GPU."
    exit 1
fi

echo "SLURM allocated GPU: $CUDA_VISIBLE_DEVICES"
echo "Pipeline will run CPU-only (talks to vLLM over HTTP)."

# Use SLURM-assigned GPUs directly — SLURM's --gres=gpu:2 guarantees exclusive
# access to these GPUs. Scanning all GPUs and picking different ones is wrong:
# it races against other SLURM jobs that are legitimately allocated to those GPUs.
VLLM_GPU="$CUDA_VISIBLE_DEVICES"
echo "vLLM will use SLURM-assigned GPUs: $VLLM_GPU"

echo "--- GPU state on selected device ---"
nvidia-smi --query-gpu=index,memory.used,memory.free --format=csv \
    -i "$VLLM_GPU"
nvidia-smi --query-compute-apps=pid,process_name,gpu_uuid,used_memory \
    --format=csv
echo "--------------------------------------"

echo "✓ GPU memory check passed."

cleanup() {
    echo ""
    echo "Stopping vLLM (PID $VLLM_PID)..."
    if kill -0 "$VLLM_PID" 2>/dev/null; then
        kill -- -"$VLLM_PID" 2>/dev/null || kill "$VLLM_PID"
        for i in $(seq 1 30); do
            kill -0 "$VLLM_PID" 2>/dev/null || break
            sleep 1
        done
        kill -0 "$VLLM_PID" 2>/dev/null && kill -9 -- -"$VLLM_PID" 2>/dev/null
    fi
    echo "vLLM stopped."
}
trap cleanup EXIT INT TERM

# ─────────────────────────────────────────────────────────────────
# --enforce-eager: skip CUDA graph compilation
# Your workload is sequential (one PDF at a time, ~1 request at a time),
# so CUDA graphs give almost no throughput benefit but cost 5-10 min of
# startup per job. --enforce-eager runs PyTorch eagerly instead, trading
# ~5-10% inference throughput for much faster startup. Remove this flag
# later if you ever switch to high-concurrency batch inference.
#
# No --quantization flag: Mistral-7B-Instruct-v0.3 is unquantized fp16
# (~15 GB), which fits across 2 x A30 with room for KV cache. Passing a
# quantization backend here (e.g. awq_marlin) would make vLLM look for a
# quantization config the fp16 weights don't have and fail at load.
#
# NCCL fix: A30s on this cluster are not NVLink-connected, so NCCL's default
# peer-to-peer GPU memory transfer hangs indefinitely during init. Disabling
# P2P forces NCCL to use shared memory / PCIe instead, which always works.
#
# --structured-outputs-config: the extractor sends a JSON schema per request
# (structured_outputs.json), so the model output is grammar-constrained to valid
# JSON. Retained as a guard: the old Mixtral-8x7B-AWQ model would greedily emit an
# endless whitespace run without disable_any_whitespace and return blank content
# → 0 rows for every paper (jobs 402617/402642/402671). backend=xgrammar +
# disable_any_whitespace forbids whitespace in the generated JSON. Mistral-7B is
# far less prone to that runaway, but the flag is harmless and kept for safety.
#
# NOTE: this replaced the old --guided-decoding-backend flag, which vLLM 0.18.0
# removed (job 402799 died at startup with "unrecognized arguments"). If a future
# vLLM changes this again, run `python -m vllm.entrypoints.openai.api_server --help`
# on the node and grep for "structured-outputs" to find the current form.
export NCCL_P2P_DISABLE=1
export NCCL_SHM_DISABLE=1   # force socket/PCIe transport; avoids runtime all-reduce hang on non-NVLink A30s
export NCCL_DEBUG=WARN

# ─────────────────────────────────────────────────────────────────
# GPU memory utilization — computed, not hardcoded, because these A30s
# are SHARED. Job 404036 died at engine-core init when a co-tenant's
# ~2.3 GiB on GPU 0 left 20.99 GiB free — below the 21.24 GiB that a
# fixed --gpu-memory-utilization 0.90 demanded (ValueError: "Free
# memory on device cuda:0 ... is less than desired GPU memory
# utilization").
#
# Size the request from the LEAST-free allocated GPU minus a fixed
# reserve for co-tenant processes, clamped to [0.50, 0.90]. Falls back
# to a safe static value if nvidia-smi output can't be parsed.
# ─────────────────────────────────────────────────────────────────
GPU_MEM_RESERVE_MIB=3072
GPU_UTIL=0.80   # fallback if the computation below fails
_total_mib=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits -i "$VLLM_GPU" 2>/dev/null | head -1 | tr -dc '0-9')
_min_free_mib=$(nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits -i "$VLLM_GPU" 2>/dev/null | tr -dc '0-9\n' | sort -n | head -1)
if [ -n "$_total_mib" ] && [ -n "$_min_free_mib" ] && [ "$_total_mib" -gt 0 ]; then
    GPU_UTIL=$(awk -v free="$_min_free_mib" -v total="$_total_mib" -v res="$GPU_MEM_RESERVE_MIB" \
        'BEGIN{u=(free-res)/total; if(u>0.90)u=0.90; if(u<0.50)u=0.50; printf "%.2f", u}')
fi
echo "GPU memory per device: min free ${_min_free_mib:-?} MiB / total ${_total_mib:-?} MiB"
echo "Using --gpu-memory-utilization=$GPU_UTIL (reserving ${GPU_MEM_RESERVE_MIB} MiB for co-tenants)"

echo "Starting vLLM on GPUs $VLLM_GPU (logs -> $VLLM_LOG)..."
setsid bash -c "HF_HOME=$HF_HOME CUDA_VISIBLE_DEVICES=$VLLM_GPU NCCL_P2P_DISABLE=1 NCCL_SHM_DISABLE=1 NCCL_DEBUG=WARN PYTORCH_ALLOC_CONF=expandable_segments:True exec python -m vllm.entrypoints.openai.api_server \
    --model mistralai/Mistral-7B-Instruct-v0.3 \
    --port $VLLM_PORT \
    --max-model-len 32768 \
    --structured-outputs-config '{\"backend\": \"xgrammar\", \"disable_any_whitespace\": true}' \
    --tensor-parallel-size 2 \
    --gpu-memory-utilization $GPU_UTIL \
    --enforce-eager \
    --disable-custom-all-reduce" \
    > "$VLLM_LOG" 2>&1 &
VLLM_PID=$!
echo "vLLM PID: $VLLM_PID"

# ─────────────────────────────────────────────────────────────────
# FIX 1 + diagnostic: bump timeout, print progress every minute
# ─────────────────────────────────────────────────────────────────
# Cold-start vLLM on networked storage can take 30-45 min even WITH
# the model already cached, because Python imports of torch/vLLM are
# extremely slow over NFS. 60 min gives comfortable headroom.
echo "Waiting for vLLM to be ready on port $VLLM_PORT..."
MAX_WAIT=7200   # 120 min — EngineCore init alone took 64 min in job 402186
WAITED=0
until curl -s -f "http://localhost:${VLLM_PORT}/v1/models" > /dev/null 2>&1; do
    if ! kill -0 "$VLLM_PID" 2>/dev/null; then
        echo "ERROR: vLLM process died before becoming ready."
        echo "Last 30 lines of vLLM log:"
        tail -30 "$VLLM_LOG"
        exit 1
    fi
    if [ "$WAITED" -ge "$MAX_WAIT" ]; then
        echo "ERROR: vLLM not ready after ${MAX_WAIT}s. See $VLLM_LOG"
        echo "Last 30 lines of vLLM log:"
        tail -30 "$VLLM_LOG"
        exit 1
    fi
    # Heartbeat: every 60s show the latest vLLM log line so we can
    # tell whether it's downloading, compiling, or genuinely hung
    if [ "$WAITED" -gt 0 ] && [ $((WAITED % 60)) -eq 0 ]; then
        latest=$(tail -1 "$VLLM_LOG" 2>/dev/null | head -c 180)
        echo "  [${WAITED}s] still starting... last log: $latest"
    fi
    sleep 5
    WAITED=$((WAITED + 5))
done
echo "vLLM is ready (took ${WAITED}s)."

# --- 3) Run the pipeline on CPU (it just makes HTTP calls to vLLM) ---
# (PROJECT_ROOT is set at the top of the script.)
echo "Starting pipeline (CPU-only)..."
echo "========================================"
# Both STEP-2 evaluations run inside the pipeline now, on the CSV it just
# wrote. --manual-db defaults to the bundled DB.xlsx, so the reference-based
# one needs no flag here (the placeholder path that used to be passed never
# existed, and silently disabled it).
CUDA_VISIBLE_DEVICES="" python "$PROJECT_ROOT/main_pipeline.py"
PIPELINE_EXIT=$?
echo "========================================"
echo "Pipeline exit code: $PIPELINE_EXIT"

# --- 4) Reference-free evaluation: FALLBACK for a crashed pipeline only ---
# On a normal run the pipeline itself runs both STEP-2 evaluations on the CSV it
# just wrote, so re-running one here would only redo the same work. If the
# pipeline died before reaching them, a partial results CSV is still worth
# scoring — that is what this branch is for.
#
# A failure here does NOT overwrite the pipeline's exit code — the job's
# success/failure still reflects the pipeline.
if [ "$PIPELINE_EXIT" -ne 0 ]; then
    echo "========================================"
    echo "Pipeline failed — running reference-free evaluation on its partial output..."
    # Pass the exact CSV this run produced (newest by mtime) instead of letting
    # final_eval.py guess. A 0-row run still writes a header-only CSV, so this
    # resolves to the current run — no scoring of a stale older CSV.
    RESULTS_DIR_EVAL="$PROJECT_ROOT/results"
    LATEST_CSV=$(ls -t "$RESULTS_DIR_EVAL"/results_*.csv 2>/dev/null | head -1)
    echo "Evaluating results CSV: ${LATEST_CSV:-<none found>}"
    CUDA_VISIBLE_DEVICES="" python \
        "$PROJECT_ROOT/article_data_processing/data_extraction/evaluation/final_eval.py" \
        "$LATEST_CSV"
    EVAL_EXIT=$?
    if [ "$EVAL_EXIT" -ne 0 ]; then
        echo "⚠ Reference-free evaluation exited with code $EVAL_EXIT (non-fatal)."
    else
        echo "✓ Reference-free evaluation complete."
    fi
    echo "========================================"
fi

echo "Job completed: $(date)"

exit $PIPELINE_EXIT