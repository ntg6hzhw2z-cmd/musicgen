#!/usr/bin/env python3
"""
📚 BIBLIOTECA DE TRILHAS — gera uma biblioteca de músicas de fundo (30s base)
usando MusicGen (small + fp16) no Apple Silicon, sem estourar a memoria.

Como funciona:
  1. Gera uma base de 30s com musicgen-small em fp16 (~1.2GB, rapido e leve)
  2. Se duracao > 30s, estende via ffmpeg (loop com fades + loudnorm)
  3. Salva em out/biblioteca/<genero>/ e registra tudo no catalogo.json

Uso:
    python biblioteca.py                          # gera 30s (default, sem loop)
    python biblioteca.py --modo-batch             # MODO RÁPIDO: carrega modelo 1x (recomendado)
    python biblioteca.py --genero lofi            # so um genero
    python biblioteca.py --quantos 5              # limita a 5 trilhas
    python biblioteca.py --duracao 100            # gera 30s + loop ate 100s
    python biblioteca.py --duracao 90-120         # duracao aleatoria no intervalo
    python biblioteca.py --seed-inicial 1000      # sementes sequenciais a partir de 1000
    python biblioteca.py --formato mp3            # salva mp3 (padrao: wav)

Edite prompts.txt para adicionar/remover trilhas.
"""

import argparse
import gc
import json
import os
import random
import re
import subprocess
import sys
import time
import torch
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


