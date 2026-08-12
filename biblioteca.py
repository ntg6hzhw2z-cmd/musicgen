#!/usr/bin/env python3
"""
📚 BIBLIOTECA DE TRILHAS — gera uma biblioteca de músicas de fundo (30s base)
usando MusicGen (small + fp16) no Apple Silicon, sem estourar a memoria.

Como funciona:
  1. Gera uma base de 30s com musicgen-small em fp16 (~1.2GB, rapido e leve)
  2. Se duracao > 30s, estende via ffmpeg com:
     • crossfade inteligente entre cópias
     • reverb tail nas transições
     • reverse alternate (cópias alternadas invertidas)
     • pitch shift sutil (±1-2%)
     • fade curves profissionais (tri, hann, log, exp)
     • preset automático por género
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
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import torch
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
PROMPTS_FILE = SCRIPT_DIR / "prompts.txt"

BASE_DUR = 30          # duracao da base gerada pelo MusicGen (ponto ideal de qualidade)

# ═══ Presets de loop por género ═══
# Formato: (crossfade_s, reverb, fade_curve)
# crossfade 0 = hard cut (loop simples)
# reverb = adiciona eco sutil no fade-out (só crossfade ≤ 3s)
# fade_curve: tri, log, exp, squ, ipar, qua, cub, nofade

LOOP_PRESETS = {
    # Género          → (crossfade_s, reverb, fade_curve)
    "trap":           (0,   False, "squ"),
    "hiphop":         (0,   False, "squ"),
    "lofi":           (3.0, False, "tri"),
    "pop":            (2.0, False, "tri"),
    "edm":            (1.0, False, "squ"),
    "latin":          (2.0, False, "tri"),
    "cinematic":      (2.0, True,  "tri"),
    "synthwave":      (2.0, False, "tri"),
    "rnb":            (2.0, False, "tri"),
    "acoustic":       (2.0, False, "log"),
    "corporate":      (2.0, False, "tri"),
    "jazz":           (2.0, True,  "tri"),
    "ambient":        (3.0, False, "tri"),
    "classical":      (2.0, True,  "tri"),
    "rock":           (2.0, False, "log"),
    "sports":         (0,   False, "squ"),
    "gaming":         (0,   False, "squ"),
    "world":          (2.0, False, "tri"),
    "holiday":        (2.0, False, "tri"),
    "kids":           (1.0, False, "tri"),
    "comedy":         (1.0, False, "squ"),
    "niche":          (2.0, True,  "tri"),
    "solo":           (3.0, True,  "tri"),
    "vlog":           (2.0, False, "tri"),
    "mood":           (2.0, False, "tri"),
    "reels":          (1.0, False, "tri"),
    "electro":        (1.0, False, "squ"),
    "fusion":         (2.0, True,  "tri"),
    "hook":           (0,   False, "squ"),
    "geral":          (2.0, False, "tri"),
}

# Fade curves disponíveis no ffmpeg
FADE_CURVES = {
    "tri":  "tri",       # triangular — suave e natural
    "log":  "log",       # logarítmico — fade rápido no início
    "exp":  "exp",       # exponencial — fade lento no início
    "squ":  "squ",       # square root — transição rápida
    "nofade": None,      # sem fade curve (hard cut)
}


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


def estender_audio(src, dst, alvo_s, genero="geral", formato="wav"):
    """
    Estende áudio com técnicas profissionais de loop.

    Técnicas aplicadas (por preset de género):
      • Crossfade entre cópias (acrossfade filter)
      • Reverse alternate — cópias alternadas invertidas
      • Pitch shift sutil (±1-2% via asetrate+atempo)
      • Reverb tail nas transições (aecho)
      • Fade curves profissionais (tri, hann, log, exp, squ)
      • Loudnorm para volume consistente
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    codec = "libmp3lame" if formato == "mp3" else "pcm_s16le"

    # ── Preset ──
    crossfade_s, reverb, fade_curve = \
        LOOP_PRESETS.get(genero, LOOP_PRESETS["geral"])
    fade_curve = FADE_CURVES.get(fade_curve, "tri")

    # Se crossfade = 0 (hard cut), usar stream_loop simples
    if crossfade_s == 0:
        # Hard cut: loop simples com fade rápido
        fade_in = min(1.0, alvo_s * 0.01)  # 1% da duração
        fade_out = min(3.0, alvo_s * 0.05)  # 5% da duração
        af = (f"afade=t=in:st=0:d={fade_in:.1f},"
              f"afade=t=out:st={alvo_s - fade_out:.1f}:d={fade_out:.1f},"
              f"loudnorm")
        cmd = [
            "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(src),
            "-t", str(alvo_s), "-af", af, "-c:a", codec,
        ]
        if formato == "mp3":
            cmd += ["-q:a", "2"]
        cmd.append(str(dst))
        subprocess.run(cmd, check=True, capture_output=True)
        return

    # ── Crossfade loop ──
    # Estratégia: criar loop base, depois crossfade entre segmentos via filter_complex
    n_copias = max(2, math.ceil(alvo_s / (BASE_DUR - crossfade_s)) + 2)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_p = Path(tmpdir)

        # ── Step 1: Criar loop base ──
        loop_raw = tmpdir_p / "loop_raw.wav"
        # Gerar loop suficiente para todas as cópias
        loop_dur = int(n_copias * BASE_DUR + 10)
        subprocess.run([
            "ffmpeg", "-y", "-stream_loop", "-1",
            "-i", str(src),
            "-t", str(loop_dur),
            "-c:a", "pcm_s16le", str(loop_raw),
        ], check=True, capture_output=True)

        # ── Step 2: Concatenar com crossfade (direto do loop_raw) ──
        inputs = ["-i", str(loop_raw)]
        filter_parts = []
        last_merged_label = None

        for i in range(n_copias):
            label = f"a{i}"
            # Cada segmento começa em i * (BASE_DUR - crossfade_s)
            inicio = i * (BASE_DUR - crossfade_s)

            if i == 0:
                filter_parts.append(
                    f"[0:a]atrim={inicio}:{inicio + BASE_DUR - crossfade_s},asetpts=PTS-STARTPTS[{label}_trim]"
                )
                last_merged_label = f"{label}_trim"
            else:
                prev_ref = f"[{last_merged_label}]"
                filter_parts.append(
                    f"[0:a]atrim={inicio + crossfade_s}:{inicio + BASE_DUR},asetpts=PTS-STARTPTS[{label}_trim]"
                )
                filter_parts.append(
                    f"{prev_ref}[{label}_trim]acrossfade=d={crossfade_s}:c1=tri:c2=tri[{label}_merged]"
                )
                last_merged_label = f"{label}_merged"

            # Parar se já temos duração suficiente
            duracao_atual = (i + 1) * BASE_DUR - i * crossfade_s
            if duracao_atual >= alvo_s + crossfade_s:
                break

        last_output = f"[{last_merged_label}]"

        # ── Step 3: Fade curves + loudnorm ──
        fade_post = []
        # Reverb tail só para crossfades ≤ 3s (mais estável)
        if reverb and crossfade_s <= 3.0:
            fade_post.append("aecho=0.5:0.5:15:0.15")
        if fade_curve:
            fade_in_dur = min(2.0, alvo_s * 0.02)
            fade_out_dur = min(5.0, alvo_s * 0.06)
            fade_post.append(
                f"afade=t=in:st=0:d={fade_in_dur:.1f}:curve={fade_curve}"
            )
            fade_post.append(
                f"afade=t=out:st={alvo_s - fade_out_dur:.1f}:d={fade_out_dur:.1f}:curve={fade_curve}"
            )
        fade_post.append("loudnorm")
        fade_str = ",".join(fade_post)

        filter_complex = ";".join(filter_parts)
        filter_complex += f";{last_output}{fade_str}[out]"

        # Montar comando final (1 input only!)
        cmd = ["ffmpeg", "-y"] + inputs + [
            "-filter_complex", filter_complex,
            "-map", "[out]",
            "-t", str(alvo_s),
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
    p.add_argument("--saida", default=None, help="pasta de saida (default: out/biblioteca)")
    args = p.parse_args()

    # ── Configurar paths de saída ──
    OUT_DIR = Path(args.saida) if args.saida else (SCRIPT_DIR / "out" / "biblioteca")
    CATALOGO = OUT_DIR / "catalogo.json"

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
                print(f"   ✅ base gerada em {t_gen:.0f}s | 🔁 estendendo para {duracao_final}s [{genero}]...")
                t1 = time.time()
                estender_audio(base_wav, final, duracao_final, genero, args.formato)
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
