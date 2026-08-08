#!/bin/bash
# 🎵 GERA TODA A BIBLIOTECA: base 30s + loop 120s automaticamente
# Uso: ./gerar_biblioteca.sh              # gera tudo (19 trilhas)
#      ./gerar_biblioteca.sh --genero lofi  # só um gênero
#      ./gerar_biblioteca.sh --quantos 5    # só as 5 primeiras
#      ./gerar_biblioteca.sh --formato mp3  # saída em mp3
# Pula trilhas que já existem (pode interromper e continuar depois)
set -e
cd "$(dirname "$0")"
source .venv/bin/activate
export HF_HOME=/Volumes/SSD_Joy/hf_cache/huggingface
export HUGGINGFACE_HUB_CACHE=/Volumes/SSD_Joy/hf_cache/huggingface/hub

python biblioteca.py "$@"
