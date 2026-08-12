#!/bin/bash
# 🎵 MusicGen — BIBLIOTECA 120s (30s base + loop com crossfade)
# Duplo-clique neste ficheiro no Finder, ou corre no Terminal:
#   ./MusicGen_120s.command
#
# O processo continua mesmo se fechares o Terminal.
# Para ver o progresso: tail -f out/biblioteca_120s/log_run.txt

set -e
cd "$(dirname "$0")"

# ── Ambiente ──────────────────────────────────────────────────────
export HF_HOME=/Volumes/SSD_Joy/hf_cache/huggingface
export HUGGINGFACE_HUB_CACHE=/Volumes/SSD_Joy/hf_cache/huggingface/hub

# ── Cria diretório de saída ───────────────────────────────────────
mkdir -p out/biblioteca_120s

LOG="out/biblioteca_120s/log_$(date +%Y%m%d_%H%M%S).txt"

echo "============================================"
echo "  🎵 MusicGen — BIBLIOTECA 120s"
echo "============================================"
echo ""
echo "  📚 328 trilhas × 120s"
echo "  🔄 Crossfade inteligente por género"
echo "  🌊 Reverb tail (cinematic, jazz, classical)"
echo ""
echo "  ⏱ Estimativa: ~6 horas"
echo "  📁 Saída: out/biblioteca_120s/"
echo "  📋 Log:   $LOG"
echo ""
echo "  ▶ A gerar... (fecha esta janela à vontade)"
echo "     Para ver progresso: tail -f $LOG"
echo ""

# ── Executa ───────────────────────────────────────────────────────
.venv/bin/python -u biblioteca.py --modo-batch --duracao 120 --saida out/biblioteca_120s 2>&1 | tee "$LOG"

echo ""
echo "============================================"
echo "  ✅ BIBLIOTECA 120s CONCLUÍDA!"
echo "  📁 out/biblioteca_120s/"
echo "============================================"
