#!/bin/bash
# 🎵 MusicGen — GERAÇÃO COMPLETA DA BIBLIOTECA (122 trilhas, ~3h)
# Duplo-clique neste ficheiro no Finder, ou corre no Terminal:
#   ./MusicGen.command
#
# O processo continua mesmo se fechares o Terminal.
# Para ver o progresso: tail -f out/biblioteca/log_run.txt

set -e
cd "$(dirname "$0")"

# ── Ambiente ──────────────────────────────────────────────────────
export HF_HOME=/Volumes/SSD_Joy/hf_cache/huggingface
export HUGGINGFACE_HUB_CACHE=/Volumes/SSD_Joy/hf_cache/huggingface/hub

# ── Cria diretório de saída ───────────────────────────────────────
mkdir -p out/biblioteca

LOG="out/biblioteca/log_$(date +%Y%m%d_%H%M%S).txt"

echo "============================================"
echo "  🎵 MusicGen — BIBLIOTECA COMPLETA"
echo "============================================"
echo ""
echo "  📚 122 trilhas | ⏱ ~2h30-3h"
echo "  📁 Saída: out/biblioteca/"
echo "  📋 Log:   $LOG"
echo ""
echo "  ▶ A gerar... (fecha esta janela à vontade)"
echo "     Para ver progresso: tail -f $LOG"
echo ""

# ── Executa ───────────────────────────────────────────────────────
.venv/bin/python -u biblioteca.py --modo-batch 2>&1 | tee "$LOG"

echo ""
echo "============================================"
echo "  ✅ BIBLIOTECA CONCLUÍDA!"
echo "  📁 out/biblioteca/"
echo "============================================"
