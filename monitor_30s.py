#!/usr/bin/env python3
"""
Monitor de geração MusicGen - Gera 30s e mata o processo se ultrapassar 16 GB.
"""
import subprocess, os, time, sys, threading

PROJECT = "/Volumes/SSD_Joy/MEUS_PROJETOS/MusicGen"
VENV_PY = os.path.join(PROJECT, ".venv/bin/python")
GENERATE = os.path.join(PROJECT, "generate.py")
OUTPUT = os.path.join(PROJECT, "out", "30s_test.wav")
LOG = os.path.join(PROJECT, "out", "30s_test.log")

CMD = [
    VENV_PY, GENERATE,
    "synthwave ambient chill 30 seconds",
    "30",
    "--guidance", "1.0",
    "--dtype", "float16",
    "--device", "mps",
    "--output", OUTPUT
]

MAX_MB = 16384  # 16 GB
proc_handle = [None]
killed = [False]
peak_mem = [0.0]

def monitor_mem():
    while proc_handle[0] is not None and proc_handle[0].poll() is None:
        try:
            out = subprocess.check_output(
                ["ps", "-o", "rss=", "-p", str(proc_handle[0].pid)]
            ).decode().strip()
            rss_kb = int(out)
            rss_mb = rss_kb / 1024
            if rss_mb > peak_mem[0]:
                peak_mem[0] = rss_mb
            if rss_mb > MAX_MB:
                print(f"[MONITOR] 💥 Memória {rss_mb:.0f}MB > {MAX_MB}MB — matando processo!", flush=True)
                proc_handle[0].kill()
                killed[0] = True
                break
        except Exception:
            pass
        time.sleep(2)

def main():
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    print(f"[MONITOR] Rodando: {' '.join(CMD)}", flush=True)
    print(f"[MONITOR] Limite: {MAX_MB} MB. Monitorando memória...", flush=True)
    t0 = time.time()
    proc = subprocess.Popen(CMD, stdout=open(LOG, "w"), stderr=subprocess.STDOUT)
    proc_handle[0] = proc
    mt = threading.Thread(target=monitor_mem, daemon=True)
    mt.start()
    rc = proc.wait()
    elapsed = time.time() - t0

    print(f"[MONITOR] Exit code: {rc} | tempo: {elapsed:.0f}s | pico de memória: {peak_mem[0]:.0f} MB", flush=True)
    if killed[0]:
        print("[MONITOR] ⚠️ Processo foi morto por exceder memória.", flush=True)
    elif os.path.exists(OUTPUT):
        size_mb = os.path.getsize(OUTPUT) / 1e6
        print(f"[MONITOR] ✅ Áudio gerado: {OUTPUT} ({size_mb:.1f} MB)", flush=True)
    else:
        print("[MONITOR] ❌ Nenhum arquivo gerado. Veja o log:", LOG, flush=True)

if __name__ == "__main__":
    main()
