#!/usr/bin/env python3
"""
📋 CATÁLOGO DE TRILHAS — Módulo de catalogação inteligente para a biblioteca MusicGen.

Funcionalidades:
  • Extração automática de tags: BPM, mood, key, uso, instrumentos
  • Sistema de rating (1-5 estrelas) com notas
  • Filtros avançados: género, mood, BPM, rating, uso, texto
  • Exportação CSV
  • Script interativo de avaliação (ouvir + classificar)
  • Pronto para importar como módulo no futuro CLIPADOR

Uso como módulo:
    from catalogo import carregar_catalogo, enriquecer_catalogo, filtrar, exportar_csv

    cat = carregar_catalogo()
    cat = enriquecer_catalogo(cat, verbose=True)
    resultados = filtrar(cat, genero="trap", mood="dark", bpm_min=120, bpm_max=150)
    exportar_csv(resultados, "minhas_trilhas.csv")

Uso como script:
    python catalogo.py                    # enriquece o catálogo com tags
    python catalogo.py --avaliar          # modo interativo de rating
    python catalogo.py --filtrar trap     # filtra por género
    python catalogo.py --export           # exporta para CSV
    python catalogo.py --stats            # estatísticas do catálogo
"""

import argparse
import csv
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# ── Constantes ────────────────────────────────────────────────────────────

SCRIPT_DIR = Path(__file__).parent
CATALOGO_PATH = SCRIPT_DIR / "out" / "biblioteca" / "catalogo.json"

# ── Tabelas de classificação ──────────────────────────────────────────────

# Mapeamento de palavras-chave → mood
MOOD_MAP = {
    # Energéticos
    "dark": ["dark", "aggressive", "angry", "gritty", "menacing", "ominous", "intense",
             "heavy", "distorted", "raw", "sinister", "tense", "rage", "fury", "brutal",
             "horror", "creepy", "eerie", "haunted", "supernatural"],
    "energetic": ["energetic", "energia", "upbeat", "driving", "pump", "power", "powerful",
                  "explosive", "festival", "anthem", "hype", "banger", "fire"],
    "happy": ["happy", "cheerful", "joy", "fun", "playful", "bright", "sunny", "bouncy",
              "feel-good", "feel good", "positive", "optimistic", "whimsical", "silly",
              "colorful", "party", "celebration", "festive", "dance", "groovy"],
    "confident": ["confident", "boss", "assertive", "bold", "swagger", "cool", "strong",
                  "determined", "victory", "triumphant", "heroic", "epic", "majestic"],
    "inspiring": ["inspiring", "inspirational", "motivational", "uplifting", "hopeful",
                  "hope", "new beginning", "empowerment", "achievement"],

    # Calmos
    "calm": ["calm", "peaceful", "serene", "gentle", "soft", "soothing", "tranquil",
             "quiet", "still", "meditative", "mindful", "zen", "slow", "ambient"],
    "dreamy": ["dreamy", "ethereal", "floating", "airy", "cloud", "heavenly", "angelic",
               "celestial", "cosmic", "space", "zero gravity", "weightless"],
    "sad": ["sad", "melancholic", "melancholy", "sorrow", "tears", "crying", "rainy",
            "lonely", "blue", "bittersweet", "saudade", "solitude", "heartbreak"],
    "romantic": ["romantic", "love", "tender", "intimate", "candlelight", "sensual",
                 "passionate", "candlelit", "bedroom", "valentine", "wedding"],
    "mysterious": ["mysterious", "curious", "investigation", "detective", "noir",
                   "spy", "espionage", "intrigue", "secret", "suspense", "enigma"],
    "tense": ["tense", "anxious", "anxiety", "suspenseful", "dread", "fear",
              "panic", "urgency", "countdown", "heart racing", "survival"],

    # Neutros
    "nostalgic": ["nostalgic", "nostalgia", "retro", "vintage", "old", "memories",
                  "throwback", "reminisce", "warm memories", "childhood"],
    "neutral": ["neutral", "background", "professional", "clean", "minimal", "subtle",
                "informative", "balanced", "ambient"],
    "quirky": ["quirky", "odd", "unusual", "offbeat", "weird", "experimental",
               "avant-garde", "abstract", "glitchy", "chaotic"],
}


