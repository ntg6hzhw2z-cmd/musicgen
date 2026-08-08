#!/bin/bash
# Wrapper simples para gerar música com MusicGen (Mac mini M4)
# Uso: ./play.sh "prompt da musica aqui"  [duracao_em_segundos]
#
# Ex: ./play.sh "synthwave retro 80s neon vibes" 30

set -e
cd "$(dirname "$0")"
source .venv/bin/activate
export HF_HOME=/Volumes/SSD_Joy/hf_cache/huggingface
export HUGGINGFACE_HUB_CACHE=/Volumes/SSD_Joy/hf_cache/huggingface/hub

PROMPT="${1:-Epic cinematic orchestral track with rising tension}"
DUR="${2:-15}"

python generate.py "$PROMPT" "$DUR" "${3:-}"
