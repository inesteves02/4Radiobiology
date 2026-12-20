#!/bin/bash
# ============================================================================
# download_model.sh — One-time Mistral-7B-Instruct-v0.3 download
# ============================================================================
#
# Downloads the fp16 Mistral-7B-Instruct-v0.3 weights (~15 GB). This fits
# across 2 x A30 GPUs (24 GB each) with room for KV cache.
#
# Run this ONCE on the login node before submitting run_pipeline.sh:
#     bash download_model.sh
#
# IMPORTANT: do NOT run this via sbatch. Run it directly on the login node:
#   - It only needs CPU + network (no GPU)
#   - It takes ~10-30 min depending on link speed (model is ~15 GB)
#   - HuggingFace login MAY be required: mistralai models are gated, so run
#     `huggingface-cli login` once (with a token that has accepted the model's
#     terms on huggingface.co) if the download 401s.
# ============================================================================

set -e

# ═════════════════════════════════════════════════════════════════
# SETTINGS TO FILL IN: the same values as at the top of run_pipeline.sh
# (see README -> Configuration)
# ═════════════════════════════════════════════════════════════════
# Persistent folder for the model weights (~20 GB free). NOT /tmp.
HF_CACHE_DIR=""
# Script that activates your Python environment, for example
# "$HOME/.venv/bin/activate". Leave empty if python is already the right one.
ENV_ACTIVATE=""
# ═════════════════════════════════════════════════════════════════

if [ -z "$HF_CACHE_DIR" ]; then
    echo "ERROR: HF_CACHE_DIR is empty. Fill it in at the top of download_model.sh (see README)."
    exit 1
fi

export HF_HOME="$HF_CACHE_DIR"
mkdir -p "$HF_HOME"

MODEL_ID="mistralai/Mistral-7B-Instruct-v0.3"

echo "============================================================"
echo "  Downloading $MODEL_ID"
echo "============================================================"
echo "  HF_HOME    : $HF_HOME"
echo "  Disk free  : $(df -h "$HF_HOME" | awk 'NR==2 {print $4}') available"
echo "  Model size : ~15 GB (fp16)"
echo "============================================================"

# Activate the same env as run_pipeline.sh
if [ -n "$ENV_ACTIVATE" ]; then
    source "$ENV_ACTIVATE"
fi

# ─────────────────────────────────────────────────────────────────
# Download with resume support (safe to re-run if interrupted)
# ─────────────────────────────────────────────────────────────────
echo "Starting download..."
huggingface-cli download \
    "$MODEL_ID" \
    --cache-dir "$HF_HOME/hub" \
    --resume-download

# ─────────────────────────────────────────────────────────────────
# Verify by loading the tokenizer (cheap, no GPU needed)
# ─────────────────────────────────────────────────────────────────
echo ""
echo "Verifying download by loading the tokenizer..."
HF_HOME="$HF_HOME" python3 -c "
from transformers import AutoTokenizer
t = AutoTokenizer.from_pretrained('mistralai/Mistral-7B-Instruct-v0.3')
print(f'√ Tokenizer loaded. Vocab size: {t.vocab_size:,}')
"

# -----------------------------------------------------------------
# Table Transformer (PDF table structure recognition) - ~230 MB total.
# Small, but the compute nodes have no internet, so it has to be pulled
# here too. Without it the PDF path silently falls back to matching
# 'Table N' captions in the text layer, which finds nothing on a scan.
# -----------------------------------------------------------------
echo ""
echo "Downloading Table Transformer (table structure recognition, ~230 MB)..."
for TATR in microsoft/table-transformer-detection             microsoft/table-transformer-structure-recognition; do
    huggingface-cli download "$TATR" --cache-dir "$HF_HOME/hub" --resume-download
done
HF_HOME="$HF_HOME" python3 -c "
from transformers import TableTransformerForObjectDetection as M
for n in ('microsoft/table-transformer-detection',
          'microsoft/table-transformer-structure-recognition'):
    M.from_pretrained(n)
    print(f'√ {n}')
" || echo "  WARNING: Table Transformer unusable (is 'timm' installed?) - the PDF path will fall back to caption matching."

echo ""
echo "============================================================"
echo "  √ Download complete!"
echo "============================================================"
echo "  Cache location : $HF_HOME"
echo "  Cache size     : $(du -sh "$HF_HOME" | cut -f1)"
echo ""
echo "  You can now submit run_pipeline.sh:"
echo "      sbatch run_pipeline.sh"
echo "============================================================"