# Mapeamento de palavras-chave → uso/contexto
USO_MAP = {
    "gaming": ["gaming", "game", "montage", "boss battle", "dungeon", "esports",
               "platformer", "stream", "gameplay", "retro game", "pixel art"],
    "vlog": ["vlog", "daily", "routine", "lifestyle", "day in my life", "grwm",
             "room tour", "morning", "night routine", "pack with me"],
    "social_media": ["tiktok", "reels", "shorts", "viral", "transition", "hook",
                     "dance challenge", "trend", "photo dump", "slideshow"],
    "fitness": ["workout", "fitness", "gym", "training", "running", "hiit",
                "boxing", "exercise", "sport", "yoga", "marathon"],
    "cooking": ["cooking", "food", "recipe", "kitchen", "baking", "coffee",
                 "espresso", "foodie", "tasty"],
    "travel": ["travel", "adventure", "exploration", "drone", "road trip", "journey",
               "vacation", "tropical", "beach", "destination", "passport"],
    "tech": ["tech", "unboxing", "review", "startup", "innovation", "futuristic",
             "digital", "product", "tutorial", "explainer", "code"],
    "fashion": ["fashion", "beauty", "makeup", "haul", "style", "runway", "outfit",
                "glamour", "model", "luxury", "aesthetic"],
    "corporate": ["corporate", "business", "presentation", "b2b", "annual report",
                  "branding", "startup", "office", "conference"],
    "film": ["cinematic", "film", "documentary", "movie", "trailer", "score",
             "storytelling", "drama", "opening", "credits", "scene"],
    "podcast": ["podcast", "talk show", "radio", "interview", "intro", "outro"],
    "meditation": ["meditation", "spa", "sleep", "relaxation", "healing", "yoga",
                   "breath", "binaural", "432hz", "theta", "mindfulness"],
    "study": ["study", "focus", "concentrate", "library", "productive", "reading"],
    "nature": ["nature", "forest", "ocean", "rain", "wildlife", "garden", "planet",
               "earth", "landscape", "animal"],
    "party": ["party", "club", "dance", "festival", "rave", "celebration", "carnival",
              "fiesta", "nightclub", "dj"],
}


# Mapeamento de palavras → instrumentos
INSTRUMENT_MAP = {
    "piano": ["piano", "keyboard", "rhodes", "electric piano", "grand piano"],
    "guitar": ["guitar", "acoustic guitar", "electric guitar", "nylon guitar",
               "fingerpicked", "strummed", "slide guitar", "baroque guitar"],
    "bass": ["bass", "808", "sub bass", "bassline", "walking bass", "slap bass",
             "double bass", "guitarrón"],
    "drums": ["drums", "beat", "kick", "snare", "hi-hat", "percussion", "trap drums",
              "boom bap", "four on the floor", "breakbeat", "drum machine"],
    "strings": ["strings", "violin", "viola", "cello", "orchestra", "string quartet",
                "chamber", "orchestral"],
    "brass": ["brass", "trumpet", "saxophone", "sax", "trombone", "horn", "tuba",
              "fanfare", "big band"],
    "synth": ["synth", "pad", "arp", "arpeggio", "supersaw", "lead", "analog",
              "modular", "electronic", "chiptune", "8-bit"],
    "voice": ["voice", "choir", "chant", "vocal", "chanting", "whisper", "singing"],
    "woodwinds": ["flute", "clarinet", "oboe", "bassoon", "woodwind", "whistle",
                  "pan flute", "shakuhachi", "tin whistle"],
    "world": ["sitar", "tabla", "oud", "koto", "gamelan", "didgeridoo", "djembe",
              "marimba", "handpan", "hang drum", "balalaika", "charango"],
    "folk": ["banjo", "mandolin", "accordion", "harmonica", "fiddle", "ukulele",
             "bagpipe", "bouzouki"],
}


