"""
image_generator.py
Visuel de post LinkedIn Optifin Data (Pillow), même style que la couverture des carrousels.

Format : 1080 x 1350 (4:5 portrait, occupe le plus de place dans le fil mobile)
  - Fond clair, chiffre clé en très grand, phrase de sens, affirmation du post
  - Portrait d'Amine en bas à droite (avatar.png à la racine du projet)
  - Police Inter, palette Ocean Breeze

Le contenu (chiffre, légende, affirmation) est extrait du post validé via Claude.
Fallback sans LLM si l'appel échoue.
"""

import io
import json
import logging
import re
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

try:
    from config import BRAND_NAME, BRAND_TAGLINE
except ImportError:
    BRAND_NAME, BRAND_TAGLINE = "Amine Ouardi", "Pilotage financier et outils sur mesure pour les PME"

BASE_DIR = Path(__file__).parent
FONTS_DIR = BASE_DIR / "fonts"
AVATAR_PATH = BASE_DIR / "avatar.png"

# ─── Palette Ocean Breeze ────────────────────────────────────────────────────
INK = (47, 72, 88)          # 2F4858
PRIMARY = (51, 102, 153)    # 336699
SECONDARY = (134, 187, 216) # 86BBD8
ACCENT = (158, 228, 147)    # 9EE493
BG = (245, 247, 249)        # F5F7F9
MUTED = (107, 123, 135)     # 6B7B87
WHITE = (255, 255, 255)

W, H = 1080, 1350

# Contenu du dernier visuel généré (sert de titre au document PDF sur LinkedIn)
LAST_VISUAL: dict = {}
M = 80

_FONTS = {
    "regular": "Inter-Regular.ttf",
    "medium": "Inter-Medium.ttf",
    "semibold": "Inter-SemiBold.ttf",
    "bold": "Inter-Bold.ttf",
    "black": "Inter-ExtraBold.ttf",
}
_FALLBACKS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",
]


def _font(kind: str, size: int):
    from PIL import ImageFont
    for path in [FONTS_DIR / _FONTS[kind], *_FALLBACKS]:
        try:
            return ImageFont.truetype(str(path), size)
        except (IOError, OSError):
            continue
    return ImageFont.load_default()


def _kicker_for_theme(theme: str) -> str:
    """Repli si Claude ne fournit pas de bandeau (le bandeau suit normalement le sujet du post)."""
    if theme and "IA" in theme:
        return "IA ET AGENTS IA"
    if theme and "EC" in theme:
        return "CABINETS D'EXPERTISE COMPTABLE"
    return "PILOTAGE DE PME"


# ─── Contenu du visuel ───────────────────────────────────────────────────────

def _extract_visual_content(post_content: str) -> Optional[dict]:
    """Demande à Claude le chiffre clé, sa légende et l'affirmation du visuel."""
    try:
        from anthropic import Anthropic
        from config import ANTHROPIC_API_KEY, CLAUDE_MODEL

        client = Anthropic(api_key=ANTHROPIC_API_KEY)
        # Format en lignes étiquetées plutôt que JSON : une apostrophe ou des guillemets
        # dans la phrase ne peuvent plus casser la lecture de la réponse.
        system = """Tu prépares le visuel qui accompagne un post LinkedIn, à partir du texte du post.
Réponds avec EXACTEMENT ces 4 lignes, chacune sur une seule ligne, rien d'autre :
KICKER: 2 à 3 mots sur le sujet du post (ex : Trésorerie · Relevés bancaires)
TITRE: LE PROBLÈME du lecteur, tel qu'il le vit, en une phrase qui l'accroche, 75 caractères max (ex : Vous découvrez vos découverts trois semaines trop tard)
CHIFFRE: le chiffre qui prouve le problème, 10 caractères max (ex : 3 semaines, 32 800 €, J+15), ou vide
LEGENDE: ce que mesure ce chiffre, 60 caractères max (ex : d'avance pour voir venir un découvert), ou vide
RÈGLES :
- TITRE décrit le problème ou son coût, jamais la solution ni un conseil. Le lecteur doit s'y reconnaître.
- Pas de point final au TITRE.
- Uniquement des chiffres présents dans le post, jamais un chiffre inventé.
- Vouvoiement, zéro jargon technique, aucun tiret cadratin, aucun emoji, jamais "PME type" ni "cabinet type"."""
        keys = {"KICKER": "kicker", "TITRE": "title", "CHIFFRE": "figure", "LEGENDE": "figure_label", "LÉGENDE": "figure_label"}
        for attempt in (1, 2):
            resp = client.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=4096,
                system=system,
                messages=[{"role": "user", "content": f"Post :\n\n{post_content}"}],
            )
            raw = "".join(b.text for b in resp.content if b.type == "text").strip()
            data = {}
            for line in raw.splitlines():
                m = re.match(r"\s*\**\s*([A-ZÉ]+)\s*\**\s*:\s*(.*)$", line)
                if m and m.group(1) in keys:
                    data[keys[m.group(1)]] = m.group(2).strip().strip('"«» *').replace("—", "-")
            if data.get("title"):
                data["title"] = data["title"].rstrip(". ")
                if data.get("figure", "").lower() in ("vide", "aucun", "-", "none"):
                    data["figure"], data["figure_label"] = "", ""
                # Garde-fou : le chiffre doit figurer dans le post (jamais de calcul ni d'invention)
                digits = re.sub(r"\D", "", data.get("figure", ""))
                if digits and digits not in re.sub(r"\D", "", post_content.replace(" ", "")):
                    logger.info(f"Chiffre absent du post, retiré du visuel : {data['figure']}")
                    data["figure"], data["figure_label"] = "", ""
                return {k: data.get(k, "") for k in ("kicker", "figure", "figure_label", "title")}
            logger.warning(f"Réponse visuel illisible (essai {attempt}) : {raw[:300]!r}")
        return None
    except Exception as e:
        logger.warning(f"Extraction visuel échouée : {e}")
        return None


