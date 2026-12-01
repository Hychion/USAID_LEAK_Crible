"""API de lecture + interface statique. Lecture seule sur la base et sur les sources."""
from __future__ import annotations

import json
import mimetypes
import os
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import db, lexicon

DB_PATH = os.environ.get("DB_PATH", "/db/usaid.sqlite")
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
STATIC = Path(__file__).resolve().parent.parent.parent / "static"

app = FastAPI(title="USAID Leak Viz", docs_url=None, redoc_url=None)


def con():
    return db.connect(DB_PATH, readonly=True)


def _fts_query(q: str) -> str:
    """Échappe la saisie utilisateur : chaque terme devient une chaîne FTS littérale."""
    terms = re.findall(r"[\w'-]+", q)
    return " ".join('"' + t.replace('"', '""') + '"' for t in terms)


@app.get("/api/stats")
def stats():
    c = con()
    return {
        "docs": c.execute("SELECT COUNT(*) FROM docs").fetchone()[0],
        "pages": c.execute("SELECT COUNT(*) FROM pages").fetchone()[0],
        "ocr_pages": c.execute("SELECT COUNT(*) FROM pages WHERE ocr=1").fetchone()[0],
        "people": c.execute("SELECT COUNT(*) FROM people").fetchone()[0],
        "types": {r[0]: r[1] for r in c.execute("SELECT doctype, COUNT(*) FROM docs GROUP BY 1")},
        "categories": {k: v[0] for k, v in lexicon.CATEGORIES.items()},
        "themes": {k: v[0] for k, v in lexicon.THEMES.items()},
    }


@app.get("/api/docs")
def docs(
    q: str = "", doctype: str = "", country: str = "", org: str = "", person: str = "",
    category: str = "", theme: str = "", min_score: float = 0, sort: str = "score",
    limit: int = Query(200, le=1000),
):
    c = con()
    where, args = ["d.score >= ?"], [min_score]
    if doctype:
        where.append("d.doctype = ?"); args.append(doctype)
    if country:
        where.append("d.id IN (SELECT doc_id FROM doc_countries WHERE country = ?)"); args.append(country)
    if org:
        where.append("d.id IN (SELECT doc_id FROM doc_orgs WHERE org = ?)"); args.append(org)
    if person:
        where.append("d.id IN (SELECT doc_id FROM comm_edges WHERE src = ? OR dst = ?)"); args += [person, person]
    if category:
        if category not in lexicon.CATEGORIES:
            raise HTTPException(400, "catégorie inconnue")
        where.append("json_extract(d.counts, ?) > 0"); args.append(f"$.{category}")
    if theme:
        if theme not in lexicon.THEMES:
            raise HTTPException(400, "thème inconnu")
        where.append("d.id IN (SELECT doc_id FROM doc_themes WHERE theme = ?)"); args.append(theme)
    if q:
        fq = _fts_query(q)
        if fq:
            where.append("d.id IN (SELECT doc_id FROM pages_fts WHERE pages_fts MATCH ?)"); args.append(fq)
    order = "d.date DESC" if sort == "date" else "d.score DESC"
    rows = c.execute(
        f"SELECT d.* FROM docs d WHERE {' AND '.join(where)} ORDER BY {order} LIMIT ?", [*args, limit]
    ).fetchall()
    return [{**dict(r), "counts": json.loads(r["counts"])} for r in rows]


@app.get("/api/doc/{doc_id}")
def doc(doc_id: int):
    c = con()
    d = c.execute("SELECT * FROM docs WHERE id=?", (doc_id,)).fetchone()
    if not d:
        raise HTTPException(404)
    return {
        **dict(d),
        "counts": json.loads(d["counts"]),
        "hits": [dict(r) for r in c.execute(
            "SELECT category, term, page, snippet FROM hits WHERE doc_id=? ORDER BY category, page", (doc_id,))],
        "orgs": [dict(r) for r in c.execute("SELECT org, n FROM doc_orgs WHERE doc_id=? ORDER BY n DESC", (doc_id,))],
        "countries": [dict(r) for r in c.execute(
            "SELECT country, n FROM doc_countries WHERE doc_id=? ORDER BY n DESC", (doc_id,))],
        "themes": [dict(r) for r in c.execute(
            "SELECT theme, n FROM doc_themes WHERE doc_id=? ORDER BY n DESC", (doc_id,))],
        "people": [dict(r) for r in c.execute(
            "SELECT DISTINCT p.key, p.name, p.org FROM people p JOIN comm_edges e "
            "ON p.key IN (e.src, e.dst) WHERE e.doc_id=?", (doc_id,))],
        "text": [dict(r) for r in c.execute(
            "SELECT page, text, ocr FROM pages WHERE doc_id=? ORDER BY page", (doc_id,))],
    }