def extrair_tags(prompt: str) -> dict:
    """
    Extrai tags estruturadas de um prompt textual.

    Retorna:
        {
            "bpm": int or None,
            "moods": [str],
            "usos": [str],
            "key": "minor" | "major" | None,
            "instrumentos": [str],
            "tags_livres": [str],  # palavras descritivas adicionais
        }
    """
    prompt_lower = prompt.lower()

    # ── BPM ──
    bpm_match = re.search(r"(\d{2,3})\s*bpm", prompt_lower)
    bpm = int(bpm_match.group(1)) if bpm_match else None

    # ── Mood ──
    moods = []
    for mood, keywords in MOOD_MAP.items():
        if any(kw in prompt_lower for kw in keywords):
            moods.append(mood)

    # ── Uso ──
    usos = []
    for uso, keywords in USO_MAP.items():
        if any(kw in prompt_lower for kw in keywords):
            usos.append(uso)

    # ── Key (modo) ──
    key = None
    if any(w in prompt_lower for w in ["minor", "minor key", "dark scale"]):
        key = "minor"
    if any(w in prompt_lower for w in ["major", "major key", "bright scale"]):
        key = "major"

    # ── Instrumentos ──
    instrumentos = []
    for inst, keywords in INSTRUMENT_MAP.items():
        if any(kw in prompt_lower for kw in keywords):
            instrumentos.append(inst)

    # ── Tags livres (palavras descritivas não classificadas) ──
    # Extrai palavras entre vírgulas que não caíram nas categorias acima
    todas_classificadas = set()
    for kw_list in MOOD_MAP.values():
        todas_classificadas.update(kw_list)
    for kw_list in USO_MAP.values():
        todas_classificadas.update(kw_list)
    for kw_list in INSTRUMENT_MAP.values():
        todas_classificadas.update(kw_list)

    # Pega palavras após a última vírgula ou palavras isoladas
    partes = [p.strip().lower() for p in prompt.split(",")]
    tags_livres = []
    stop_words = {"beat", "bpm", "a", "the", "and", "or", "for", "with", "in", "of",
                  "to", "is", "it", "style", "feel", "vibe", "music", "song", "track"}
    for parte in partes:
        palavras = parte.split()
        for palavra in palavras:
            word_clean = palavra.strip(".-+")
            if (len(word_clean) > 3
                    and word_clean not in todas_classificadas
                    and word_clean not in stop_words
                    and not word_clean.isdigit()):
                tags_livres.append(word_clean)

    return {
        "bpm": bpm,
        "moods": list(dict.fromkeys(moods)),   # unique, preserve order
        "usos": list(dict.fromkeys(usos)),
        "key": key,
        "instrumentos": list(dict.fromkeys(instrumentos)),
        "tags_livres": list(dict.fromkeys(tags_livres)),
    }


# ── Catálogo CRUD ──────────────────────────────────────────────────────────


def carregar_catalogo(path: Path | str = CATALOGO_PATH) -> dict:
    """Carrega o catálogo do JSON. Retorna dict com chave 'trilhas'."""
    path = Path(path)
    if not path.exists():
        return {"trilhas": []}
    return json.loads(path.read_text(encoding="utf-8"))