def _fallback_content(post_content: str, theme: str) -> dict:
    """Sans LLM : la première phrase du post devient l'affirmation."""
    words = [w for w in post_content.replace("\n", " ").split() if not w.startswith("#")]
    text = " ".join(words)
    for sep in (".", "!", "?"):
        idx = text.find(sep)
        if 20 < idx < 110:
            text = text[: idx + 1]
            break
    else:
        text = text[:100]
    m = re.search(r"\d[\d\s,.]*\s?(?:h\b|heures?|jours?|semaines?|mois|ans?|%|k€|€)", post_content)
    figure = m.group(0).strip() if m and len(m.group(0).strip()) <= 12 else ""
    return {"kicker": _kicker_for_theme(theme), "figure": figure, "figure_label": "",
            "title": text.rstrip(". ")}


# ─── Rendu ───────────────────────────────────────────────────────────────────

def _wrap(draw, text, font, max_w):
    lines, cur = [], ""
    for w in str(text).split():
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _fit(draw, text, kind, start, minimum, max_w, max_lines):
    size = start
    while size > minimum and len(_wrap(draw, text, _font(kind, size), max_w)) > max_lines:
        size -= 2
    return size


def _block(draw, text, x, y, font, lead, fill, max_w, max_lines):
    for ln in _wrap(draw, text, font, max_w)[:max_lines]:
        draw.text((x, y), ln, font=font, fill=fill)
        y += lead
    return y


def generate_post_image(theme: str, post_content: str = "") -> bytes:
    """Génère le visuel 1080x1350 à partir du post validé. Retourne des octets PNG."""
    from PIL import Image, ImageDraw

    data = _extract_visual_content(post_content) if post_content else None
    if not data:
        data = _fallback_content(post_content or theme, theme)
    LAST_VISUAL.clear()
    LAST_VISUAL.update(data)

    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    # Portrait sur grand cercle bleu clair, en bas à droite
    col_w = W - 2 * M
    if AVATAR_PATH.exists():
        try:
            d.ellipse([W - 240 - 350, H - 300 - 350, W - 240 + 350, H - 300 + 350], fill=SECONDARY)
            av = Image.open(AVATAR_PATH).convert("RGBA")
            av = av.crop((0, 0, av.width, int(av.height * 0.58)))
            disp_h = 680
            av = av.resize((int(av.width * disp_h / av.height), disp_h), Image.LANCZOS)
            img.paste(av, (W - av.width - 12, H - disp_h), av)
            col_w = 470
        except Exception as e:
            logger.warning(f"Avatar non intégré : {e}")

    # En-tête
    d.text((M, 64), (data.get("kicker") or _kicker_for_theme(theme)).upper(),
           font=_font("semibold", 22), fill=PRIMARY)

    # 1. Le problème : l'élément le plus gros, pleine largeur, au-dessus du portrait
    size = _fit(d, data["title"], "black", 88, 54, W - 2 * M, 4)
    lead = int(size * 1.14)
    y = _block(d, data["title"], M, 128, _font("black", size), lead, INK, W - 2 * M, 4)

    # 2. Le chiffre : la preuve, en appui, dans la colonne de gauche
    if data.get("figure"):
        y = max(y + 40, 600)
        fs = _fit(d, data["figure"], "black", 92, 56, col_w - 40, 1)
        d.text((M + 36, y), data["figure"], font=_font("black", fs), fill=PRIMARY)
        end = y + int(fs * 1.12)
        if data.get("figure_label"):
            end = _block(d, data["figure_label"], M + 36, end, _font("semibold", 32), 42, INK, col_w - 40, 3)
        # Trait vert : exactement à la hauteur du chiffre et de sa légende
        d.rectangle([M, y + 14, M + 8, end - 4], fill=ACCENT)

    # Étiquette nom
    d.rounded_rectangle([M, H - 236, M + 440, H - 132], radius=20, fill=INK)
    d.text((M + 32, H - 214), BRAND_NAME, font=_font("bold", 30), fill=WHITE)
    from carousel_generator import tagline_for
    tagline = tagline_for(theme)
    d.text((M + 32, H - 172), tagline, font=_font("regular", 22), fill=ACCENT)
    d.text((M, H - 80), "Optifin Data", font=_font("semibold", 24), fill=PRIMARY)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    logger.info(f"Visuel généré ({buf.tell() // 1024} KB) | thème : {theme}")
    return buf.getvalue()
