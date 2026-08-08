#!/usr/bin/env python3
"""
🎛️ COMPARAR MODELOS — gera o MESMO prompt em vários modelos para comparar qualidade.

Uso:
    python comparar.py                                  # os 4 modelos
    python comparar.py --modelos small medium           # só alguns
    python comparar.py --prompt "synthwave 80s"        # prompt custom
    python comparar.py --duracao 30                     # base em segundos (padrão 30)
    python comparar.py --alvo 90                        # estende cada base até 90s

Saída: out/comparacao/<modelo>/base_<dur>s.wav (áudio puro) + trilha_<alvo>s.wav (estendida)
"""

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
OUT_DIR = SCRIPT_DIR / "out" / "comparacao"

MODELOS = {
    "small": "facebook/musicgen-small",
    "medium": "facebook/musicgen-medium",
    "stereo-small": "facebook/musicgen-stereo-small",
    "stereo-medium": "facebook/musicgen-stereo-medium",
}


def estender_audio(src, dst, alvo_s, crossfade=2.0):
    """Estende um áudio via loop com crossfade até ~alvo_s usando ffmpeg."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(src),
        "-t", str(alvo_s),
        "-af", f"acrossfade=d={crossfade}:c1=tri:c2=tri",
        "-c:a", "pcm_s16le", str(dst),
    ]
    subprocess.run(cmd, check=True, capture_output=True)


def main():
    p = argparse.ArgumentParser(description="Compara modelos MusicGen com o mesmo prompt")
    p.add_argument("--modelos", nargs="*", default=list(MODELOS),
                   help=f"modelos: {', '.join(MODELOS)}")
    p.add_argument("--prompt", default="Mellow lo-fi hip hop beat, 75 BPM, warm vinyl crackle, mellow electric piano chords, soft boom bap drums")
    p.add_argument("--duracao", type=int, default=30, help="duração da base (s)")
    p.add_argument("--alvo", type=int, default=90, help="estende até (s); 0 = não estende")
    p.add_argument("--seed", type=int, default=1)
    args = p.parse_args()

    venv_py = SCRIPT_DIR / ".venv" / "bin" / "python"
    generate = SCRIPT_DIR / "generate.py"

    for nome in args.modelos:
        modelo = MODELOS.get(nome)
        if not modelo:
            print(f"❌ modelo desconhecido: {nome}")
            continue
        base_dir = OUT_DIR / nome
        base_dir.mkdir(parents=True, exist_ok=True)
        base_wav = base_dir / f"base_{args.duracao}s.wav"
        trilha = base_dir / f"trilha_{args.alvo}s.wav"

        print(f"\n🎛️ Gerando com {modelo} ...")
        cmd = [str(venv_py), str(generate), args.prompt, str(args.duracao), str(base_wav),
               "--modelo", modelo, "--seed", str(args.seed), "--guidance", "3.0"]
        subprocess.run(cmd, check=True)

        if args.alvo and args.alvo > args.duracao:
            print(f"   🔁 Estendendo até {args.alvo}s ...")
            estender_audio(base_wav, trilha, args.alvo)
            print(f"   ✅ {trilha}")
        else:
            print(f"   ✅ {base_wav}")

    print("\n🎉 Comparação concluída! Ouça em: ", OUT_DIR)


if __name__ == "__main__":
    main()
