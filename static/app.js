const $ = (s) => document.querySelector(s);
const api = async (p, params = {}) => {
  const u = new URL(p, location.origin);
  Object.entries(params).forEach(([k, v]) => v !== "" && v != null && u.searchParams.set(k, v));
  const r = await fetch(u);
  if (!r.ok) throw new Error(r.status);
  return r.json();
};
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
let CATS = {};
let THEMES = {};

document.querySelectorAll("nav button").forEach((b) => (b.onclick = () => {
  document.querySelectorAll("nav button").forEach((x) => x.classList.toggle("on", x === b));
  document.querySelectorAll("main section").forEach((s) => (s.hidden = s.id !== "tab-" + b.dataset.tab));
  if (b.dataset.tab === "graph") drawGraph();
  if (b.dataset.tab === "time") drawTimeline();
}));

async function init() {
  const st = await api("/api/stats");
  CATS = st.categories;
  THEMES = st.themes || {};
  $("#stats").textContent = `${st.docs} docs · ${st.pages} pages (${st.ocr_pages} OCR) · ${st.people} personnes`;
  Object.keys(st.types).forEach((t) => $("#f-type").add(new Option(`${t} (${st.types[t]})`, t)));
  Object.entries(CATS).forEach(([k, v]) => $("#f-cat").add(new Option(v, k)));
  Object.entries(THEMES).forEach(([k, v]) => $("#f-theme").add(new Option(v, k)));
  const ctry = await api("/api/graph", { layer: "countries", min_weight: 1, limit: 1000 });
  [...new Set(ctry.nodes.filter((n) => n.group === "pays").map((n) => n.label))].sort()
    .forEach((c) => $("#f-country").add(new Option(c, c)));
  ["#f-q", "#f-type", "#f-cat", "#f-theme", "#f-country", "#f-score", "#f-sort"].forEach((s) => ($(s).onchange = loadDocs));
  loadDocs();
}

async function loadDocs() {
  const rows = await api("/api/docs", {
    q: $("#f-q").value, doctype: $("#f-type").value, category: $("#f-cat").value,
    theme: $("#f-theme").value,
    country: $("#f-country").value, min_score: $("#f-score").value, sort: $("#f-sort").value,
  });
  $("#count").textContent = rows.length + " résultats";
  $("#list").innerHTML = rows.map((r) => `
    <div class="row" data-id="${r.id}">
      <span class="score">${r.score}</span>
      <div class="t">${esc(r.title)}</div>
      <span class="badge">${esc(r.doctype)}</span><span class="muted">${esc(r.date || "")} · ${r.pages} p.${r.ocr_pages ? " · OCR" : ""}</span>
    </div>`).join("");
  document.querySelectorAll(".row").forEach((el) => (el.onclick = () => showDoc(el.dataset.id, el)));
}

async function showDoc(id, el) {
  document.querySelectorAll(".row").forEach((x) => x.classList.toggle("sel", x === el));
  const d = await api("/api/doc/" + id);
  const hits = d.hits.map((h) => `<div class="hit"><b>${esc(CATS[h.category] || h.category)}</b> · p.${h.page} · « ${esc(h.term)} »<br>${esc(h.snippet)}</div>`).join("");
  const isVideo = d.doctype === "webinaire";
  const player = isVideo ? `<video controls preload="metadata" src="/api/file/${d.id}" style="width:100%;max-height:70vh;background:#000;border-radius:6px;margin:.3rem 0"></video>` : "";
  $("#detail").innerHTML = `
    <h2>${esc(d.title)}</h2>
    <p><span class="badge">${esc(d.doctype)}</span> ${esc(d.date || "date inconnue")} · indice <b>${d.score}</b> ·
       <a href="/api/file/${d.id}" target="_blank" style="color:var(--ac)">ouvrir l'original</a></p>
    ${player}
    ${(d.themes || []).length ? `<p>${d.themes.map((t) => `<span class="badge theme">${esc(THEMES[t.theme] || t.theme)} ×${t.n}</span>`).join("")}</p>` : ""}
    <p>${d.countries.map((c) => `<span class="badge">${esc(c.country)} ×${c.n}</span>`).join("")}
       ${d.orgs.map((o) => `<span class="badge">${esc(o.org)} ×${o.n}</span>`).join("")}</p>
    ${d.people.length ? `<p class="muted">Correspondants : ${d.people.map((p) => esc(p.name)).join(", ")}</p>` : ""}
    ${isVideo ? "" : `<h3>Pourquoi cet indice</h3>${hits || '<p class="muted">Aucun motif détecté.</p>'}`}
    ${d.text.length
      ? `<h3>Texte</h3>${d.text.map((t) => `<pre>${t.ocr ? "[OCR] " : ""}— page ${t.page} —\n${esc(t.text)}</pre>`).join("")}`
      : (isVideo ? '<p class="muted">Vidéo non transcrite — visionnable ci-dessus. La transcription (faster-whisper) pourra l\'ajouter au corpus analysable.</p>' : "")}`;
}

