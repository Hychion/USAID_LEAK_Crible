"""Extraction des métadonnées d'emails imprimés (en-têtes, dates, correspondants)."""
from __future__ import annotations

import re
from datetime import date, datetime

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_HEADER_KEY = re.compile(r"^\s*(From|To|Cc|Bcc|Date|Subject|Sent):\s*(.*)$", re.I)
_DATE_RE = re.compile(r"\b([A-Z][a-z]{2,8})\.? (\d{1,2}), (\d{4})")
_FIRST_LINE_SENDER = re.compile(r"^\s*([\w.+-]+@[\w-]+(?:\.[\w-]+)+)\s+(.+?)\s{2,}\S")
_INVISIBLE = dict.fromkeys(
    [0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x00AD, 0x202A, 0x202B, 0x202C, 0x202D, 0x202E]
)


def clean(text: str) -> str:
    """Retire les caractères invisibles/de contrôle (hors sauts de ligne et tabulations)."""
    text = text.translate(_INVISIBLE)
    return "".join(c for c in text if c in "\n\t\f" or c >= " ")


def parse_date(text: str) -> date | None:
    for m in _DATE_RE.finditer(text[:2500]):
        mon, day, year = m.groups()
        for fmt in ("%B %d %Y", "%b %d %Y"):
            try:
                return datetime.strptime(f"{mon} {day} {year}", fmt).date()
            except ValueError:
                continue
    return None


def _norm_name(name: str) -> str:
    name = re.sub(r"[<>\"']", " ", name)
    return re.sub(r"\s+", " ", name).strip(" ,;")


def _people_from(fragment: str) -> list[tuple[str, str]]:
    """Retourne [(clé, nom affiché)] depuis `Nom <mail>` ou `mail Nom` (virgules)."""
    out = []
    for token in re.split(r",(?=\s*[\w.+<\"'-])", fragment):
        token = token.strip()
        if not token:
            continue
        m = EMAIL_RE.search(token)
        if m:
            email = m.group(0).lower()
            name = _norm_name(token.replace(m.group(0), ""))
            out.append((email, name or email))
        else:
            dom = re.search(r"@([\w-]+(?:\.[\w-]+)+)", token)  # adresse caviardée : <      @domaine>
            name = _norm_name(re.sub(r"<?\s*@[\w.-]+>?", " ", token))
            if len(name) > 2 and not name.lower().startswith(("http", "re:", "fw")):
                # clé = « nom@domaine » : distingue deux homonymes de domaines différents, conserve l'organisation
                out.append((f"{name.lower()}@{dom.group(1).lower()}" if dom else name.lower(), name))
    return out


def parse_messages(text: str) -> list[dict]:
    """Extrait les messages (l'entête et les `From:/To:/Cc:` des transferts).

    Retourne [{"from": (clé, nom)|None, "to": [...], "cc": [...]}]. Les adresses
    caviardées (`<      @domaine>`) donnent une personne identifiée par son nom seul.
    """
    lines = text.splitlines()
    msgs: list[dict] = []

    # Message principal : ligne 2 = expéditeur + date, puis To:/Cc:
    head = lines[:40]
    cur: dict = {"from": None, "to": [], "cc": []}
    if len(head) > 1:
        m = _FIRST_LINE_SENDER.match(head[1])
        if m:
            cur["from"] = (m.group(1).lower(), _norm_name(m.group(2)))
    msgs.append(cur)
    _collect(head[2:], cur)

    # Messages transférés / cités
    i = 40 if len(lines) > 40 else len(lines)
    block: list[str] = []
    for line in lines[i:]:
        if _HEADER_KEY.match(line) or (block and line.startswith(" ") and len(block) < 8 and line.strip()):
            block.append(line)
            continue
        if block:
            fwd: dict = {"from": None, "to": [], "cc": []}
            _collect(block, fwd)
            if fwd["from"] or fwd["to"]:
                msgs.append(fwd)
            block = []
    return [m for m in msgs if m["from"] or m["to"]]


def _collect(lines: list[str], msg: dict) -> None:
    key = None
    buf: dict[str, str] = {}
    for line in lines:
        m = _HEADER_KEY.match(line)
        if m:
            key = m.group(1).lower()
            buf[key] = buf.get(key, "") + " " + m.group(2)
        elif key and line.strip() and key in ("from", "to", "cc", "bcc"):  # suite d'un en-tête replié
            buf[key] += " " + line.strip()
        elif not line.strip():
            if key in ("to", "cc"):
                key = None
        else:
            key = None
    if "from" in buf and not msg["from"]:
        p = _people_from(buf["from"])
        msg["from"] = p[0] if p else None
    if "to" in buf:
        msg["to"] += _people_from(buf["to"])
    for k in ("cc", "bcc"):
        if k in buf:
            msg["cc"] += _people_from(buf[k])


def org_of(key: str) -> str:
    m = re.search(r"@([\w.-]+)$", key)
    if not m:
        return ""
    dom = m.group(1)
    return "USAID" if dom.endswith("usaid.gov") else dom


def doc_type(filename: str, text: str) -> str:
    head = "\n".join(text.splitlines()[:15])
    if re.search(r"^\s*To:", head, re.M):
        return "email"
    if filename.lower().startswith("chatlog") or "messaged you on google chat" in filename.lower():
        return "chat"
    return "document"


def title_of(text: str, fallback: str) -> str:
    for line in text.splitlines():
        s = line.strip()
        if len(s) > 3:
            return s[:200]
    return fallback
