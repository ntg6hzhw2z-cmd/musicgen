#!/usr/bin/env python3
"""
MusicGen GUI – interface gráfica simples para o MusicGen.
Uso: python musicgen_gui.py
"""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import subprocess
import os
import threading
import sys
import time

# ── Caminhos ──────────────────────────────────────────────────────────
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
GENERATE = os.path.join(SCRIPT_DIR, "generate.py")
OUT_DIR  = os.path.join(SCRIPT_DIR, "out")

# ── Estado ────────────────────────────────────────────────────────────
class State:
    last_file: str = ""
    running   = False

state = State()

# ── UI ────────────────────────────────────────────────────────────────
root = tk.Tk()
root.title("MusicGen – Gerador de Música (Meta)")
root.resizable(True, True)

# Prompt
ttk.Label(root, text="Prompt da música:").grid(row=0, column=0, sticky="w", padx=8, pady=(10,2))
prompt_var = tk.StringVar(value="Synthwave retro 80s, neon lights, upbeat")
prompt_entry = ttk.Entry(root, textvariable=prompt_var, width=55)
prompt_entry.grid(row=1, column=0, columnspan=4, padx=8, sticky="ew")

# Duração
ttk.Label(root, text="Duração (s):").grid(row=2, column=0, sticky="w", padx=8, pady=(8,2))
dur_var = tk.IntVar(value=30)
dur_spin = ttk.Spinbox(root, from_=1, to=120, width=5, textvariable=dur_var)
dur_spin.grid(row=2, column=1, sticky="w", padx=8)

# Modelo
ttk.Label(root, text="Modelo:").grid(row=2, column=2, sticky="w", padx=(8,0))
model_var = tk.StringVar(value="facebook/musicgen-small")  # seguro p/ 16GB: small + fp16
model_combo = ttk.Combobox(root, textvariable=model_var, state="readonly", width=30,
                           values=["facebook/musicgen-small",
                                   "facebook/musicgen-medium",
                                   "facebook/musicgen-large"])
model_combo.grid(row=2, column=3, sticky="w", padx=8)

# Advanced controls
ttk.Label(root, text="Guidance Scale:").grid(row=3, column=0, sticky="w", padx=8)
guidance_var = tk.DoubleVar(value=3.0)
guidance_slider = ttk.Scale(root, from_=1.0, to=10.0, orient="horizontal", variable=guidance_var, length=150)
guidance_slider.grid(row=3, column=1, sticky="ew", padx=8)

ttk.Label(root, text="Temperature:").grid(row=3, column=2, sticky="w", padx=(8,0))
temp_var = tk.DoubleVar(value=1.0)
temp_slider = ttk.Scale(root, from_=0.1, to=2.0, orient="horizontal", variable=temp_var, length=150)
temp_slider.grid(row=3, column=3, sticky="ew", padx=8)

# Seed (reproduzibilidade)
ttk.Label(root, text="Seed:").grid(row=4, column=0, sticky="w", padx=8, pady=(8,2))
seed_var = tk.IntVar(value=0)
seed_entry = ttk.Entry(root, textvariable=seed_var, width=10)
seed_entry.grid(row=4, column=1, sticky="w", padx=8)

# ── Lógica ────────────────────────────────────────────────────────────
def run_generation():
    if state.running:
        return
    prompt = prompt_var.get().strip()
    if not prompt:
        messagebox.showwarning("Atenção", "Digite um prompt.")
        return
    state.running = True
    gerar_btn.config(state="disabled")
    log_text.config(state="normal")
    log_text.delete("1.0", tk.END)
    log_text.insert(tk.END, "⏳ Iniciando geração...\n")
    log_text.config(state="disabled")
    threading.Thread(target=_generate_worker, args=(prompt,), daemon=True).start()


def _generate_worker(prompt):
    try:
        dur = int(dur_var.get())
        modelo = model_var.get()
        guidance = float(guidance_var.get())
        temp = float(temp_var.get())
        seed = int(seed_var.get())
        os.makedirs(OUT_DIR, exist_ok=True)
        out_file = os.path.join(OUT_DIR, time.strftime("musica_%Y%m%d_%H%M%S.wav"))

        cmd = [sys.executable, GENERATE, prompt, str(dur), out_file,
               "--modelo", modelo, "--guidance", str(guidance),
               "--temperature", str(temp), "--seed", str(seed)]

        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, bufsize=1)
        for line in proc.stdout:
            _append_log(line.rstrip())
        proc.wait()

        if os.path.exists(out_file) and os.path.getsize(out_file) > 1000:
            state.last_file = out_file
            _append_log(f"\n✅ Música gerada: {out_file}")
            _append_log(f"   Abrir pasta: {OUT_DIR}")
        else:
            _append_log("\n❌ Falha na geração (arquivo não criado). Veja o log acima.")
    except Exception as e:
        _append_log(f"\n❌ Erro: {e}")
    finally:
        state.running = False
        root.after(0, lambda: gerar_btn.config(state="normal"))


def _append_log(msg):
    def _do():
        log_text.config(state="normal")
        log_text.insert(tk.END, msg + "\n")
        log_text.see(tk.END)
        log_text.config(state="disabled")
    root.after(0, _do)


def abrir_pasta():
    folder = OUT_DIR
    if state.last_file:
        folder = os.path.dirname(state.last_file)
    os.makedirs(folder, exist_ok=True)
    subprocess.Popen(["open", folder])


# ── Botões / Log ──────────────────────────────────────────────────────
gerar_btn = ttk.Button(root, text="🎵 Gerar Música", command=run_generation)
gerar_btn.grid(row=5, column=0, columnspan=2, sticky="ew", padx=8, pady=12)

abrir_btn = ttk.Button(root, text="📂 Abrir pasta out", command=abrir_pasta)
abrir_btn.grid(row=5, column=2, columnspan=2, sticky="ew", padx=8, pady=12)

log_frame = ttk.Frame(root)
log_frame.grid(row=6, column=0, columnspan=4, sticky="nsew", padx=8, pady=(0, 10))
log_text = tk.Text(log_frame, height=12, width=80, state="disabled", wrap="word")
scroll = ttk.Scrollbar(log_frame, orient="vertical", command=log_text.yview)
log_text.configure(yscrollcommand=scroll.set)
log_text.pack(side="left", fill="both", expand=True)
scroll.pack(side="right", fill="y")

root.columnconfigure(0, weight=1)
root.rowconfigure(6, weight=1)

if __name__ == "__main__":
    root.mainloop()
