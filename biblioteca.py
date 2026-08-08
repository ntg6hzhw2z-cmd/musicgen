#!/usr/bin/env python3
"""
📚 BIBLIOTECA DE TRILHAS — gera uma biblioteca de músicas de fundo (90-120s)
usando MusicGen (small + fp16) no Apple Silicon, sem estourar a memoria.

Como funciona:
  1. Gera uma base de 30s com musicgen-small em fp16 (~1.2GB, rapido e leve)
  2. Estende para 90-120s via ffmpeg (loop com fades de entrada/saida + loudnorm)
  3. Salva em out/biblioteca/<genero>/ e registra tudo no catalogo.json

Uso:
    python biblioteca.py                          # gera todas as trilhas de prompts.txt
    python biblioteca.py --genero lofi            # so um genero
    python biblioteca.py --quantos 5              # limita a 5 trilhas
    python biblioteca.py --duracao 100            # duracao fixa (s)
    python biblioteca.py --duracao 90-120         # duracao aleatoria no intervalo
    python biblioteca.py --seed-inicial 1000      # sementes sequenciais a partir de 1000
    python biblioteca.py --formato mp3            # salva mp3 (padrao: wav)

Edite prompts.txt para adicionar/remover trilhas.
"""

import argparse
import json
import os
import random
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
OUT_DIR = SCRIPT_DIR / "out" / "biblioteca"
CATALOGO = OUT_DIR / "catalogo.json"
PROMPTS_FILE = SCRIPT_DIR / "prompts.txt"

BASE_DUR = 30          # duracao da base gerada pelo MusicGen (ponto ideal de qualidade)
CROSSFADE = 2.0        # segundos de crossfade entre as cópias do loop


def ler_prompts():
    """Lê prompts.txt -> lista de (genero, prompt). Linhas vazias/# ignoradas."""
    itens = []
    for linha in PROMPTS_FILE.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        if "|" in linha:
            genero, prompt = linha.split("|", 1)
            itens.append((genero.strip(), prompt.strip()))
        else:
            itens.append(("geral", linha))
    return itens


def parse_duracao(spec):
    """Aceita int (fixo) ou 'min-max' (aleatorio). Retorna segundos."""
    m = re.match(r"^(\d+)-(\d+)$", spec)
    if m:
        return random.randint(int(m.group(1)), int(m.group(2)))
    return int(spec)


def estender_audio(src, dst, alvo_s, formato="wav", fade_out=4.0):
    """Loop via stream_loop + fades de entrada/saida + loudnorm.
    dst: out/biblioteca/<genero>/<nome>.<formato>"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    codec = "libmp3lame" if formato == "mp3" else "pcm_s16le"
    # fade in 2s no inicio; fade out nos ultimos fade_out segundos; loudnorm normaliza
    ext_af = "afade=t=in:st=0:d=2, afade=t=out:st={}:d={}, loudnorm".format(alvo_s - fade_out, fade_out)
    cmd = [
        "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(src),
        "-t", str(alvo_s),
        "-af", ext_af,
        "-c:a", codec,
    ]
    if formato == "mp3":
        cmd += ["-q:a", "2"]
    cmd.append(str(dst))
    subprocess.run(cmd, check=True, capture_output=True)


def main():
    p = argparse.ArgumentParser(description="Gera biblioteca de trilhas de fundo com MusicGen")
    p.add_argument("--genero", default=None, help="filtra por genero (ex: lofi)")
    p.add_argument("--quantos", type=int, default=0, help="limita a N trilhas")
    p.add_argument("--duracao", default="120", help="duracao final: int ou 'min-max' (default 120)")
    p.add_argument("--seed-inicial", type=int, default=1000)
    p.add_argument("--formato", default="wav", choices=["wav", "mp3"])
    args = p.parse_args()

    itens = ler_prompts()
    if args.genero:
        itens = [i for i in itens if i[0] == args.genero]
    if args.quantos:
        itens = itens[: args.quantos]

    if not itens:
        print("❌ nenhuma trilha encontrada em prompts.txt")
        sys.exit(1)

    venv_py = SCRIPT_DIR / ".venv" / "bin" / "python"
    generate = SCRIPT_DIR / "generate.py"
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    catalogo = json.loads(CATALOGO.read_text()) if CATALOGO.exists() else {"trilhas": []}

    for i, (genero, prompt) in enumerate(itens):
        seed = args.seed_inicial + i
        duracao_final = parse_duracao(args.duracao)
        nome = f"{genero}_{i+1:03d}"
        final = OUT_DIR / genero / f"{nome}.{args.formato}"
        if final.exists():
            print(f"⏭ {nome} ja existe — pulando ({final})")
            continue
        base_wav = OUT_DIR / "bases" / f"{nome}_30s.wav"

        print(f"\n🎵 [{i+1}/{len(itens)}] {genero} — {prompt[:50]}... (seed {seed}, alvo {duracao_final}s)")
        cmd = [str(venv_py), str(generate), prompt, str(BASE_DUR), str(base_wav),
               "--modelo", "facebook/musicgen-small", "--seed", str(seed), "--guidance", "3.0"]
        subprocess.run(cmd, check=True)

        print(f"   🔁 estendendo para {duracao_final}s ...")
        estender_audio(base_wav, final, duracao_final, args.formato)

        catalogo["trilhas"].append({
            "id": nome, "genero": genero, "prompt": prompt,
            "arquivo": str(final), "duracao_s": duracao_final,
            "seed": seed, "criado_em": datetime.now(timezone.utc).isoformat(),
        })
        CATALOGO.write_text(json.dumps(catalogo, ensure_ascii=False, indent=2))

        # base de 30s preservada em out/biblioteca/bases/ (usada pelo Clipador)

    print(f"\n🎉 Biblioteca concluída! {len(itens)} trilhas em {OUT_DIR}")
    print(f"   Catálogo: {CATALOGO}")


if __name__ == "__main__":
    main()
