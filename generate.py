#!/usr/bin/env python3
"""
MusicGen (Meta) generator via HuggingFace transformers.
Otimizado para Apple Silicon (MPS) com memória baixa:
  - default: musicgen-small + float16 (~1.2GB de pesos)
  - low_cpu_mem_usage + limpeza de cache MPS
  - seed para reproduzir o mesmo resultado

Uso:
    python generate.py "prompt" 30 minha_musica.wav
    python generate.py "prompt" 30 out.wav --guidance 3.0 --temperature 1.0 --seed 42

Variaveis de ambiente:
    MUSICGEN_MODEL      (default: facebook/musicgen-small)
    DUR                 segundos
    DTYPE               float16 (default) | float32
    MUSICGEN_GUIDANCE   default 3.0
    TEMPERATURE         default 1.0
    SEED                default 0
    MUSICGEN_MEM_FRACTION  fração da memória unificada que o MPS pode reservar
                          (default 0.5 => ~6.4GB no Mac de 16GB). Menor = Activity Monitor
                          mostra menos, mas se for baixo demais a geração pode falhar.
    TOKENS_PER_SEC      calibracao tokens/segundo (default 50 => 30s ~= 1500)
"""

import os
import sys
import subprocess
import time
import gc
import warnings
import argparse
from pathlib import Path

warnings.filterwarnings("ignore")

import torch
import numpy as np
from scipy.io import wavfile
from transformers import MusicgenProcessor, MusicgenForConditionalGeneration

# ---------------------------------------------------------------- util ---
def load_model(model_name=None, dtype_str=None, device=None):
    """Carrega modelo + processor. Retorna (model, processor, device, sample_rate)."""
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    model_name = model_name or os.environ.get("MUSICGEN_MODEL", "facebook/musicgen-small")
    dtype_str = dtype_str or os.environ.get("DTYPE", "float16")

    if device:
        dev = device
    else:
        dev = os.environ.get("MUSICGEN_DEVICE", "")
        if not dev:
            dev = "mps" if torch.backends.mps.is_available() else ("cuda" if torch.cuda.is_available() else "cpu")

    dtype = torch.float16 if dtype_str.lower() == "float16" else torch.float32

    # 🧠 Limita a reserva de memória unificada do MPS. Sem isso, o Metal reserva
    # até ~18GB (o que o Activity Monitor mostra) embora o modelo use só ~1.5GB.
    if dev == "mps":
        frac = float(os.environ.get("MUSICGEN_MEM_FRACTION", "0.5"))
        torch.mps.set_per_process_memory_fraction(frac)
        print(f"   🧠 Memória MPS limitada a {frac:.0%} da recomendada (~{torch.mps.recommended_max_memory()*frac/1e9:.1f}GB)", flush=True)

    print(f"⏳ Carregando {model_name} ({dtype_str}, {dev})...", flush=True)
    t0 = time.time()
    model = MusicgenForConditionalGeneration.from_pretrained(
        model_name, dtype=dtype, low_cpu_mem_usage=True
    )
    model = model.to(dev)
    processor = MusicgenProcessor.from_pretrained(model_name)
    sr = model.config.audio_encoder.sampling_rate
    n_params = sum(p.numel() for p in model.parameters()) / 1e6
    print(f"   ✓ modelo carregado em {time.time()-t0:.1f}s ({n_params:.0f}M params)", flush=True)
    return model, processor, dev, sr


def gerar_audio(model, processor, prompt, duracao_s, device="mps",
                guidance=3.0, temperature=1.0, seed=0, out_file=None,
                tps=None):
    """Gera N segundos de audio e salva WAV 16-bit. Retorna (out_file, dur_real_s)."""
    sr = model.config.audio_encoder.sampling_rate
    tokens_per_sec = tps or float(os.environ.get("TOKENS_PER_SEC", "50"))
    max_new_tokens = int(duracao_s * tokens_per_sec)

    # Reproducibilidade
    torch.manual_seed(seed)
    np.random.seed(seed)

    print(f"🎼 Gerando '{prompt[:60]}...' ({duracao_s}s, guidance={guidance}, temp={temperature}, seed={seed})", flush=True)
    t0 = time.time()

    inputs = processor(text=[prompt], padding=True, return_tensors="pt")
    inputs = {k: v.to(device) for k, v in inputs.items()}

    audio_values = model.generate(
        **inputs,
        max_new_tokens=max_new_tokens,
        guidance_scale=guidance,
        do_sample=True,
        temperature=temperature,
    )
    audio = audio_values[0, 0].cpu().float().numpy()
    dur_real = len(audio) / sr
    print(f"   ✓ gerado em {time.time()-t0:.1f}s ({dur_real:.1f}s de áudio)", flush=True)

    if out_file:
        out_path = Path(out_file)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        audio_16 = np.clip(audio, -1.0, 1.0)
        audio_16 = (audio_16 * 32767.0).astype(np.int16)
        wavfile.write(str(out_path), sr, audio_16)
        print(f"   💾 salvo em {out_path}", flush=True)
    return out_file, dur_real


