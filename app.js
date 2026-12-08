"use strict";

const CATS = [
  { id: "top", label: "Top 5", color: "var(--saved)" },
  { id: "all", label: "Todo" },
  { id: "ciber", label: "Ciber", color: "var(--ciber)" },
  { id: "ia", label: "IA", color: "var(--ia)" },
  { id: "telecom", label: "Telecom", color: "var(--telecom)" },
  { id: "economia", label: "Economía", color: "var(--economia)" },
  { id: "kev", label: "CVE explotadas", color: "var(--kev)" },
  { id: "papers", label: "Papers", color: "var(--papers)" },
  { id: "saved", label: "Guardadas", color: "var(--saved)" },
];
const CAT_LABEL = { ciber: "Ciberseguridad", ia: "IA", telecom: "Telecom", economia: "Economía", kev: "CISA KEV", papers: "Papers" };
const EXTRA = ["kev", "papers"]; // secciones que no son noticias
const MAX_READ = 3000;

// --- almacenamiento local (con try/catch: Safari privado puede fallar) ---
const store = {
  get(k, def) { try { const v = localStorage.getItem("radar." + k); return v ? JSON.parse(v) : def; } catch { return def; } },
  set(k, v) { try { localStorage.setItem("radar." + k, JSON.stringify(v)); } catch {} },
};

const state = {
  data: null,
  cat: store.get("cat", "all"),
  q: "",
  read: new Set(store.get("read", [])),
  saved: store.get("saved", {}),
  prefs: Object.assign({ lang: "all", hideRead: false, showImages: true }, store.get("prefs", {})),
};

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function saveRead() {
  const arr = [...state.read];
  store.set("read", arr.slice(-MAX_READ));
}

function timeAgo(iso) {
  if (!iso) return "";
  const s = (Date.now() - new Date(iso)) / 1000;
  if (s < 60) return "ahora";
  if (s < 3600) return `hace ${Math.floor(s / 60)} min`;
  if (s < 86400) return `hace ${Math.floor(s / 3600)} h`;
  return new Date(iso).toLocaleDateString("es-ES", { day: "numeric", month: "short" });
}

function dayLabel(iso) {
  if (!iso) return "Sin fecha";
  const d = new Date(iso), t = new Date();
  const start = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((start(t) - start(d)) / 86400000);
  if (diff === 0) return "Hoy";
  if (diff === 1) return "Ayer";
  return d.toLocaleDateString("es-ES", { weekday: "long", day: "numeric", month: "long" });
}

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove("show"), 1800);
}

// --- datos ---
async function load(manual = false) {
  const btn = $("#btnRefresh");
  btn.classList.add("spin");
  try {
    const r = await fetch("news.json?t=" + Date.now(), { cache: "no-store" });
    if (!r.ok) throw new Error(r.status);
    const prev = state.data?.updated;
    state.data = await r.json();
    store.set("cache", state.data);
    if (manual) toast(prev && prev === state.data.updated ? "Ya estás al día" : "Noticias actualizadas");
  } catch (e) {
    if (!state.data) state.data = store.get("cache", null);
    toast(state.data ? "Sin conexión · mostrando copia guardada" : "No se pudieron cargar las noticias");
  } finally {
    btn.classList.remove("spin");
    render();
  }
}

function visibleItems() {
  const { cat, q, prefs } = state;
  if (cat === "top") return state.data?.top || [];
  let items = cat === "saved"
    ? Object.values(state.saved).sort((a, b) => (b.date || "").localeCompare(a.date || ""))
    : EXTRA.includes(cat) ? (state.data?.[cat] || [])
    : (state.data?.items || []).filter((i) => cat === "all" || i.category === cat);
  if (prefs.lang !== "all" && !EXTRA.includes(cat) && cat !== "saved") items = items.filter((i) => i.lang === prefs.lang);
  if (prefs.hideRead && cat !== "saved") items = items.filter((i) => !state.read.has(i.id));
  if (q) {
    const words = q.toLowerCase().normalize("NFD").replace(/\p{Diacritic}/gu, "").split(/\s+/).filter(Boolean);
    items = items.filter((i) => {
      const hay = [i.title, i.summary, i.source, i.cve, i.vendor, i.product, i.authors].join(" ").toLowerCase().normalize("NFD").replace(/\p{Diacritic}/gu, "");
      return words.every((w) => hay.includes(w));
    });
  }
  return items;
}