def formatar_tempo(segundos):
    """Formata segundos em HH:MM:SS."""
    h = int(segundos // 3600)
    m = int((segundos % 3600) // 60)
    s = int(segundos % 60)
    if h > 0:
        return f"{h}h{m:02d}m{s:02d}s"
    elif m > 0:
        return f"{m}m{s:02d}s"
    return f"{s}s"


def main():
    p = argparse.ArgumentParser(description="Gera biblioteca de trilhas de fundo com MusicGen")
    p.add_argument("--genero", default=None, help="filtra por genero (ex: lofi)")
    p.add_argument("--quantos", type=int, default=0, help="limita a N trilhas")
    p.add_argument("--duracao", default="30", help="duracao final: int ou 'min-max' (default 30)")
    p.add_argument("--seed-inicial", type=int, default=1000)
    p.add_argument("--formato", default="wav", choices=["wav", "mp3"])
    p.add_argument("--modo-batch", action="store_true",
                   help="MODO RAPIDO: carrega modelo 1x em memoria e gera tudo em processo (30%% mais rapido)")
    p.add_argument("--guidance", type=float, default=3.0, help="guidance scale (default 3.0)")
    args = p.parse_args()

    itens = ler_prompts()
    if args.genero:
        itens = [i for i in itens if i[0] == args.genero]
    if args.quantos:
        itens = itens[: args.quantos]

    if not itens:
        print("❌ nenhuma trilha encontrada em prompts.txt")
        sys.exit(1)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    catalogo = json.loads(CATALOGO.read_text()) if CATALOGO.exists() else {"trilhas": []}

    # ── Estatísticas para ETA ──
    tempos_geracao = []   # histórico de tempos de geração (s)
    tempos_extensao = []  # histórico de tempos de extensão (s)

    total = len(itens)
    print(f"📚 Biblioteca: {total} trilhas planejadas")
    print(f"   Saída:       {OUT_DIR}")
    print(f"   Duração:     {args.duracao}s")
    print(f"   Formato:     {args.formato}")
    print(f"   Modo:        {'⚡ BATCH (modelo 1x)' if args.modo_batch else '🛡️  seguro (subprocess)'}")
    print()

    # ── MODO BATCH: carrega modelo 1x ──
    model = processor = dev = sr = None
    if args.modo_batch:
        sys.path.insert(0, str(SCRIPT_DIR))
        import generate as gen_mod
        print("⏳ Carregando modelo facebook/musicgen-small (float16, mps)...")
        t_load = time.time()
        model, processor, dev, sr = gen_mod.load_model("facebook/musicgen-small", "float16", "mps")
        print(f"   ✓ modelo carregado em {time.time()-t_load:.1f}s")
        print()

    venv_py = SCRIPT_DIR / ".venv" / "bin" / "python"
    generate_script = SCRIPT_DIR / "generate.py"
    t_inicio = time.time()
    erros = 0

    for i, (genero, prompt) in enumerate(itens):
        seed = args.seed_inicial + i
        duracao_final = parse_duracao(args.duracao)
        nome = f"{genero}_{i+1:03d}"
        final = OUT_DIR / genero / f"{nome}.{args.formato}"
        if final.exists():
            print(f"⏭  [{i+1}/{total}] {nome} já existe — pulando")
            continue
        base_wav = OUT_DIR / "bases" / f"{nome}_30s.wav"

        # ── ETA ──
        if tempos_geracao:
            t_medio_gen = sum(tempos_geracao) / len(tempos_geracao)
            t_medio_ext = sum(tempos_extensao) / len(tempos_extensao) if tempos_extensao else 0
            faltam = total - i
            eta_s = faltam * (t_medio_gen + t_medio_ext)
            eta_str = formatar_tempo(eta_s)
            decorrido = formatar_tempo(time.time() - t_inicio)
        else:
            eta_str = "calculando..."
            decorrido = formatar_tempo(time.time() - t_inicio)

        print(f"\n🎵 [{i+1}/{total}] {genero} — {prompt[:60]}...")
        print(f"   seed={seed} | alvo={duracao_final}s | ⏱ decorrido={decorrido} | ETA={eta_str}")

        try:
            t0 = time.time()

            if args.modo_batch and model is not None:
                # ── GERAÇÃO IN-PROCESS (rápido) ──
                gen_mod.gerar_audio(model, processor, prompt, BASE_DUR, device=dev,
                                    guidance=args.guidance, temperature=1.0,
                                    seed=seed, out_file=str(base_wav))
            else:
                # ── GERAÇÃO VIA SUBPROCESS (seguro) ──
                cmd = [str(venv_py), str(generate_script), prompt, str(BASE_DUR), str(base_wav),
                       "--modelo", "facebook/musicgen-small", "--seed", str(seed),
                       "--guidance", str(args.guidance)]
                subprocess.run(cmd, check=True)

            t_gen = time.time() - t0
            tempos_geracao.append(t_gen)

            # ── EXTENSÃO via ffmpeg (só se duração > 30s) ──
            if duracao_final > BASE_DUR:
                print(f"   ✅ base gerada em {t_gen:.0f}s | 🔁 estendendo para {duracao_final}s...")
                t1 = time.time()
                estender_audio(base_wav, final, duracao_final, args.formato)
                t_ext = time.time() - t1
                tempos_extensao.append(t_ext)
                print(f"   ✅ estendido em {t_ext:.0f}s | 💾 {final.name}")
            else:
                # 30s: renomeia a base diretamente
                final.parent.mkdir(parents=True, exist_ok=True)
                base_wav.rename(final)
                print(f"   ✅ base gerada em {t_gen:.0f}s | 💾 {final.name} (30s)")

            catalogo["trilhas"].append({
                "id": nome, "genero": genero, "prompt": prompt,
                "arquivo": str(final), "duracao_s": duracao_final,
                "seed": seed, "criado_em": datetime.now(timezone.utc).isoformat(),
            })
            CATALOGO.write_text(json.dumps(catalogo, ensure_ascii=False, indent=2))

            # Limpa cache MPS a cada 3 tracks (evita acumulação sem overhead excessivo)
            if args.modo_batch and dev == "mps" and (i % 3 == 0):
                gc.collect()
                torch.mps.empty_cache()

        except Exception as e:
            erros += 1
            print(f"   ⚠️ ERRO: {e}")
            print(f"   ⏭ continuando para a próxima trilha...")
            continue

    # ── LIMPEZA FINAL ──
    if args.modo_batch and model is not None:
        del model, processor
        gc.collect()
        torch.mps.empty_cache()
        print("\n   🧹 cache MPS liberado")

    t_total = time.time() - t_inicio
    sucesso = total - erros
    print(f"\n{'='*60}")
    print(f"🎉 Biblioteca concluída!")
    print(f"   ✅ {sucesso}/{total} trilhas geradas em {formatar_tempo(t_total)}")
    if erros:
        print(f"   ⚠️ {erros} erros (verifique o log acima)")
    print(f"   📁 Saída:    {OUT_DIR}")
    print(f"   📋 Catálogo: {CATALOGO}")


if __name__ == "__main__":
    main()
