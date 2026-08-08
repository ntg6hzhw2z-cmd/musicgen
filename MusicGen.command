#!/bin/bash
cd "/Volumes/SSD_Joy/MEUS_PROJETOS/MusicGen"
source .venv/bin/activate
export HF_HOME=/Volumes/SSD_Joy/hf_cache/huggingface
export HUGGINGFACE_HUB_CACHE=/Volumes/SSD_Joy/hf_cache/huggingface/hub
python musicgen_gui.py
