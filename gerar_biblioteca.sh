#!/bin/bash
# 🎵 GERA TODA A BIBLIOTECA: base 30s + loop 120s automaticamente
# Usa --modo-batch (modelo carregado 1x, ~30% mais rápido)
#
# Uso:
#    ./gerar_biblioteca.sh                          # gera tudo (122 trilhas, ~3-5h)
#    ./gerar_biblioteca.sh --genero lofi            # só um gênero
#    ./gerar_biblioteca.sh --quantos 5              # só as 5 primeiras
#    ./gerar_biblioteca.sh --formato mp3            # saída em mp3
#    ./gerar_biblioteca.sh --sem-batch              # modo seguro (subprocess, mais lento)
#
# Pula trilhas que já existem (pode interromper e continuar depois)
set -e
cd "$(dirname "$0")"
source .venv/bin/activate
export HF_HOME=/Volumes/SSD_Joy/hf_cache/huggingface
export HUGGINGFACE_HUB_CACHE=/Volumes/SSD_Joy/hf_cache/huggingface/hub

# Verifica se o usuário passou --sem-batch
BATCH_FLAG="--modo-batch"
for arg in "$@"; do
    if [ "$arg" = "--sem-batch" ]; then
        BATCH_FLAG=""
    fi
done

# Filtra --sem-batch dos argumentos
ARGS=()
for arg in "$@"; do
    if [ "$arg" != "--sem-batch" ]; then
        ARGS+=("$arg")
    fi
done

echo "🎵 MusicGen Biblioteca"
echo "======================"
echo ""

python biblioteca.py $BATCH_FLAG "${ARGS[@]}" 2>&1 | tee out/biblioteca/log_$(date +%Y%m%d_%H%M%S).txt
