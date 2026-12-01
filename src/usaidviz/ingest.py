"""Ingestion : PDF/XLSX -> texte (OCR si scan) -> entités -> SQLite.

Usage : python -P -m usaidviz.ingest --data /data --db /db/usaid.sqlite
Les fichiers sources sont traités comme non fiables : lecture seule, aucun
code n'en est exécuté, les sous-processus reçoivent le chemin en argument.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import db, lexicon, parse

os.environ["OMP_THREAD_LIMIT"] = "1"  # tesseract mono-thread : le parallélisme se fait par document
MIN_CHARS_PER_PAGE = 30  # en dessous : page considérée comme scan -> OCR


def _run(cmd: list[str], timeout: int = 180) -> str:
    r = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
    return r.stdout.decode("utf-8", "replace")


def _ocr_page(pdf: Path, page: int) -> str:
    try:
        return _ocr_page_inner(pdf, page)
    except subprocess.TimeoutExpired:  # une page illisible ne doit pas faire perdre le document
        return ""


def _ocr_page_inner(pdf: Path, page: int) -> str:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td) / "p"
        subprocess.run(
            ["pdftoppm", "-r", "200", "-f", str(page), "-l", str(page), "-png", str(pdf), str(root)],
            capture_output=True, timeout=180, check=False,
        )
        png = next(Path(td).glob("p*.png"), None)
        if not png:
            return ""
        return _run(["tesseract", str(png), "-", "-l", "eng"], timeout=300)


def read_pdf(path: Path, ocr: bool = True) -> tuple[list[str], list[int]]:
    raw = _run(["pdftotext", "-layout", str(path), "-"])
    pages = raw.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    ocr_pages: list[int] = []
    if ocr:
        for i, t in enumerate(pages):
            if len(t.strip()) < MIN_CHARS_PER_PAGE:
                o = _ocr_page(path, i + 1)
                if len(o.strip()) > len(t.strip()):
                    pages[i] = o
                    ocr_pages.append(i + 1)
    return [parse.clean(p) for p in pages], ocr_pages


def read_xlsx(path: Path) -> list[str]:
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = []
    for ws in wb:
        rows = []
        for row in ws.iter_rows(values_only=True):
            cells = [str(c) for c in row if c not in (None, "")]
            if cells:
                rows.append(" | ".join(cells))
        out.append(parse.clean(f"[Feuille : {ws.title}]\n" + "\n".join(rows)))
    return out


def video_doc(path: Path) -> dict:
    """Document pour une vidéo (webinaire) : visionnable, non transcrite.

    Pas de texte -> indice d'attention nul. La transcription (faster-whisper)
    pourra plus tard remplir le texte et les entités.
    """
    stem = re.sub(r"[-_][0-9a-f]{8,}$", "", path.stem)        # retire l'id hexa final
    title = re.sub(r"[-_]+", " ", stem).strip() or path.stem
    return {
        "filename": path.name, "title": title[:200], "doctype": "webinaire",
        "date": None, "pages": [], "ocr_pages": [], "counts": {}, "score": 0.0,
        "hits": [], "orgs": {}, "countries": {}, "themes": {}, "messages": [],
    }


def process(path_str: str, ocr: bool = True) -> dict:
    """Traite un fichier (exécuté dans un worker) -> dict sérialisable."""
    path = Path(path_str)
    if path.suffix.lower() == ".mp4":
        return video_doc(path)
    if path.suffix.lower() == ".pdf":
        pages, ocr_pages = read_pdf(path, ocr)
    else:
        pages, ocr_pages = read_xlsx(path), []
    full = "\n".join(pages)
    first = pages[0] if pages else ""
    dtype = "tableur" if path.suffix.lower() == ".xlsx" else parse.doc_type(path.name, first)
    counts = lexicon.category_counts(pages)
    d = parse.parse_date(first)
    return {
        "filename": path.name,
        "title": parse.title_of(first, path.stem),
        "doctype": dtype,
        "date": d.isoformat() if d else None,
        "pages": pages,
        "ocr_pages": ocr_pages,
        "counts": counts,
        "score": lexicon.score(counts),
        "hits": [h.__dict__ for h in lexicon.find_hits(pages)],
        "orgs": lexicon.find_orgs(full),
        "countries": lexicon.find_countries(full),
        "themes": lexicon.find_themes(full),
        "messages": parse.parse_messages(full) if dtype == "email" else [],
    }


def store(con, res: dict) -> None:
    cur = con.execute(
        "INSERT OR REPLACE INTO docs(filename,title,doctype,date,pages,ocr_pages,score,counts)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (res["filename"], res["title"], res["doctype"], res["date"], len(res["pages"]),
         len(res["ocr_pages"]), res["score"], json.dumps(res["counts"])),
    )
    doc_id = cur.lastrowid
    ocr_set = set(res["ocr_pages"])
    for i, t in enumerate(res["pages"], 1):
        con.execute("INSERT INTO pages VALUES(?,?,?,?)", (doc_id, i, t, int(i in ocr_set)))
        con.execute("INSERT INTO pages_fts(text,doc_id,page) VALUES(?,?,?)", (t, doc_id, i))
    for h in res["hits"]:
        con.execute("INSERT INTO hits VALUES(?,?,?,?,?)",
                    (doc_id, h["category"], h["term"], h["page"], h["snippet"]))
    for org, n in res["orgs"].items():
        con.execute("INSERT INTO doc_orgs VALUES(?,?,?)", (doc_id, org, n))
    for c, n in res["countries"].items():
        con.execute("INSERT INTO doc_countries VALUES(?,?,?)", (doc_id, c, n))
    for t, n in res.get("themes", {}).items():
        con.execute("INSERT INTO doc_themes VALUES(?,?,?)", (doc_id, t, n))
    for m in res["messages"]:
        for key, name in ([m["from"]] if m["from"] else []) + m["to"] + m["cc"]:
            con.execute("INSERT OR IGNORE INTO people VALUES(?,?,?)", (key, name, parse.org_of(key)))
        if not m["from"]:
            continue
        src = m["from"][0]
        for key, _ in m["to"]:
            con.execute("INSERT INTO comm_edges VALUES(?,?,?,?)", (src, key, "to", doc_id))
        for key, _ in m["cc"]:
            con.execute("INSERT INTO comm_edges VALUES(?,?,?,?)", (src, key, "cc", doc_id))


def backfill_themes(con) -> dict:
    """(Re)calcule doc_themes depuis le texte déjà en base — sans OCR ni sources.

    Permet d'ajouter / d'ajuster un thème du lexique et de le réappliquer à une
    base existante sans relancer l'ingestion complète.
    """
    db.init(con)  # garantit la table doc_themes sur une base antérieure
    con.execute("DELETE FROM doc_themes")
    done: Counter = Counter()
    for (doc_id,) in con.execute("SELECT id FROM docs").fetchall():
        pages = [r[0] for r in con.execute(
            "SELECT text FROM pages WHERE doc_id=? ORDER BY page", (doc_id,))]
        for t, n in lexicon.find_themes("\n".join(pages)).items():
            con.execute("INSERT INTO doc_themes VALUES(?,?,?)", (doc_id, t, n))
            done[t] += 1
    con.commit()
    return dict(done)


def backfill_videos(con, data_dir: str) -> dict:
    """Ajoute les vidéos (.mp4) du dossier comme documents visionnables, sans ré-ingérer le reste."""
    db.init(con)
    existing = {r[0] for r in con.execute("SELECT filename FROM docs")}
    added = 0
    for p in sorted(Path(data_dir).glob("*.mp4")):
        if p.name in existing:
            continue
        store(con, video_doc(p))
        added += 1
    con.commit()
    return {"videos_added": added}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data")
    ap.add_argument("--db", required=True)
    ap.add_argument("--no-ocr", action="store_true")
    ap.add_argument("--themes-only", action="store_true",
                    help="recalcule seulement doc_themes sur une base existante (sans OCR ni sources)")
    ap.add_argument("--videos-only", action="store_true",
                    help="ajoute seulement les vidéos (.mp4) du --data comme documents visionnables")
    ap.add_argument("--limit", type=int, default=0, help="n'ingérer que les n premiers fichiers (test)")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    a = ap.parse_args()

    if a.themes_only:
        con = db.connect(a.db)
        print("thèmes recalculés (docs par thème) :", backfill_themes(con))
        con.close()
        return

    if a.videos_only:
        if not a.data:
            ap.error("--data est requis avec --videos-only")
        con = db.connect(a.db)
        print("vidéos ajoutées :", backfill_videos(con, a.data))
        con.close()
        return

    if not a.data:
        ap.error("--data est requis (sauf avec --themes-only)")

    files = sorted(p for p in Path(a.data).iterdir() if p.suffix.lower() in (".pdf", ".xlsx", ".mp4"))
    if a.limit:
        files = files[: a.limit]
    dbp = Path(a.db)
    if dbp.exists():
        dbp.unlink()
    con = db.connect(dbp)
    db.init(con)
    print(f"{len(files)} fichiers, {a.workers} workers, OCR={'non' if a.no_ocr else 'oui'}", flush=True)
    done = Counter()
    with ProcessPoolExecutor(a.workers) as ex:
        futs = [(f, ex.submit(process, str(f), not a.no_ocr)) for f in files]
        for i, (f, fut) in enumerate(futs, 1):
            try:
                res = fut.result()
            except Exception as e:  # un fichier cassé ne doit pas tuer l'ingestion
                print(f"[ERREUR] {f.name}: {e}", flush=True)
                done["erreur"] += 1
                continue
            store(con, res)
            done[res["doctype"]] += 1
            if i % 10 == 0:
                con.commit()
                print(f"  {i}/{len(files)}", flush=True)
    con.commit()
    print("terminé :", dict(done))
    con.close()


if __name__ == "__main__":
    main()