def main():
    p = argparse.ArgumentParser(description="MusicGen (Meta) — gera música a partir de prompt")
    p.add_argument("prompt", help="descrição da música")
    p.add_argument("duracao", type=float, nargs="?", default=None, help="duração em segundos")
    p.add_argument("saida", nargs="?", default=None, help="arquivo .wav de saída (default: out/<timestamp>.wav)")
    p.add_argument("--modelo", default=os.environ.get("MUSICGEN_MODEL", "facebook/musicgen-small"))
    p.add_argument("--dtype", default=os.environ.get("DTYPE", "float16"), choices=["float16", "float32"])
    p.add_argument("--device", default=None, help="mps | cuda | cpu (default: auto)")
    p.add_argument("--guidance", type=float, default=float(os.environ.get("MUSICGEN_GUIDANCE", "3.0")))
    p.add_argument("--temperature", type=float, default=float(os.environ.get("TEMPERATURE", "1.0")))
    p.add_argument("--seed", type=int, default=int(os.environ.get("SEED", "0")))
    p.add_argument("--tps", type=float, default=None, help="tokens por segundo (default 50)")
    p.add_argument("--loop", type=int, default=0,
                   help="apos gerar a base, estende via ffmpeg (loop com fades) ate N segundos")
    p.add_argument("--fade-out", type=float, default=4.0, help="duracao do fade out no loop (s)")
    args = p.parse_args()

    duracao = args.duracao if args.duracao is not None else float(os.environ.get("DUR", "30"))
    out_file = args.saida
    if not out_file:
        out_dir = Path(__file__).parent / "out"
        out_dir.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        out_file = str(out_dir / f"musica_{ts}.wav")

    model, processor, dev, sr = load_model(args.modelo, args.dtype, args.device)
    try:
        gerar_audio(model, processor, args.prompt, duracao, device=dev,
                    guidance=args.guidance, temperature=args.temperature,
                    seed=args.seed, out_file=out_file, tps=args.tps)

        # ── LOOP AUTOMATICO: estende a base ate N segundos via ffmpeg ──
        if args.loop and args.loop > duracao:
            if not os.path.exists(out_file):
                print("   ⚠ --loop: base nao gerada, pulando extensao", flush=True)
            else:
                ext = Path(out_file).suffix
                base = str(out_file)
                final = str(Path(out_file).with_suffix("")) + f"_loop{args.loop}s" + ext
                # mesmo codec da base (wav -> pcm_s16le; mp3 -> libmp3lame)
                codec = "pcm_s16le" if ext == ".wav" else "libmp3lame"
                af = f"afade=t=in:st=0:d=2, afade=t=out:st={args.loop - args.fade_out}:d={args.fade_out}, loudnorm"
                cmd = ["ffmpeg", "-y", "-stream_loop", "-1", "-i", out_file,
                       "-t", str(args.loop), "-af", af, "-c:a", codec]
                if ext == ".mp3":
                    cmd += ["-q:a", "2"]
                cmd.append(final)
                print(f"   🔁 Estendendo base {duracao:.0f}s -> loop {args.loop}s (ffmpeg)...", flush=True)
                subprocess.run(cmd, check=True, capture_output=True)
                print(f"   💾 trilha final: {final}", flush=True)
    finally:
        # libera memória MPS para o próximo uso
        gc.collect()
        if dev == "mps":
            torch.mps.empty_cache()
        print("   🧹 cache MPS liberado", flush=True)


if __name__ == "__main__":
    main()
