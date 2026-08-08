#!/usr/bin/env python3
"""
🎵 GERADOR DE POOL — gera uma biblioteca GRANDE de trilhas para o Clipador.

Estrategia (como as grandes bibliotecas fazem):
  - Carrega o modelo 1 UNICA VEZ (modo batch)
  - Para CADA prompt base, gera N variacoes com seeds diferentes
  - Cada variacao: base 30s (MP3) + loop 120s (MP3)

Uso:
    python gerar_pool.py                         # pool padrao (todas variacoes)
    python gerar_pool.py --variacoes 5           # 5 variacoes por prompt
    python gerar_pool.py --genero lofi           # so um genero
    python gerar_pool.py --quantos 3             # so os 3 primeiros prompts
    python gerar_pool.py --duracao 120           # duracao do loop (default 120)
    python gerar_pool.py --manter-wav            # salva base em wav tambem

Saida:
    out/pool/<genero>/<id>_base_30s.mp3     (base para clipes curtos)
    out/pool/<genero>/<id>_loop_120s.mp3    (loop para fundo longo)
    out/pool/catalogo.json                  (metadados p/ o Clipador)
"""
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
sys.path.insert(0, str(SCRIPT_DIR))

import generate as gen  # reusa load_model/gerar_audio (modelo carregado 1x)

OUT_DIR = SCRIPT_DIR / "out" / "pool"
CATALOGO = OUT_DIR / "catalogo.json"
PROMPTS_FILE = SCRIPT_DIR / "prompts.txt"

BASE_DUR = 30


def ler_prompts():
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


def estender_audio(src, dst, alvo_s, fade_out=4.0):
    dst.parent.mkdir(parents=True, exist_ok=True)
    ext = dst.suffix.lower()
    codec = "libmp3lame" if ext == ".mp3" else "pcm_s16le"
    af = f"afade=t=in:st=0:d=2, afade=t=out:st={alvo_s - fade_out}:d={fade_out}, loudnorm"
    cmd = ["ffmpeg", "-y", "-stream_loop", "-1", "-i", str(src),
           "-t", str(alvo_s), "-af", af, "-c:a", codec]
    if ext == ".mp3":
        cmd += ["-q:a", "2"]
    cmd.append(str(dst))
    subprocess.run(cmd, check=True, capture_output=True)


def salvar_mp3(wav_path, mp3_path):
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-i", str(wav_path), "-q:a", "2", str(mp3_path)],
                   check=True, capture_output=True)


def main():
    p = argparse.ArgumentParser(description="Gera pool grande de trilhas (batch, modelo 1x)")
    p.add_argument("--variacoes", type=int, default=4, help="variacoes por prompt (seeds diferentes)")
    p.add_argument("--genero", default=None)
    p.add_argument("--quantos", type=int, default=0, help="limita a N prompts")
    p.add_argument("--duracao", type=int, default=120, help="duracao do loop (s)")
    p.add_argument("--formato", default="mp3", choices=["mp3", "wav"])
    p.add_argument("--seed-inicial", type=int, default=1000)
    p.add_argument("--manter-wav", action="store_true", help="mantem a base wav temporaria")
    args = p.parse_args()

    itens = ler_prompts()
    if args.genero:
        itens = [i for i in itens if i[0] == args.genero]
    if args.quantos:
        itens = itens[: args.quantos]
    if not itens:
        print("❌ nenhum prompt encontrado")
        sys.exit(1)

    total = len(itens) * args.variacoes
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    catalogo = json.loads(CATALOGO.read_text()) if CATALOGO.exists() else {"trilhas": []}
    ja_tem = {t["id"] for t in catalogo["trilhas"]}

    print(f"🎵 Carregando modelo UMA vez... ({total} trilhas planejadas: {len(itens)} prompts x {args.variacoes} variacoes)")
    model, processor, dev, sr = gen.load_model("facebook/musicgen-small", "float16", "mps")

    t_start = time.time()
    feitas = 0
    for i, (genero, prompt) in enumerate(itens):
        for v in range(args.variacoes):
            seed = args.seed_inicial + i * 100 + v
            tid = f"{genero}_{i+1:03d}_v{v+1}"
            if tid in ja_tem:
                print(f"⏭ {tid} ja existe — pulando")
                continue

            base_wav = OUT_DIR / "tmp" / f"{tid}_base.wav"
            base_wav.parent.mkdir(parents=True, exist_ok=True)

            print(f"\n🎵 [{feitas+1}/{total}] {tid} — {prompt[:45]}... (seed {seed})")
            gen.gerar_audio(model, processor, prompt, BASE_DUR, device=dev,
                            guidance=3.0, temperature=1.0, seed=seed, out_file=str(base_wav))

            # Arquivos finais
            if args.formato == "mp3":
                base_final = OUT_DIR / genero / f"{tid}_base_30s.mp3"
                loop_final = OUT_DIR / genero / f"{tid}_loop_{args.duracao}s.mp3"
                salvar_mp3(base_wav, base_final)
                estender_audio(base_final, loop_final, args.duracao)
            else:
                base_final = OUT_DIR / genero / f"{tid}_base_30s.wav"
                loop_final = OUT_DIR / genero / f"{tid}_loop_{args.duracao}s.wav"
                base_wav.rename(base_final)
                estender_audio(base_final, loop_final, args.duracao)

            if not args.manter_wav and base_wav.exists():
                base_wav.unlink()

            catalogo["trilhas"].append({
                "id": tid, "genero": genero, "prompt": prompt,
                "base": str(base_final), "loop": str(loop_final),
                "duracao_loop_s": args.duracao, "seed": seed,
                "criado_em": datetime.now(timezone.utc).isoformat(),
            })
            CATALOGO.write_text(json.dumps(catalogo, ensure_ascii=False, indent=2))
            feitas += 1

    elapsed = time.time() - t_start
    print(f"\n🎉 Pool concluída! {feitas} trilhas em {elapsed/60:.1f} min")
    print(f"   Catálogo: {CATALOGO}")


if __name__ == "__main__":
    main()