// --- render ---
function renderTabs() {
  const items = state.data?.items || [];
  const unread = (c) => items.filter((i) => (c === "all" || i.category === c) && !state.read.has(i.id)
    && (state.prefs.lang === "all" || i.lang === state.prefs.lang)).length;
  $("#tabs").innerHTML = CATS.map((c) => {
    const n = c.id === "saved" ? Object.keys(state.saved).length
      : c.id === "top" ? (state.data?.top || []).filter((i) => !state.read.has(i.id)).length
      : EXTRA.includes(c.id) ? (state.data?.[c.id] || []).filter((i) => !state.read.has(i.id)).length
      : unread(c.id);
    return `<button class="tab" role="tab" data-cat="${c.id}" aria-selected="${state.cat === c.id}" style="--c:${c.color || "var(--muted)"}">
      ${c.color ? '<span class="dot"></span>' : ""}${c.label}${n ? `<span class="n">${n}</span>` : ""}</button>`;
  }).join("");
}

function cardKev(i, isRead, isSaved) {
  const due = i.due ? ` · plazo CISA ${new Date(i.due).toLocaleDateString("es-ES", { day: "numeric", month: "short" })}` : "";
  return `<a class="card kev${isRead ? " read" : ""}" href="${esc(i.link)}" target="_blank" rel="noopener" data-id="${esc(i.id)}" style="--c:var(--kev)">
    <div class="body">
      <div class="meta"><span class="cve">${esc(i.cve)}</span>${i.ransomware ? '<span class="tag-rw">Ransomware</span>' : ""}</div>
      <h3>${esc(i.vendor)} · ${esc(i.product)}</h3>
      <p class="clamp3">${esc(i.summary || i.title)}</p>
      <div class="coverage">Añadida ${timeAgo(i.date).replace("hace ", "hace ")}${due}</div>
    </div>
    ${saveBtn(i, isSaved)}
  </a>`;
}

function cardPaper(i, isRead, isSaved) {
  return `<a class="card paper${isRead ? " read" : ""}" href="${esc(i.link)}" target="_blank" rel="noopener" data-id="${esc(i.id)}" style="--c:var(--papers)">
    <div class="body">
      <div class="meta"><span class="badge">${esc(i.sublabel || "Paper")}</span>· arXiv · ${timeAgo(i.date)}</div>
      <h3>${esc(i.title)}</h3>
      ${i.authors ? `<div class="authors">${esc(i.authors)}</div>` : ""}
      <p class="clamp3">${esc(i.summary)}</p>
    </div>
    ${saveBtn(i, isSaved)}
  </a>`;
}

function saveBtn(i, isSaved) {
  return `<button class="save${isSaved ? " on" : ""}" data-save="${esc(i.id)}" aria-label="Guardar">
      <svg viewBox="0 0 24 24"><path d="M6 3h12v18l-6-4-6 4z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>
    </button>`;
}

function card(i) {
  if (i.category === "kev") return cardKev(i, state.read.has(i.id), !!state.saved[i.id]);
  if (i.category === "papers") return cardPaper(i, state.read.has(i.id), !!state.saved[i.id]);
  const color = CATS.find((c) => c.id === i.category)?.color || "var(--muted)";
  const isRead = state.read.has(i.id);
  const isSaved = !!state.saved[i.id];
  const img = state.prefs.showImages && i.image
    ? `<img class="thumb" src="${esc(i.image)}" loading="lazy" alt="" referrerpolicy="no-referrer" onerror="this.remove()">` : "";
  const rank = i.rank ? `<span class="rank">${i.rank}</span>` : "";
  const cov = i.coverage && i.coverage.length > 1
    ? `<div class="coverage">📰 ${i.coverage.length} fuentes: ${esc(i.coverage.slice(0, 4).join(", "))}${i.coverage.length > 4 ? "…" : ""}</div>` : "";
  return `<a class="card${isRead ? " read" : ""}${i.rank ? " top" : ""}" href="${esc(i.link)}" target="_blank" rel="noopener" data-id="${i.id}" style="--c:${color}">
    ${rank}<div class="body">
      <div class="meta"><span class="badge">${CAT_LABEL[i.category] || ""}</span>· ${esc(i.source)} · ${timeAgo(i.date)}</div>
      <h3>${esc(i.title)}</h3>
      ${i.summary ? `<p>${esc(i.summary)}</p>` : ""}
      ${cov}
    </div>
    ${img}
    <button class="save${isSaved ? " on" : ""}" data-save="${i.id}" aria-label="Guardar">
      <svg viewBox="0 0 24 24"><path d="M6 3h12v18l-6-4-6 4z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>
    </button>
  </a>`;
}