let sim;
async function drawGraph() {
  const g = await api("/api/graph", { layer: $("#g-layer").value, min_weight: $("#g-w").value, min_score: $("#g-s").value });
  $("#g-info").textContent = `${g.nodes.length} nœuds · ${g.links.length} liens`;
  const svg = d3.select("#graph"); svg.selectAll("*").remove();
  const box = svg.node().getBoundingClientRect(); const W = box.width, H = box.height;
  const color = d3.scaleOrdinal(d3.schemeTableau10);
  const r = d3.scaleSqrt().domain([1, d3.max(g.nodes, (n) => n.weight) || 1]).range([4, 22]);
  const root = svg.append("g");
  svg.call(d3.zoom().scaleExtent([0.2, 6]).on("zoom", (e) => root.attr("transform", e.transform)));
  const link = root.append("g").attr("stroke", "#4a5568").selectAll("line").data(g.links).join("line")
    .attr("stroke-width", (l) => Math.min(6, 0.5 + Math.log2(l.weight + 1)));
  const node = root.append("g").selectAll("g").data(g.nodes).join("g").style("cursor", "pointer");
  node.append("circle").attr("r", (n) => r(n.weight)).attr("fill", (n) => color(n.group)).attr("stroke", "#000");
  node.append("text").text((n) => n.label).attr("x", 8).attr("y", 3).attr("font-size", 10).attr("fill", "#cbd5e0");
  node.append("title").text((n) => `${n.label} (${n.group})`);
  node.on("click", (_, n) => {
    const layer = $("#g-layer").value;
    document.querySelector('[data-tab="docs"]').click();
    $("#f-q").value = "";
    ["#f-country"].forEach((s) => ($(s).value = ""));
    const p = {};
    if (layer === "people") p.person = n.id; else if (n.group === "pays") p.country = n.label; else p.org = n.id;
    api("/api/docs", { ...p, sort: "score" }).then((rows) => {
      $("#count").textContent = rows.length + " résultats (filtre graphe : " + n.label + ")";
      $("#list").innerHTML = rows.map((r) => `<div class="row" data-id="${r.id}"><span class="score">${r.score}</span><div class="t">${esc(r.title)}</div><span class="badge">${esc(r.doctype)}</span><span class="muted">${esc(r.date || "")}</span></div>`).join("");
      document.querySelectorAll(".row").forEach((el) => (el.onclick = () => showDoc(el.dataset.id, el)));
    });
  });
  sim?.stop();
  sim = d3.forceSimulation(g.nodes)
    .force("link", d3.forceLink(g.links).id((n) => n.id).distance(60))
    .force("charge", d3.forceManyBody().strength(-90))
    .force("center", d3.forceCenter(W / 2, H / 2))
    .force("collide", d3.forceCollide((n) => r(n.weight) + 2))
    .on("tick", () => {
      link.attr("x1", (l) => l.source.x).attr("y1", (l) => l.source.y).attr("x2", (l) => l.target.x).attr("y2", (l) => l.target.y);
      node.attr("transform", (n) => `translate(${n.x},${n.y})`);
    });
  node.call(d3.drag()
    .on("start", (e, n) => { if (!e.active) sim.alphaTarget(0.3).restart(); n.fx = n.x; n.fy = n.y; })
    .on("drag", (e, n) => { n.fx = e.x; n.fy = e.y; })
    .on("end", (e, n) => { if (!e.active) sim.alphaTarget(0); n.fx = null; n.fy = null; }));
}
["#g-layer", "#g-w", "#g-s"].forEach((s) => ($(s).onchange = drawGraph));

async function drawTimeline() {
  const data = await api("/api/timeline");
  const svg = d3.select("#timeline"); svg.selectAll("*").remove();
  const W = svg.node().getBoundingClientRect().width, H = 420, m = { l: 40, r: 20, t: 20, b: 60 };
  const x = d3.scaleBand().domain(data.map((d) => d.month)).range([m.l, W - m.r]).padding(0.15);
  const y = d3.scaleLinear().domain([0, d3.max(data, (d) => d.n) || 1]).nice().range([H - m.b, m.t]);
  svg.append("g").selectAll("rect").data(data).join("rect")
    .attr("x", (d) => x(d.month)).attr("y", (d) => y(d.n)).attr("width", x.bandwidth())
    .attr("height", (d) => y(0) - y(d.n)).attr("fill", "#4c78a8")
    .append("title").text((d) => `${d.month} : ${d.n} docs, indice moyen ${d.avg_score}, ${d.high} à indice ≥ 8`);
  svg.append("g").selectAll("rect").data(data).join("rect")
    .attr("x", (d) => x(d.month)).attr("y", (d) => y(d.high)).attr("width", x.bandwidth())
    .attr("height", (d) => y(0) - y(d.high)).attr("fill", "#e0a458");
  svg.append("g").attr("transform", `translate(0,${H - m.b})`).call(d3.axisBottom(x)).selectAll("text")
    .attr("transform", "rotate(-60)").style("text-anchor", "end");
  svg.append("g").attr("transform", `translate(${m.l},0)`).call(d3.axisLeft(y));
  svg.selectAll(".tick text,.tick line,.domain").attr("stroke", "none").attr("fill", "#8a93a3");
}

async function runSearch() {
  const q = $("#s-q").value.trim(); if (!q) return;
  const rows = await api("/api/search", { q });
  $("#s-res").innerHTML = rows.map((r) => `<div class="res" data-id="${r.doc_id}"><b>${esc(r.title)}</b> <span class="muted">p.${r.page} · ${esc(r.date || "")}</span><br>${esc(r.extract).replace(/«/g, "<mark>").replace(/»/g, "</mark>")}</div>`).join("") || '<p class="muted">Rien.</p>';
  document.querySelectorAll(".res").forEach((el) => (el.onclick = () => {
    document.querySelector('[data-tab="docs"]').click(); showDoc(el.dataset.id, null);
  }));
}
$("#s-go").onclick = runSearch; $("#s-q").onkeydown = (e) => e.key === "Enter" && runSearch();
init();