def salvar_catalogo(catalogo: dict, path: Path | str = CATALOGO_PATH):
    """Salva o catálogo no JSON."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(catalogo, ensure_ascii=False, indent=2))


def enriquecer_catalogo(catalogo: dict = None, salvar: bool = True,
                        path: Path | str = CATALOGO_PATH,
                        force: bool = False, verbose: bool = False) -> dict:
    """
    Adiciona tags automáticas a todas as trilhas do catálogo.
    Só processa trilhas que ainda não têm 'tags' (ou todas se force=True).

    Retorna o catálogo enriquecido.
    """
    if catalogo is None:
        catalogo = carregar_catalogo(path)

    adicionadas = 0
    atualizadas = 0
    for trilha in catalogo.get("trilhas", []):
        if "tags" not in trilha:
            trilha["tags"] = extrair_tags(trilha.get("prompt", ""))
            adicionadas += 1
        elif force:
            trilha["tags"] = extrair_tags(trilha.get("prompt", ""))
            atualizadas += 1

    # Garantir campo rating existe
    for trilha in catalogo.get("trilhas", []):
        if "rating" not in trilha:
            trilha["rating"] = None
        if "notas" not in trilha:
            trilha["notas"] = ""

    if salvar:
        salvar_catalogo(catalogo, path)

    if verbose:
        msg = f"✅ Tags: {adicionadas} novas"
        if atualizadas:
            msg += f", {atualizadas} atualizadas"
        print(msg)
    return catalogo


def avaliar_trilha(id_trilha: str, rating: int, notas: str = "",
                   path: Path | str = CATALOGO_PATH):
    """Define o rating (1-5) de uma trilha específica.
    Levanta ValueError se o id não for encontrado."""
    catalogo = carregar_catalogo(path)
    encontrada = False
    for trilha in catalogo.get("trilhas", []):
        if trilha["id"] == id_trilha:
            trilha["rating"] = max(1, min(5, rating))
            trilha["notas"] = notas
            trilha["avaliado_em"] = datetime.now(timezone.utc).isoformat()
            encontrada = True
            break
    if not encontrada:
        raise ValueError(f"Trilha '{id_trilha}' não encontrada no catálogo")
    salvar_catalogo(catalogo, path)


# ── Filtros ────────────────────────────────────────────────────────────────


def filtrar(catalogo: dict,
            genero: str = None,
            mood: str = None,
            bpm_min: int = None,
            bpm_max: int = None,
            uso: str = None,
            rating_min: int = None,
            key: str = None,
            texto: str = None,
            apenas_avaliadas: bool = False) -> list:
    """
    Filtra as trilhas do catálogo.

    Args:
        catalogo: dict com chave 'trilhas'
        genero: filtra por género exato
        mood: filtra por mood nas tags (ex: 'dark', 'happy')
        bpm_min, bpm_max: range de BPM
        uso: filtra por uso (ex: 'gaming', 'vlog')
        rating_min: rating mínimo (1-5)
        key: 'minor' ou 'major'
        texto: busca livre no prompt
        apenas_avaliadas: só retorna trilhas com rating definido

    Returns:
        Lista de trilhas que satisfazem todos os filtros.
    """
    results = []
    for trilha in catalogo.get("trilhas", []):
        # Género
        if genero and trilha.get("genero") != genero:
            continue

        # Tags
        tags = trilha.get("tags", {})

        # BPM
        if bpm_min is not None or bpm_max is not None:
            bpm_val = tags.get("bpm")
            if bpm_val is None:
                continue
            if bpm_min is not None and bpm_val < bpm_min:
                continue
            if bpm_max is not None and bpm_val > bpm_max:
                continue

        # Mood
        if mood and mood not in tags.get("moods", []):
            continue

        # Uso
        if uso and uso not in tags.get("usos", []):
            continue

        # Key
        if key and tags.get("key") != key:
            continue

        # Rating
        if rating_min is not None:
            r = trilha.get("rating")
            if r is None or r < rating_min:
                continue

        # Apenas avaliadas
        if apenas_avaliadas and trilha.get("rating") is None:
            continue

        # Texto livre
        if texto:
            prompt_lower = trilha.get("prompt", "").lower()
            if texto.lower() not in prompt_lower:
                continue

        results.append(trilha)

    return results


# ── Exportação ─────────────────────────────────────────────────────────────


def exportar_csv(resultados: list, path: str):
    """
    Exporta uma lista de trilhas para CSV.

    Colunas: id, genero, prompt, bpm, moods, usos, key, instrumentos,
             rating, notas, duracao_s, arquivo
    """
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "id", "genero", "prompt", "bpm", "moods", "usos", "key",
            "instrumentos", "rating", "notas", "duracao_s", "arquivo"
        ])
        for t in resultados:
            tags = t.get("tags", {})
            writer.writerow([
                t.get("id", ""),
                t.get("genero", ""),
                t.get("prompt", ""),
                tags.get("bpm", ""),
                ", ".join(tags.get("moods", [])),
                ", ".join(tags.get("usos", [])),
                tags.get("key", "") or "",
                ", ".join(tags.get("instrumentos", [])),
                t.get("rating", "") or "",
                t.get("notas", ""),
                t.get("duracao_s", ""),
                t.get("arquivo", ""),
            ])
    print(f"✅ Exportado para: {path}")


# ── Estatísticas ───────────────────────────────────────────────────────────


def estatisticas(catalogo: dict) -> dict:
    """Retorna estatísticas resumidas do catálogo."""
    trilhas = catalogo.get("trilhas", [])
    total = len(trilhas)

    # Contagem por género
    generos = {}
    for t in trilhas:
        g = t.get("genero", "?")
        generos[g] = generos.get(g, 0) + 1

    # Contagem por mood
    moods = {}
    for t in trilhas:
        for m in t.get("tags", {}).get("moods", []):
            moods[m] = moods.get(m, 0) + 1

    # Contagem por uso
    usos = {}
    for t in trilhas:
        for u in t.get("tags", {}).get("usos", []):
            usos[u] = usos.get(u, 0) + 1

    # BPM stats
    bpms = [t.get("tags", {}).get("bpm") for t in trilhas
            if t.get("tags", {}).get("bpm")]
    bpm_stats = {}
    if bpms:
        bpm_stats = {
            "min": min(bpms),
            "max": max(bpms),
            "media": round(sum(bpms) / len(bpms), 1),
        }

    # Rating stats
    ratings = [t.get("rating") for t in trilhas if t.get("rating") is not None]
    avaliadas = len(ratings)
    rating_stats = {
        "avaliadas": avaliadas,
        "pendentes": total - avaliadas,
    }
    if ratings:
        rating_stats["media"] = round(sum(ratings) / len(ratings), 1)
        rating_stats["distribuicao"] = {
            str(i): ratings.count(i) for i in range(1, 6)
        }

    return {
        "total": total,
        "generos": generos,
        "moods": moods,
        "usos": usos,
        "bpm": bpm_stats,
        "rating": rating_stats,
    }


def print_estatisticas(catalogo: dict):
    """Imprime estatísticas formatadas no terminal."""
    stats = estatisticas(catalogo)
    print(f"\n{'='*60}")
    print(f"📊 ESTATÍSTICAS DO CATÁLOGO")
    print(f"{'='*60}")
    print(f"  Total de trilhas: {stats['total']}")

    print(f"\n  📁 Por género:")
    for g, c in sorted(stats["generos"].items(), key=lambda x: -x[1]):
        barra = "█" * min(c, 30)
        print(f"    {g:<15} {c:>3}  {barra}")

    print(f"\n  🎭 Por mood:")
    for m, c in sorted(stats["moods"].items(), key=lambda x: -x[1]):
        print(f"    {m:<15} {c:>3}")

    print(f"\n  🎯 Por uso:")
    for u, c in sorted(stats["usos"].items(), key=lambda x: -x[1]):
        print(f"    {u:<15} {c:>3}")

    if stats["bpm"]:
        b = stats["bpm"]
        print(f"\n  🎵 BPM: {b['min']}–{b['max']} (média: {b['media']})")

    r = stats["rating"]
    print(f"\n  ⭐ Rating:")
    print(f"    Avaliadas: {r['avaliadas']} | Pendentes: {r['pendentes']}")
    if "media" in r:
        print(f"    Média: {r['media']}/5")
    if "distribuicao" in r:
        print(f"    Distribuição: {r['distribuicao']}")
    print()


# ── Auto-Rating ────────────────────────────────────────────────────────────

# BPM ideal por género (range onde o género tipicamente funciona melhor)
BPM_IDEAL = {
    "trap": (120, 155),     "hiphop": (75, 100),    "lofi": (65, 90),
    "pop": (95, 130),       "edm": (110, 150),      "latin": (60, 130),
    "cinematic": (50, 130), "synthwave": (85, 115), "rnb": (65, 120),
    "acoustic": (75, 140),  "corporate": (90, 120), "jazz": (60, 180),
    "ambient": (40, 85),    "classical": (50, 120), "rock": (70, 180),
    "sports": (120, 155),   "gaming": (130, 170),   "world": (50, 120),
    "holiday": (70, 130),   "kids": (100, 130),     "comedy": (100, 135),
    "niche": (50, 122),     "vlog": (70, 130),      "mood": (50, 155),
    "reels": (95, 135),     "solo": (50, 100),      "fusion": (65, 130),
    "hook": (90, 130),      "electro": (115, 130),
}

# Géneros nicho/raros — bónus de originalidade
GENEROS_NICHO = {"niche", "fusion", "solo", "electro", "comedy", "kids", "world"}

# Moods "premium" — indicam prompts bem direcionados
MOODS_PREMIUM = {"nostalgic", "dreamy", "romantic", "mysterious", "confident", "inspiring"}


def calcular_auto_rating(trilha: dict) -> tuple:
    """
    Calcula um rating automático de 1-5 baseado em heurísticas.

    Retorna (rating, explicacao) onde explicacao é uma string detalhando a pontuação.
    """
    prompt = trilha.get("prompt", "")
    genero = trilha.get("genero", "")
    tags = trilha.get("tags", {})
    bpm = tags.get("bpm")
    moods = tags.get("moods", [])
    usos = tags.get("usos", [])
    instrumentos = tags.get("instrumentos", [])
    key = tags.get("key")

    score = 0.0
    detalhes = []

    # ── 1. Consistência BPM (0–2.0 pts) ──
    if bpm and genero in BPM_IDEAL:
        bpm_min, bpm_max = BPM_IDEAL[genero]
        if bpm_min <= bpm <= bpm_max:
            # Dentro do range ideal: 2.0 pts
            score += 2.0
            detalhes.append(f"BPM={bpm} ✅ no range {genero} ({bpm_min}-{bpm_max}) → +2.0")
        else:
            # Fora do range mas próximo: pontuação parcial
            centro = (bpm_min + bpm_max) / 2
            distancia = abs(bpm - centro)
            tolerancia = (bpm_max - bpm_min) / 2 + 30  # margem extra
            if distancia <= tolerancia:
                pts = round(2.0 * (1 - distancia / tolerancia), 1)
                score += pts
                detalhes.append(f"BPM={bpm} ⚠️ fora do range {genero} → +{pts}")
            else:
                detalhes.append(f"BPM={bpm} ❌ muito fora do range {genero} → +0")
    elif bpm:
        # Género sem range definido: 1.0 pt (neutro)
        score += 1.0
        detalhes.append(f"BPM={bpm} (género sem range) → +1.0")
    else:
        detalhes.append("BPM ausente → +0")

    # ── 2. Riqueza de tags (0–1.5 pts) ──
    n_moods = len(moods)
    n_usos = len(usos)
    n_inst = min(len(instrumentos), 4)
    riqueza = (n_moods * 0.3 + n_usos * 0.3 + n_inst * 0.2)
    riqueza = min(riqueza, 1.5)
    score += riqueza
    if riqueza > 0:
        detalhes.append(f"Tags: {n_moods}m {n_usos}u {n_inst}i → +{round(riqueza,1)}")

    # ── 3. Especificidade do prompt (0–1.5 pts) ──
    # Prompt mais longo e com vírgulas → mais específico
    partes = [p.strip() for p in prompt.split(",") if p.strip()]
    n_partes = len(partes)
    palavras = prompt.split()
    n_palavras = len(palavras)

    # Premia prompts com 5+ vírgulas (detalhados) e 15+ palavras
    especificidade = 0.0
    if n_partes >= 8:
        especificidade += 0.8
    elif n_partes >= 5:
        especificidade += 0.5
    elif n_partes >= 3:
        especificidade += 0.3

    if n_palavras >= 20:
        especificidade += 0.5
    elif n_palavras >= 12:
        especificidade += 0.3

    # Bónus por ter key definida
    if key:
        especificidade += 0.2

    especificidade = min(especificidade, 1.5)
    score += especificidade
    if especificidade > 0:
        detalhes.append(f"Especificidade: {n_partes} partes, {n_palavras} palavras → +{round(especificidade,1)}")

    # ── 4. Originalidade (0–0.5 pts) ──
    bonus = 0.0
    if genero in GENEROS_NICHO:
        bonus += 0.3
    if any(m in MOODS_PREMIUM for m in moods):
        bonus += 0.2
    bonus = min(bonus, 0.5)
    score += bonus
    if bonus > 0:
        detalhes.append(f"Originalidade (nicho/premium) → +{bonus}")

    # ── Arredondar para 1-5 ──
    rating = round(score)
    rating = max(1, min(5, rating))

    explicacao = " | ".join(detalhes)
    return rating, round(score, 1), explicacao


def auto_rating(catalogo: dict = None, salvar: bool = True,
                path: Path | str = CATALOGO_PATH,
                verbose: bool = True) -> dict:
    """
    Atribui rating automático a todas as trilhas do catálogo.
    Só avalia trilhas que ainda não têm rating manual (notas vazias).

    Retorna o catálogo atualizado.
    """
    if catalogo is None:
        catalogo = carregar_catalogo(path)

    avaliadas = 0
    distribuicao = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}

    for trilha in catalogo.get("trilhas", []):
        # Só auto-avalia se ainda não tem rating OU se foi auto-avaliado antes
        if trilha.get("rating") is None or not trilha.get("notas"):
            rating, score, explicacao = calcular_auto_rating(trilha)
            trilha["rating"] = rating
            trilha["notas"] = f"[AUTO] score={score}: {explicacao}"
            trilha["avaliado_em"] = datetime.now(timezone.utc).isoformat()
            avaliadas += 1
            distribuicao[rating] = distribuicao.get(rating, 0) + 1

    if salvar:
        salvar_catalogo(catalogo, path)

    if verbose:
        print(f"✅ Auto-rating: {avaliadas} trilhas avaliadas")
        print(f"   ⭐ Distribuição: {distribuicao}")

    return catalogo


def modo_avaliar(catalogo: dict, path: Path | str = CATALOGO_PATH):
    """
    Modo interativo: toca cada trilha e pede rating 1-5.
    Usa afplay (macOS) para tocar o áudio.
    """
    trilhas = catalogo.get("trilhas", [])
    pendentes = [t for t in trilhas if t.get("rating") is None]

    if not pendentes:
        print("✅ Todas as trilhas já foram avaliadas!")
        return

    print(f"\n🎧 MODO AVALIAÇÃO — {len(pendentes)} trilhas pendentes")
    print("   [1-5] rating  [s] skip  [p] pausa  [q] sair\n")

    idx = 0
    while idx < len(pendentes):
        t = pendentes[idx]
        arquivo = t.get("arquivo", "")
        genero = t.get("genero", "")
        prompt = t.get("prompt", "")
        tags = t.get("tags", {})

        print(f"\n── [{idx+1}/{len(pendentes)}] {t['id']} ──")
        print(f"   🎵 {genero} | {prompt}")
        bpm = tags.get("bpm")
        if bpm:
            print(f"   🏷 BPM={bpm} | Moods={tags.get('moods',[])} | Usos={tags.get('usos',[])}")

        # Tocar o áudio
        if arquivo and os.path.exists(arquivo):
            print("   🔊 A tocar...")
            proc = subprocess.Popen(["afplay", arquivo],
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        else:
            print(f"   ⚠️ Arquivo não encontrado: {arquivo}")
            proc = None

        # Input do utilizador
        resp = input("   ⭐ Rating [1-5 / s=skip / q=sair]: ").strip().lower()

        # Parar áudio
        if proc:
            proc.terminate()
            proc.wait()

        if resp == "q":
            print("👋 A sair...")
            break
        elif resp == "s":
            idx += 1
            continue
        elif resp == "p":
            input("   ⏸ Pausa. Enter para continuar...")
            continue
        elif resp in ("1", "2", "3", "4", "5"):
            rating = int(resp)
            notas = input("   📝 Notas (opcional): ").strip()
            avaliar_trilha(t["id"], rating, notas, path)
            print(f"   ✅ {t['id']} → {rating}⭐")
            idx += 1
        else:
            print("   ⚠️ Inválido. Usa 1-5, s, p, ou q.")

    print(f"\n🎉 Avaliação concluída! {len(pendentes) - idx} pendentes restantes.")


# ── CLI ────────────────────────────────────────────────────────────────────


def main():
    p = argparse.ArgumentParser(
        description="📋 Catálogo de trilhas — tags, rating, filtros, exportação")
    p.add_argument("--enriquecer", action="store_true",
                   help="Adiciona tags automáticas a todas as trilhas")
    p.add_argument("--force", action="store_true",
                   help="Força re-extração de tags (mesmo se já existirem)")
    p.add_argument("--auto-rate", action="store_true",
                   help="Atribui rating automático por heurísticas (1-5)")
    p.add_argument("--avaliar", action="store_true",
                   help="Modo interativo de avaliação (rating 1-5)")
    p.add_argument("--filtrar", type=str, default=None,
                   help="Filtra por género (ex: trap, lofi)")
    p.add_argument("--mood", type=str, default=None,
                   help="Filtra por mood (ex: dark, happy, calm)")
    p.add_argument("--uso", type=str, default=None,
                   help="Filtra por uso (ex: gaming, vlog)")
    p.add_argument("--bpm-min", type=int, default=None)
    p.add_argument("--bpm-max", type=int, default=None)
    p.add_argument("--rating-min", type=int, default=None)
    p.add_argument("--key", type=str, default=None, choices=["minor", "major"])
    p.add_argument("--texto", type=str, default=None,
                   help="Busca texto livre no prompt")
    p.add_argument("--apenas-avaliadas", action="store_true",
                   help="Só mostra trilhas com rating")
    p.add_argument("--export", type=str, default=None,
                   help="Exporta resultados para CSV (path)")
    p.add_argument("--stats", action="store_true",
                   help="Mostra estatísticas do catálogo")
    args = p.parse_args()

    # Carrega e enriquece
    cat = carregar_catalogo()
    cat = enriquecer_catalogo(cat, force=args.force, verbose=True)

    # Estatísticas
    if args.stats:
        print_estatisticas(cat)

    # Auto-rating
    if args.auto_rate:
        cat = auto_rating(cat, verbose=True)
        print_estatisticas(cat)
        return

    # Avaliação interativa
    if args.avaliar:
        modo_avaliar(cat)
        return

    # Filtro
    if args.filtrar or args.mood or args.uso or args.bpm_min or args.bpm_max \
            or args.rating_min or args.key or args.texto or args.apenas_avaliadas:
        resultados = filtrar(
            cat,
            genero=args.filtrar,
            mood=args.mood,
            bpm_min=args.bpm_min,
            bpm_max=args.bpm_max,
            uso=args.uso,
            rating_min=args.rating_min,
            key=args.key,
            texto=args.texto,
            apenas_avaliadas=args.apenas_avaliadas,
        )
        print(f"\n🔍 {len(resultados)} trilhas encontradas:\n")
        for t in resultados:
            tags = t.get("tags", {})
            bpm_str = f" [{tags.get('bpm','?')}BPM]" if tags.get("bpm") else ""
            rating_str = f" {'⭐'*t['rating']}" if t.get("rating") else ""
            moods = ", ".join(tags.get("moods", []))
            usos = ", ".join(tags.get("usos", []))
            print(f"  {t['id']:<15} | {t.get('genero','?'):<12} {bpm_str}"
                  f" | {moods:<25} | {usos}{rating_str}")
            print(f"    {t.get('prompt','')[:100]}")

        if args.export:
            exportar_csv(resultados, args.export)
        return

    # Export standalone (exporta tudo)
    if args.export and not (args.filtrar or args.mood or args.uso or args.bpm_min 
                            or args.bpm_max or args.rating_min or args.key 
                            or args.texto or args.apenas_avaliadas):
        exportar_csv(cat["trilhas"], args.export)
        return

    # Default: se nenhum argumento, mostra resumo
    tem_acao = any([args.stats, args.avaliar, args.filtrar, args.mood, args.uso,
                    args.enriquecer, args.export])
    if not tem_acao:
        print("📋 Catálogo enriquecido. Usa --stats, --avaliar, --filtrar, --export.")
        print(f"   Trilhas no catálogo: {len(cat.get('trilhas',[]))}")
        print(f"   Com tags: {sum(1 for t in cat.get('trilhas',[]) if 'tags' in t)}")
        print(f"   Avaliadas: {sum(1 for t in cat.get('trilhas',[]) if t.get('rating'))}")


if __name__ == "__main__":
    main()