function render() {
  renderTabs();
  const d = state.data;
  $("#updated").textContent = d?.updated ? `Actualizado ${timeAgo(d.updated)}` : "Sin datos";
  const items = visibleItems();
  if (!items.length) {
    const msg = state.cat === "top" ? "Todavía no hay suficientes noticias de hoy para el Top 5."
      : state.cat === "saved" ? "Aún no has guardado nada.<br>Toca el marcador de una noticia para guardarla."
      : state.q ? "Nada coincide con tu búsqueda." : state.prefs.hideRead ? "¡Lo has leído todo! 🎉" : "No hay noticias.";
    $("#list").innerHTML = `<div class="empty">${msg}</div>`;
    return;
  }
  if (state.cat === "top") {
    $("#list").innerHTML = `<div class="day">Lo más relevante de las últimas horas</div>` + items.map(card).join("")
      + `<p class="note">Ordenado por cuántos medios cubren la historia, palabras clave de peso y lo reciente que es.</p>`;
    return;
  }
  let html = "", last = null;
  if (state.cat === "kev") html += `<p class="intro">Vulnerabilidades que CISA ha confirmado que <b>se están explotando</b>. Toca para ver el detalle en NVD.</p>`;
  if (state.cat === "papers") html += `<p class="intro">Últimos artículos enviados a arXiv en seguridad (cs.CR) y redes (cs.NI).</p>`;
  for (const i of items) {
    const label = dayLabel(i.date);
    if (label !== last) { html += `<div class="day">${label}</div>`; last = label; }
    html += card(i);
  }
  $("#list").innerHTML = html;
}

function renderSettings() {
  document.querySelectorAll("#langSeg button").forEach((b) => b.classList.toggle("on", b.dataset.lang === state.prefs.lang));
  $("#hideRead").checked = state.prefs.hideRead;
  $("#showImages").checked = state.prefs.showImages;
  const src = state.data?.sources || [];
  $("#sources").innerHTML = src.length ? src.map((s) => `<li><span>${esc(s.name)}<br><small class="muted">${CAT_LABEL[s.category] || ""}</small></span>
    ${s.ok ? `<span class="ok">✓ ${s.count}</span>` : `<span class="err">✗ ${esc(s.error || "error")}</span>`}</li>`).join("")
    : '<li class="muted">Sin información</li>';
}

// --- eventos ---
$("#tabs").addEventListener("click", (e) => {
  const b = e.target.closest(".tab");
  if (!b) return;
  state.cat = b.dataset.cat;
  store.set("cat", state.cat);
  render();
  window.scrollTo({ top: 0 });
});

$("#list").addEventListener("click", (e) => {
  const save = e.target.closest("[data-save]");
  if (save) {
    e.preventDefault();
    const id = save.dataset.save;
    if (state.saved[id]) { delete state.saved[id]; toast("Quitada de guardadas"); }
    else {
      const d = state.data || {};
      const item = [...(d.items || []), ...(d.top || []), ...(d.kev || []), ...(d.papers || [])].find((i) => i.id === id);
      if (item) { state.saved[id] = item; toast("Guardada ★"); }
    }
    store.set("saved", state.saved);
    render();
    return;
  }
  const a = e.target.closest(".card");
  if (a) {
    state.read.add(a.dataset.id);
    saveRead();
    a.classList.add("read");
    setTimeout(renderTabs, 300);
  }
});

let searchT;
$("#search").addEventListener("input", (e) => {
  clearTimeout(searchT);
  searchT = setTimeout(() => { state.q = e.target.value.trim(); render(); }, 150);
});

$("#btnRefresh").addEventListener("click", () => load(true));

const sheet = $("#sheet");
$("#btnSettings").addEventListener("click", () => { renderSettings(); sheet.classList.remove("hidden"); });
sheet.addEventListener("click", (e) => { if (e.target.closest("[data-close]")) sheet.classList.add("hidden"); });
$("#langSeg").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  state.prefs.lang = b.dataset.lang; store.set("prefs", state.prefs); renderSettings(); render();
});
$("#hideRead").addEventListener("change", (e) => { state.prefs.hideRead = e.target.checked; store.set("prefs", state.prefs); render(); });
$("#showImages").addEventListener("change", (e) => { state.prefs.showImages = e.target.checked; store.set("prefs", state.prefs); render(); });
$("#btnMarkAll").addEventListener("click", () => {
  const items = visibleItems();
  items.forEach((i) => state.read.add(i.id));
  saveRead(); render(); sheet.classList.add("hidden");
  toast(`${items.length} marcadas como leídas`);
});

// Pull-to-refresh sencillo
(() => {
  let y0 = null, pulling = false;
  const ptr = $("#ptr");
  window.addEventListener("touchstart", (e) => { if (window.scrollY <= 0 && sheet.classList.contains("hidden")) y0 = e.touches[0].clientY; }, { passive: true });
  window.addEventListener("touchmove", (e) => {
    if (y0 === null) return;
    pulling = e.touches[0].clientY - y0 > 90;
    ptr.classList.toggle("show", pulling);
  }, { passive: true });
  window.addEventListener("touchend", () => {
    if (pulling) load(true);
    y0 = null; pulling = false; ptr.classList.remove("show");
  });
})();

// Recarga al volver a la app si han pasado más de 10 min
let lastLoad = Date.now();
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") {
    if (Date.now() - lastLoad > 10 * 60 * 1000) { lastLoad = Date.now(); load(); }
    else render(); // refresca los "hace X min"
  }
});

if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});

state.data = store.get("cache", null);
if (state.data) render();
load();
