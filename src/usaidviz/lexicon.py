"""Lexique d'attention : transparent, falsifiable, modifiable.

Chaque catégorie est un ensemble de motifs pondérés. L'indice d'un document
n'est PAS un verdict : c'est une aide à la priorisation de lecture. Chaque
point d'indice est rattaché à un extrait visible dans l'interface.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

# catégorie -> (libellé, poids, motifs regex insensibles à la casse)
CATEGORIES: dict[str, tuple[str, float, list[str]]] = {
    "moderation": (
        "Modération / signalement de contenu",
        2.0,
        [
            r"trusted (?:flagger|partner)s?",
            r"content moderation",
            r"take-?downs?",
            r"escalation (?:channel|path)s?",
            r"\bdemot(?:e|ed|ion)\b",
            r"remov(?:e|al of) (?:content|posts?|accounts?)",
            r"\bflag(?:ged|ging)? (?:content|posts?|accounts?)",
            r"authoritative content",
        ],
    ),
    "plateformes": (
        "Coordination avec les plateformes",
        1.0,
        [
            r"\bmeta\b", r"facebook", r"instagram", r"whatsapp", r"youtube",
            r"\bgoogle\b", r"\btwitter\b", r"tiktok", r"telegram",
            r"\bmicrosoft\b",
        ],
    ),
    "politique": (
        "Processus politique / élections",
        2.0,
        [
            r"\belections?\b", r"electoral", r"political part(?:y|ies)",
            r"\bopposition\b", r"regime", r"democratic openings?",
            r"\bcoup\b", r"backsliding", r"\bparliament\w*",
            r"civil society", r"\bcampaign\b",
        ],
    ),
    "discretion": (
        "Discrétion / sensibilité / contentieux",
        3.0,
        [
            r"off the record", r"do not forward", r"not for (?:public|external)",
            r"hill sensitivit\w+", r"\bscrutiny\b", r"litigation",
            r"(?:not|no) (?:a )?(?:press )?readout", r"low[- ]profile",
            r"\bsensitiv\w+\b", r"quietly", r"\bFOIA\b", r"personal (?:e-?mail|account)",
            r"\bsupreme court\b", r"\bdeniab\w+", r"attribution",
            r"don'?t (?:put|write) (?:this )?in (?:writing|email)",
        ],
    ),
    "financement": (
        "Financement / programmes",
        1.5,
        [
            r"\bfund(?:s|ed|ing)?\b", r"\bgrants?\b", r"\$\s?\d[\d,.]*\s?(?:m|k|million|billion)?",
            r"\bRDMA\b", r"cooperative agreement", r"\bsubaward\w*",
            r"concept note", r"\bbudget\b",
        ],
    ),
    "securite_etat": (
        "Liens appareil sécuritaire / diplomatique",
        1.5,
        [
            r"global engagement center", r"\bGEC\b", r"\bCISA\b", r"\bFBI\b",
            r"\bNSC\b", r"white house", r"state department", r"department of state",
            r"\bDoD\b", r"\bintelligence\b", r"\bIPC\b",
        ],
    ),
}

# Orgs extraites pour le graphe (nom canonique -> motifs)
ORGS: dict[str, list[str]] = {
    "Meta/Facebook": [r"\bmeta\b", r"facebook", r"instagram", r"whatsapp"],
    "Google/YouTube": [r"\bgoogle\b", r"youtube"],
    "Twitter/X": [r"\btwitter\b"],
    "TikTok": [r"tiktok"],
    "Microsoft": [r"\bmicrosoft\b"],
    "Telegram": [r"telegram"],
    "Internews": [r"internews"],
    "Département d'État": [r"state department", r"department of state"],
    "Global Engagement Center": [r"global engagement center", r"\bGEC\b"],
    "CISA": [r"\bCISA\b"],
    "FBI": [r"\bFBI\b"],
    "Maison-Blanche / NSC": [r"white house", r"\bNSC\b"],
    "NED": [r"national endowment for democracy", r"\bNED\b"],
    "Stanford Internet Observatory": [r"stanford internet observatory"],
    "Atlantic Council / DFRLab": [r"atlantic council", r"dfrlab"],
    "Graphika": [r"graphika"],
    "Open Society": [r"open society"],
    "Congrès (Hill)": [r"\bcongress\b", r"\bthe hill\b", r"hill sensitivit\w+"],
}

# Thèmes / sujets : axe SÉPARÉ de l'indice d'attention. Ne pèse PAS sur le score
# (ce n'est pas dans CATEGORIES) : sert uniquement à filtrer « de quoi ça parle ».
# Modifiable comme le reste : ajouter un thème = ajouter une entrée ici, puis
# `python -m usaidviz.ingest --themes-only --db <base>` (aucun OCR).
# libellé -> motifs regex (mêmes règles de casse que CATEGORIES : un sigle en
# majuscules -> motif sensible à la casse).
THEMES: dict[str, tuple[str, list[str]]] = {
    "sante_covid": (
        "Santé / Covid",
        [
            r"covid(?:-?19)?", r"coronavirus", r"\bpandemics?\b", r"\bepidemics?\b",
            r"vaccin\w*", r"vaccine hesitancy", r"immuni[sz]\w*", r"public health",
            r"world health organization", r"\bWHO\b", r"outbreaks?", r"infodemic",
            r"lockdowns?", r"quarantine", r"epidemiolog\w*", r"pfizer", r"moderna",
        ],
    ),
    "revolution": (
        "Financement d'opposition / « révolution »",
        [
            r"\brevolution\w*", r"\bregimes?\b", r"democratic openings?",
            r"democracy promotion", r"pro[- ]democracy", r"civil society",
            r"\bopposition\b", r"activ(?:ist|ism)s?", r"dissidents?",
            r"\bprotest(?:s|ers?|ing|ed)?\b", r"uprisings?", r"grassroots",
            r"mobili[sz]\w*", r"national endowment for democracy", r"\bNED\b",
            r"open society",
        ],
    ),
}

# Pays : exclusion des noms ambigus (Georgia, Jordan, Chad...) pour limiter les faux positifs.
COUNTRY_ALIASES = {
    "Russia": "Russie", "Burma": "Myanmar", "Moldova": "Moldavie", "Czechia": "Tchéquie",
    "Vietnam": "Viêt Nam", "Iran": "Iran", "Syria": "Syrie", "Bolivia": "Bolivie",
    "Venezuela": "Venezuela", "Tanzania": "Tanzanie", "South Korea": "Corée du Sud",
    "North Korea": "Corée du Nord", "Laos": "Laos", "Kosovo": "Kosovo",
    "West Bank": "Palestine", "Gaza": "Palestine", "Palestine": "Palestine",
    "Taiwan": "Taïwan", "DRC": "RD Congo", "Sri Lanka": "Sri Lanka",
    "Ukraine": "Ukraine", "Belarus": "Biélorussie", "Serbia": "Serbie",
    "Nigeria": "Nigeria", "Kenya": "Kenya", "Ethiopia": "Éthiopie", "India": "Inde",
    "Indonesia": "Indonésie", "Philippines": "Philippines", "Brazil": "Brésil",
    "Mexico": "Mexique", "China": "Chine", "Hungary": "Hongrie", "Poland": "Pologne",
    "Armenia": "Arménie", "Azerbaijan": "Azerbaïdjan", "Cambodia": "Cambodge",
    "Thailand": "Thaïlande", "Bangladesh": "Bangladesh", "Pakistan": "Pakistan",
    "Afghanistan": "Afghanistan", "Iraq": "Irak", "Lebanon": "Liban", "Egypt": "Égypte",
    "Tunisia": "Tunisie", "Libya": "Libye", "Sudan": "Soudan", "Somalia": "Somalie",
    "Uganda": "Ouganda", "Zimbabwe": "Zimbabwe", "Ghana": "Ghana", "Senegal": "Sénégal",
    "Mali": "Mali", "Colombia": "Colombie", "Peru": "Pérou", "Cuba": "Cuba",
    "Nicaragua": "Nicaragua", "Guatemala": "Guatemala", "Honduras": "Honduras",
    "Haiti": "Haïti", "Argentina": "Argentine", "Turkey": "Turquie", "Israel": "Israël",
    "Albania": "Albanie", "Bosnia": "Bosnie", "Slovakia": "Slovaquie", "Romania": "Roumanie",
    "Bulgaria": "Bulgarie", "Kazakhstan": "Kazakhstan", "Kyrgyzstan": "Kirghizistan",
    "Uzbekistan": "Ouzbékistan", "Tajikistan": "Tadjikistan", "Mongolia": "Mongolie",
    "Nepal": "Népal", "Malaysia": "Malaisie", "Zambia": "Zambie", "Mozambique": "Mozambique",
    "Angola": "Angola", "Cameroon": "Cameroun", "Burkina Faso": "Burkina Faso",
    "Niger": "Niger", "Ecuador": "Équateur", "Paraguay": "Paraguay", "Chile": "Chili",
    "Estonia": "Estonie", "Latvia": "Lettonie", "Lithuania": "Lituanie",
}

def _compile(p: str) -> re.Pattern:
    """Sensible à la casse si le motif contient une majuscule (sigles : GEC, FBI, DoD...)."""
    bare = re.sub(r"\\.", "", p)
    return re.compile(p, 0 if re.search(r"[A-Z]", bare) else re.I)


_CAT_RE = {k: [_compile(p) for p in pats] for k, (_, _, pats) in CATEGORIES.items()}
_ORG_RE = {k: [_compile(p) for p in pats] for k, pats in ORGS.items()}
_COUNTRY_RE = {
    re.compile(r"\b" + re.escape(name) + r"\b"): fr for name, fr in COUNTRY_ALIASES.items()
}
_THEME_RE = {k: [_compile(p) for p in pats] for k, (_, pats) in THEMES.items()}


@dataclass
class Hit:
    category: str
    term: str
    page: int
    snippet: str


def _snippet(text: str, start: int, end: int, width: int = 110) -> str:
    a, b = max(0, start - width), min(len(text), end + width)
    return re.sub(r"\s+", " ", text[a:b]).strip()


def find_hits(pages: list[str], per_category: int = 5) -> list[Hit]:
    """Retourne les occurrences (bornées par catégorie) avec extrait de contexte."""
    hits: list[Hit] = []
    for cat, regs in _CAT_RE.items():
        count = 0
        for pno, text in enumerate(pages, 1):
            for rx in regs:
                for m in rx.finditer(text):
                    if count < per_category:
                        hits.append(Hit(cat, m.group(0).lower(), pno, _snippet(text, m.start(), m.end())))
                    count += 1
    return hits


def category_counts(pages: list[str]) -> dict[str, int]:
    full = "\n".join(pages)
    return {
        cat: sum(len(rx.findall(full)) for rx in regs) for cat, regs in _CAT_RE.items()
    }


def score(counts: dict[str, int]) -> float:
    """Indice d'attention : poids x (1+ln n) plafonné, + bonus de diversité."""
    total, active = 0.0, 0
    for cat, n in counts.items():
        if n <= 0:
            continue
        active += 1
        w = CATEGORIES[cat][1]
        total += w * min(1 + math.log(n), 3.0)
    if active >= 3:
        total += 2.0
    return round(total, 2)


def find_orgs(text: str) -> dict[str, int]:
    out = {}
    for org, regs in _ORG_RE.items():
        n = sum(len(rx.findall(text)) for rx in regs)
        if n:
            out[org] = n
    return out


def find_countries(text: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for rx, fr in _COUNTRY_RE.items():
        n = len(rx.findall(text))
        if n:
            out[fr] = out.get(fr, 0) + n
    return out


def find_themes(text: str) -> dict[str, int]:
    """Occurrences par thème (axe sujet, sans effet sur l'indice d'attention)."""
    out: dict[str, int] = {}
    for theme, regs in _THEME_RE.items():
        n = sum(len(rx.findall(text)) for rx in regs)
        if n:
            out[theme] = n
    return out