@app.get("/api/search")
def search(q: str, limit: int = Query(50, le=200)):
    fq = _fts_query(q)
    if not fq:
        return []
    rows = con().execute(
        "SELECT f.doc_id, f.page, d.title, d.doctype, d.date, "
        "snippet(pages_fts, 0, '«', '»', ' … ', 24) AS extract "
        "FROM pages_fts f JOIN docs d ON d.id = f.doc_id WHERE pages_fts MATCH ? ORDER BY rank LIMIT ?",
        (fq, limit),
    ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/timeline")
def timeline():
    rows = con().execute(
        "SELECT substr(date,1,7) AS month, COUNT(*) AS n, ROUND(AVG(score),2) AS avg_score, "
        "SUM(score >= 8) AS high FROM docs WHERE date IS NOT NULL GROUP BY 1 ORDER BY 1"
    ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/graph")
def graph(layer: str = "people", min_weight: int = 1, min_score: float = 0, limit: int = Query(300, le=1000)):
    """Couches : people (correspondance), orgs (docs->orgs), countries (orgs<->pays)."""
    c = con()
    nodes: dict[str, dict] = {}
    links: list[dict] = []
    if layer == "people":
        rows = c.execute(
            "SELECT e.src, e.dst, COUNT(*) w, MAX(d.score) s FROM comm_edges e JOIN docs d ON d.id=e.doc_id "
            "WHERE d.score >= ? GROUP BY e.src, e.dst HAVING w >= ? ORDER BY w DESC LIMIT ?",
            (min_score, min_weight, limit * 2),
        ).fetchall()
        names = {r["key"]: dict(r) for r in c.execute("SELECT * FROM people")}
        for r in rows:
            for k in (r["src"], r["dst"]):
                p = names.get(k, {"name": k, "org": ""})
                nodes.setdefault(k, {"id": k, "label": p["name"], "group": p["org"] or "?", "weight": 0})
                nodes[k]["weight"] += r["w"]
            links.append({"source": r["src"], "target": r["dst"], "weight": r["w"], "score": r["s"]})
    elif layer == "orgs":
        rows = c.execute(
            "SELECT a.org o1, b.org o2, COUNT(*) w FROM doc_orgs a JOIN doc_orgs b "
            "ON a.doc_id=b.doc_id AND a.org < b.org JOIN docs d ON d.id=a.doc_id "
            "WHERE d.score >= ? GROUP BY 1,2 HAVING w >= ? ORDER BY w DESC LIMIT ?",
            (min_score, min_weight, limit),
        ).fetchall()
        for r in rows:
            for k in (r["o1"], r["o2"]):
                nodes.setdefault(k, {"id": k, "label": k, "group": "org", "weight": 0})
                nodes[k]["weight"] += r["w"]
            links.append({"source": r["o1"], "target": r["o2"], "weight": r["w"]})
    elif layer == "countries":
        rows = c.execute(
            "SELECT o.org, k.country, COUNT(*) w FROM doc_orgs o JOIN doc_countries k ON o.doc_id=k.doc_id "
            "JOIN docs d ON d.id=o.doc_id WHERE d.score >= ? GROUP BY 1,2 HAVING w >= ? ORDER BY w DESC LIMIT ?",
            (min_score, min_weight, limit),
        ).fetchall()
        for r in rows:
            nodes.setdefault(r["org"], {"id": r["org"], "label": r["org"], "group": "org", "weight": 0})
            nodes.setdefault("pays:" + r["country"], {"id": "pays:" + r["country"], "label": r["country"],
                                                       "group": "pays", "weight": 0})
            nodes[r["org"]]["weight"] += r["w"]
            nodes["pays:" + r["country"]]["weight"] += r["w"]
            links.append({"source": r["org"], "target": "pays:" + r["country"], "weight": r["w"]})
    else:
        raise HTTPException(400, "layer inconnue")
    return {"nodes": list(nodes.values()), "links": links}


@app.get("/api/file/{doc_id}")
def file(doc_id: int, request: Request):
    d = con().execute("SELECT filename FROM docs WHERE id=?", (doc_id,)).fetchone()
    if not d:
        raise HTTPException(404)
    p = (DATA_DIR / d["filename"]).resolve()
    if DATA_DIR.resolve() not in p.parents or not p.is_file():
        raise HTTPException(404)
    media_type = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    size = p.stat().st_size
    rng = request.headers.get("range", "")
    # Requêtes partielles (lecture/seek des vidéos) : on sert nous-mêmes le 206.
    if rng.startswith("bytes="):
        try:
            s, _, e = rng[6:].partition("-")
            start = int(s) if s else 0
            end = int(e) if e else size - 1
        except ValueError:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        if start > end or start >= size:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
        end = min(end, size - 1)
        length = end - start + 1

        def _stream(path=p, offset=start, remaining=length):
            with open(path, "rb") as f:          # octets lus, jamais exécutés
                f.seek(offset)
                while remaining > 0:
                    chunk = f.read(min(262144, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    yield chunk

        return StreamingResponse(_stream(), status_code=206, media_type=media_type, headers={
            "Content-Range": f"bytes {start}-{end}/{size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(length),
            "Content-Disposition": "inline",
        })
    return FileResponse(p, media_type=media_type, content_disposition_type="inline",
                        headers={"Accept-Ranges": "bytes"})


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
