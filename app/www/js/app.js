import { S, act, boot, http, login, logout, onChange, refresh, trySync, lineKeyPayload, reqKeyPayload } from "./api.js";
import { playSplash } from "./splash.js";
import { openScanner } from "./scanner.js";
import { renderPanel } from "./panel.js";
import { renderSettings } from "./settings.js";
import { icon } from "./icons.js";
import { setupPush, unregisterPush } from "./push.js";
import { bioAvailable, bioForget, bioGetCredentials, bioSave, bioSaved, bioUser } from "./biometric.js";

// ---------- utilidades ----------
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const fmt = (n) => (n == null ? "-" : Number(n).toLocaleString("es-NI", { maximumFractionDigits: 2 }));
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const STATUS = { pendiente: "Pendiente", aprobada: "Aprobada", rechazada: "Rechazada", entregada_parcial: "Entrega parcial", entregada: "Entregada", cerrada: "Cerrada", cancelada: "Cancelada" };
export const statusTag = (r) => `<span class="tag ${r.status}">${STATUS[r.status] || r.status}</span>` +
  (r.needs_review ? ' <span class="tag review">Revisar</span>' : "") + (r.local ? ' <span class="tag local">Sin enviar</span>' : "");
const ubic = (i) => [i.ubicacion_grupo, i.ubicacion_estante].filter(Boolean).join(" · ") || "Sin ubicación";
const when = (iso) => (iso ? new Date(iso).toLocaleString("es-NI", { dateStyle: "short", timeStyle: "short", timeZone: "America/Managua" }) : "");

export function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg; t.className = err ? "err" : "";
  clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.add("hidden"), 3800);
}
export function modal(html) {
  const m = $("#modal");
  m.innerHTML = `<div class="sheet">${html}</div>`; m.classList.remove("hidden");
  m.onclick = (e) => { if (e.target === m) closeModal(); };
  return m.firstElementChild;
}
export function closeModal() { const m = $("#modal"); m.classList.add("hidden"); m.innerHTML = ""; window.dispatchEvent(new Event("modal-closed")); }

// ---------- estado de la interfaz ----------
const ui = { tab: null, cart: [], q: "", cat: null, ubic: "", reqFilter: "pendiente" };

const TABS = {
  trabajador: [["catalogo", "catalogo", "Catálogo"], ["carrito", "carrito", "Solicitud"], ["mis", "mis", "Mis pedidos"]],
  encargado: [["inventario", "inventario", "Inventario"], ["entregas", "entregas", "Entregas"], ["catalogo", "catalogo", "Pedir"], ["carrito", "carrito", "Solicitud"], ["mis", "mis", "Mis pedidos"]],
  admin: [["solicitudes", "solicitudes", "Solicitudes"], ["panel", "panel", "Panel"], ["inventario", "inventario", "Inventario"], ["entregas", "entregas", "Entregas"], ["ajustes", "ajustes", "Ajustes"]],
};

let lastTab = null;
let renderedSnap = null;
const navBadges = () => ({
  carrito: ui.cart.length,
  solicitudes: S.snap.requests.filter((r) => r.status === "pendiente").length,
  entregas: S.snap.requests.filter((r) => ["aprobada", "entregada_parcial"].includes(r.status)).length,
});
const syncText = () => (S.syncing ? "Sincronizando…" : !S.online ? `Sin conexión${S.queue.length ? ` · ${S.queue.length} por enviar` : ""}` : S.queue.length ? `${S.queue.length} por enviar` : "Sincronizado");

// Solo refresca el indicador de sincronización y los contadores, sin tocar la pantalla
function updateChrome() {
  const b = $("#syncBtn");
  if (b) { b.textContent = syncText(); b.classList.toggle("off", !S.online || S.queue.length > 0); }
  const badges = navBadges();
  $$("nav.tabs button[data-tab]").forEach((btn) => {
    const n = badges[btn.dataset.tab], old = btn.querySelector(".badge");
    if (n) { if (old) old.textContent = n; else btn.insertAdjacentHTML("beforeend", `<span class="badge">${n}</span>`); }
    else if (old) old.remove();
  });
}

// ¿Hay alguien escribiendo o con un formulario a medio llenar?
function isEditing() {
  const v = $("#view");
  if (!v) return false;
  const a = document.activeElement;
  if (a && v.contains(a) && ["INPUT", "TEXTAREA", "SELECT"].includes(a.tagName) && a.id !== "q") return true;
  return !!v.querySelector("[data-dirty]");
}
document.addEventListener("input", (e) => {
  const v = $("#view");
  if (v && v.contains(e.target) && e.target.id !== "q") e.target.dataset.dirty = "1";
});

function render() {
  const app = $("#app");
  const sameTab = lastTab === ui.tab;
  const chipsPos = sameTab ? $$(".chips").map((c) => c.scrollLeft) : [];
  const pageY = sameTab ? window.scrollY : 0;
  if (!S.token) return renderLogin(app);
  const tabs = TABS[S.user.role];
  if (!tabs.some((t) => t[0] === ui.tab)) ui.tab = tabs[0][0];
  const badges = navBadges();
  const syncTxt = syncText();
  renderedSnap = S.snap;
  document.body.classList.add("has-nav");
  document.body.classList.toggle("nav-off", navOff());
  app.innerHTML = `
    <header class="top">
      <button class="menu-btn" id="menuBtn" title="Mostrar u ocultar el menú">☰</button>
      <div class="title">Inventario HEMCO<span class="who">${esc(S.user.full_name)} · ${esc(S.snap.cargos?.find((c) => c.id === S.user.cargo_id)?.name || S.user.role)}</span></div>
      <button class="sync ${!S.online || S.queue.length ? "off" : ""}" id="syncBtn">${syncTxt}</button>
      <button class="sync logout" id="logoutBtn" title="Cerrar sesión">${icon("salir")}<span>Cerrar sesión</span></button>
    </header>
    <main id="view"></main>
    <nav class="tabs"><div class="navlogo"><img src="icons/logo.png" alt="Mineros Nicaragua"></div>${tabs.map(([k, ic, label]) => `<button data-tab="${k}" class="${ui.tab === k ? "on" : ""}">${icon(ic)}${label}${badges[k] ? `<span class="badge">${badges[k]}</span>` : ""}</button>`).join("")}<button class="navhide navout" id="navOut">Cerrar sesión</button><button class="navhide" id="navHide">« Esconder menú</button></nav>`;
  $$("nav.tabs button[data-tab]").forEach((b) => (b.onclick = () => { ui.tab = b.dataset.tab; render(); window.scrollTo(0, 0); trySync({ maxAge: 60_000 }); }));
  $("#syncBtn").onclick = () => trySync({ force: true });
  $("#navHide").onclick = () => $("#menuBtn").click();
  const doLogout = async () => { if (!confirm("¿Cerrar sesión?")) return; await unregisterPush(); await logout(); ui.cart = []; render(); };
  $("#logoutBtn").onclick = doLogout;
  $("#navOut").onclick = doLogout;
  $("#menuBtn").onclick = () => {
    document.body.classList.add("anim");
    const off = !document.body.classList.contains("nav-off");
    document.body.classList.toggle("nav-off", off);
    try { localStorage.setItem("nav_off", off ? "1" : "0"); } catch { /* sin almacenamiento */ }
  };
  VIEWS[ui.tab]($("#view"));
  lastTab = ui.tab;
  // Los filtros quedan donde estaban y el elegido siempre a la vista
  $$(".chips").forEach((c, i) => {
    if (chipsPos[i] != null) c.scrollLeft = chipsPos[i];
    const on = c.querySelector(".chip.on");
    if (on) {
      const cr = c.getBoundingClientRect(), r = on.getBoundingClientRect();
      if (r.left < cr.left) c.scrollLeft -= cr.left - r.left + 16;
      else if (r.right > cr.right) c.scrollLeft += r.right - cr.right + 16;
    }
  });
  if (sameTab) window.scrollTo(0, pageY);
}
export const rerender = render;
function navOff() { try { return localStorage.getItem("nav_off") === "1"; } catch { return false; } }

// ---------- login ----------
let bioAutoTried = false;
function renderLogin(app) {
  // La huella se pide sola solo la primera vez que aparece esta pantalla al abrir la app
  const autoBio = !bioAutoTried; bioAutoTried = true;
  document.body.classList.remove("has-nav", "nav-off");
  app.innerHTML = `
    <div class="login">
      <div class="brand"><img src="icons/logo.png" alt="Mineros Nicaragua"><div>Inventario de herramientas y materiales</div></div>
      <div id="bioBox" class="hidden" style="margin-bottom:12px">
        <button class="btn block" id="bioBtn" type="button">Entrar con huella</button>
        <p class="muted small" style="text-align:center;margin:8px 0 0">o escribí tu usuario y contraseña</p>
      </div>
      <form id="lf" class="card">
        <label>Usuario o cédula</label><input name="u" autocomplete="username" autocapitalize="none" required>
        <label>Contraseña</label><input name="p" type="password" autocomplete="current-password" required>
        <div style="height:14px"></div>
        <button class="btn block">Entrar</button>
        <p class="muted small" style="text-align:center">La primera vez necesitás internet. Después la app funciona sin señal.</p>
      </form>
      <p id="bioForgetBox" class="hidden" style="text-align:center"><button class="btn alt sm" id="bioForget" type="button">Dejar de usar la huella en este teléfono</button></p>
    </div>`;

  const enter = async (u, p, fromBio) => {
    await login(u, p);
    ui.tab = null; render(); setupPush(onPush);
    // Ofrecer la huella después de entrar con contraseña (solo en la APK)
    if (!fromBio && (await bioAvailable()) && (!(await bioSaved()) || bioUser() !== u)) {
      if (confirm("¿Querés entrar con tu huella la próxima vez?")) {
        if (await bioSave(u, p)) toast("Listo: la próxima vez entrás con tu huella");
      }
    }
  };

  $("#lf").onsubmit = async (e) => {
    e.preventDefault();
    const btn = $("button", e.target); btn.disabled = true;
    try { await enter(e.target.u.value.trim(), e.target.p.value, false); }
    catch (err) { toast(err.status === 0 ? "No hay conexión con el servidor" : err.message, true); }
    finally { btn.disabled = false; }
  };

  const bioLogin = async () => {
    const c = await bioGetCredentials();
    if (!c) return;
    try { await enter(c.username, c.password, true); }
    catch (err) {
      if (err.status === 401) { await bioForget(); toast("Tu contraseña cambió. Entrá con la contraseña nueva y volvé a activar la huella.", true); renderLogin(app); }
      else toast(err.status === 0 ? "No hay conexión con el servidor" : err.message, true);
    }
  };

  bioSaved().then((saved) => {
    if (!saved || !$("#bioBox")) return;
    $("#bioBox").classList.remove("hidden"); $("#bioForgetBox").classList.remove("hidden");
    const u = bioUser(); if (u) $("#bioBtn").textContent = `Entrar con huella (${u})`;
    $("#bioBtn").onclick = bioLogin;
    $("#bioForget").onclick = async () => { await bioForget(); toast("Huella desactivada en este teléfono"); renderLogin(app); };
    if (autoBio) bioLogin();  // al abrir la app, pide la huella directo
  });
}

// ---------- catálogo (pedir) ----------
function filteredItems() {
  const q = ui.q.toLowerCase();
  return S.snap.items.filter((i) => (!ui.cat || i.category_id === ui.cat) && (!ui.ubic || String(i.ubicacion_id) === ui.ubic) &&
    (!q || i.name.toLowerCase().includes(q) || (i.barcode || "") === ui.q));
}

function searchBar(root, onScan) {
  const grupos = S.snap.ubicaciones;
  root.insertAdjacentHTML("beforeend", `
    <div class="row" style="margin-bottom:10px"><input class="grow" id="q" placeholder="Buscar artículo o código…" value="${esc(ui.q)}"><button class="btn" id="scan">${icon("camara")}<span>Escanear</span></button></div>
    <div class="chips"><button class="chip ${!ui.cat ? "on" : ""}" data-cat="">Todo</button>${S.snap.categories.map((c) => `<button class="chip ${ui.cat === c.id ? "on" : ""}" data-cat="${c.id}">${esc(c.name)}</button>`).join("")}</div>
    <select id="ubic" style="margin-bottom:12px"><option value="">Todas las ubicaciones</option>${grupos.map((u) => `<option value="${u.id}" ${ui.ubic === String(u.id) ? "selected" : ""}>${esc(u.grupo)}${u.estante ? " · " + esc(u.estante) : ""}</option>`).join("")}</select>
    <div id="list"></div>`);
  const q = $("#q", root);
  q.oninput = () => { ui.q = q.value; drawList(); };
  $$(".chip", root).forEach((c) => (c.onclick = () => { ui.cat = c.dataset.cat ? Number(c.dataset.cat) : null; render(); }));
  $("#ubic", root).onchange = (e) => { ui.ubic = e.target.value; render(); };
  $("#scan", root).onclick = () => openScanner(onScan);
  let drawList = () => {};
  return (fn) => { drawList = fn; fn(); };
}

function renderCatalog(root) {
  root.innerHTML = `<h2>Catálogo</h2>`;
  const setList = searchBar(root, (code) => {
    const it = S.snap.items.find((i) => i.barcode === code);
    if (!it) return toast(`Código ${code} no registrado`, true);
    addToCart(it);
  });
  setList(() => {
    const items = filteredItems().slice(0, 200);
    $("#list", root).innerHTML = items.length ? items.map((i) => `
      <div class="card row">
        <div class="grow"><div class="name">${esc(i.name)}</div><div class="muted">${esc(i.category || "")} · ${esc(ubic(i))}</div></div>
        <div class="stock ${i.available <= 0 ? "low" : ""}">${fmt(i.available)}<div class="muted small">${esc(i.unit)}</div></div>
        <button class="btn sm" data-add="${i.id}" title="Agregar a la solicitud">Agregar</button>
      </div>`).join("") : `<div class="empty">No hay artículos con ese filtro</div>`;
    $$("[data-add]", root).forEach((b) => (b.onclick = () => addToCart(S.snap.items.find((i) => i.id === Number(b.dataset.add)))));
  });
}

function addToCart(it) {
  if (it.id < 0) return toast("Este artículo nuevo aún no se sincronizó; esperá a tener señal", true);
  const ex = ui.cart.find((c) => c.item_id === it.id);
  if (ex) ex.qty += 1; else ui.cart.push({ item_id: it.id, qty: 1, returnable: !!it.default_returnable });
  toast(`${it.name} agregado a la solicitud`);
  render();
}

function renderCart(root) {
  const items = ui.cart.map((c) => ({ ...c, it: S.snap.items.find((i) => i.id === c.item_id) })).filter((c) => c.it);
  if (!items.length) { root.innerHTML = `<h2>Nueva solicitud</h2><div class="empty">Todavía no agregaste artículos.<br><br><button class="btn" id="go">Ir al catálogo</button></div>`; $("#go").onclick = () => { ui.tab = "catalogo"; render(); }; return; }
  root.innerHTML = `<h2>Nueva solicitud</h2>
    ${items.map((c, k) => `<div class="card">
      <div class="row"><div class="grow name">${esc(c.it.name)}</div><button class="btn alt sm" data-del="${k}">Quitar</button></div>
      <div class="row" style="margin-top:8px"><span class="muted">Cantidad</span><input class="qty" type="number" min="0.01" step="any" inputmode="decimal" data-qty="${k}" value="${c.qty}"><span class="muted small">disp. ${fmt(c.it.available)} ${esc(c.it.unit)}</span></div>
      <div class="row" style="margin-top:8px">
        <button class="chip ${c.returnable ? "on" : ""}" data-ret="${k}" data-v="1">Se devuelve</button>
        <button class="chip ${!c.returnable ? "on" : ""}" data-ret="${k}" data-v="0">Uso único</button>
      </div></div>`).join("")}
    <div class="card">
      <label>¿En qué plantel se usará?</label><select id="planta">${S.snap.plantas.map((p) => `<option value="${p.id}">${esc(p.name)}</option>`).join("")}</select>
      <label>¿En qué área se usará?</label><select id="area"><option value="">Elegí un área…</option>${S.snap.areas.map((a) => `<option value="${a.id}">${esc(a.name)}</option>`).join("")}</select>
      <label>Comentario (opcional)</label><textarea id="comment" rows="2"></textarea>
      <div style="height:12px"></div><button class="btn block" id="send">Enviar solicitud</button>
    </div>`;
  $$("[data-del]", root).forEach((b) => (b.onclick = () => { ui.cart.splice(Number(b.dataset.del), 1); render(); }));
  $$("[data-qty]", root).forEach((i) => (i.onchange = () => { ui.cart[Number(i.dataset.qty)].qty = Number(i.value); }));
  $$("[data-ret]", root).forEach((b) => (b.onclick = () => { ui.cart[Number(b.dataset.ret)].returnable = b.dataset.v === "1"; render(); }));
  $("#send").onclick = async () => {
    const area = Number($("#area").value), planta = Number($("#planta").value);
    if (!area) return toast("Elegí el área donde se usará", true);
    if (ui.cart.some((c) => !(c.qty > 0))) return toast("Revisá las cantidades", true);
    await act("create_request", { planta_id: planta, area_id: area, comment: $("#comment").value || null, lines: ui.cart.map((c) => ({ ...c })) });
    ui.cart = []; ui.tab = "mis"; render();
    toast(S.online ? "Solicitud enviada" : "Solicitud guardada. Se enviará al recuperar señal");
  };
}

// ---------- solicitudes ----------
const linesOf = (r) => S.snap.lines.filter((l) => (r.id && l.request_id === r.id) || (!r.id && l.request_client_id === r.client_id));

function reqCard(r, body = "") {
  return `<div class="card">
    <div class="row"><div class="grow"><span class="name">#${r.id ?? "nuevo"} · ${esc(r.worker)}</span><div class="muted small">${when(r.created_at)} · ${esc(r.planta)} · ${esc(r.area)}</div></div>${statusTag(r)}</div>
    ${r.comment ? `<div class="muted" style="margin-top:6px">“${esc(r.comment)}”</div>` : ""}
    ${r.reject_reason ? `<div class="muted" style="margin-top:6px">Motivo: ${esc(r.reject_reason)}</div>` : ""}
    ${r.review_note && r.needs_review ? `<div class="small" style="margin-top:6px;color:var(--naranja)">Revisar: ${esc(r.review_note)}</div>` : ""}
    ${body || `<table style="margin-top:8px">${linesOf(r).map((l) => `<tr><td>${esc(l.item)}</td><td>${fmt(l.qty_approved ?? l.qty_requested)}</td><td class="muted small">${l.returnable ? "se devuelve" : "uso único"}</td></tr>`).join("")}</table>`}
  </div>`;
}

function renderMine(root) {
  const mine = S.snap.requests.filter((r) => r.worker_id === S.user.id);
  root.innerHTML = `<h2>Mis solicitudes</h2>` + (mine.length ? mine.map((r) => reqCard(r) + (r.status === "pendiente" ? `<div style="margin:-6px 0 12px"><button class="btn alt sm" data-cancel="${r.id ?? ""}" data-cid="${r.client_id}">Cancelar #${r.id ?? "nuevo"}</button></div>` : "")).join("") : `<div class="empty">Aún no hiciste solicitudes</div>`);
  $$("[data-cancel]", root).forEach((b) => (b.onclick = async () => {
    const r = S.snap.requests.find((x) => x.client_id === b.dataset.cid);
    await act("cancel", reqKeyPayload(r)); render();
  }));
}

function renderAdminRequests(root) {
  const f = ui.reqFilter;
  const list = S.snap.requests.filter((r) => (f === "todas" ? true : f === "revisar" ? r.needs_review : r.status === f));
  root.innerHTML = `<h2>Solicitudes</h2>
    <div class="chips">${[["pendiente", "Pendientes"], ["aprobada", "Aprobadas"], ["revisar", "Para revisar"], ["todas", "Todas"]].map(([k, l]) => `<button class="chip ${f === k ? "on" : ""}" data-f="${k}">${l}</button>`).join("")}</div>
    ${list.length ? list.map((r) => {
      if (r.status !== "pendiente") return reqCard(r, f === "revisar" ? `<div style="margin-top:8px"><button class="btn sm" data-resolve="${r.id}">Marcar revisada</button></div>` : "");
      const body = `<table style="margin-top:8px">${linesOf(r).map((l) => { const it = S.snap.items.find((i) => i.id === l.item_id);
        return `<tr><td>${esc(l.item)}<div class="muted small">disp. ${fmt(it?.available)} · ${l.returnable ? "se devuelve" : "uso único"}</div></td>
          <td><input class="qty" type="number" min="0" step="any" data-appr="${l.id}" value="${l.qty_requested}"></td></tr>`; }).join("")}</table>
        <div class="row" style="margin-top:10px"><button class="btn" data-ok="${r.client_id}">Aprobar</button><input class="grow" placeholder="Motivo si rechazás" data-reason="${r.client_id}"><button class="btn danger sm" data-no="${r.client_id}">Rechazar</button></div>`;
      return reqCard(r, body);
    }).join("") : `<div class="empty">No hay solicitudes aquí</div>`}`;
  $$("[data-f]", root).forEach((b) => (b.onclick = () => { ui.reqFilter = b.dataset.f; render(); }));
  const byCid = (cid) => S.snap.requests.find((x) => x.client_id === cid);
  $$("[data-ok]", root).forEach((b) => (b.onclick = async () => {
    const r = byCid(b.dataset.ok);
    const approved = {}; let warn = [];
    linesOf(r).forEach((l) => { const v = Number($(`[data-appr="${l.id}"]`, root).value); approved[l.id] = v;
      const it = S.snap.items.find((i) => i.id === l.item_id); if (it && v > it.available) warn.push(`${it.name} (disp. ${fmt(it.available)})`); });
    if (warn.length && !confirm("No alcanza el stock de: " + warn.join(", ") + ". ¿Aprobar igual?")) return;
    if (!r.id) return toast("Esta solicitud aún no llegó al servidor", true);
    await act("approve", { request_id: r.id, approved }); toast("Solicitud aprobada"); render();
  }));
  $$("[data-no]", root).forEach((b) => (b.onclick = async () => {
    const reason = $(`[data-reason="${b.dataset.no}"]`, root).value.trim();
    if (!reason) return toast("Escribí el motivo del rechazo", true);
    await act("reject", { ...reqKeyPayload(byCid(b.dataset.no)), reason }); toast("Solicitud rechazada"); render();
  }));
  $$("[data-resolve]", root).forEach((b) => (b.onclick = async () => {
    try { await http("POST", `/api/requests/${b.dataset.resolve}/resolve-review`, { note: "" }); await refresh(); toast("Marcada como revisada"); }
    catch (e) { toast(e.message, true); }
  }));
}

// ---------- entregas y devoluciones ----------
function renderDeliveries(root) {
  const toDeliver = S.snap.requests.filter((r) => ["aprobada", "entregada_parcial"].includes(r.status));
  const out = S.snap.lines.filter((l) => l.returnable && l.qty_delivered > l.qty_returned + l.qty_lost);
  root.innerHTML = `<h2>Entregas</h2>
    ${toDeliver.length ? toDeliver.map((r) => reqCard(r, `<table style="margin-top:8px">${linesOf(r).map((l) => {
      const pend = Math.max((l.qty_approved ?? l.qty_requested) - l.qty_delivered, 0);
      const it = S.snap.items.find((i) => i.id === l.item_id);
      return `<tr><td>${esc(l.item)}<div class="muted small">entregado ${fmt(l.qty_delivered)} de ${fmt(l.qty_approved ?? l.qty_requested)} · stock ${fmt(it?.stock)}</div></td>
        <td><input class="qty" type="number" min="0" step="any" data-dq="${l.id}" value="${pend}"></td></tr>`; }).join("")}</table>
      <div class="row" style="margin-top:10px"><button class="btn" data-deliver="${r.client_id}">Registrar entrega</button>${S.user.role === "admin" && r.id ? `<button class="btn alt sm" data-close="${r.id}">Cerrar sin entregar el resto</button>` : ""}</div>`)).join("") : `<div class="empty">No hay solicitudes aprobadas por entregar</div>`}
    <h3>Pendientes de devolución</h3>
    ${out.length ? out.map((l) => { const r = S.snap.requests.find((x) => x.id === l.request_id || (x.client_id && x.client_id === l.request_client_id));
      const fuera = l.qty_delivered - l.qty_returned - l.qty_lost;
      return `<div class="card"><div class="row"><div class="grow"><div class="name">${esc(l.item)}</div><div class="muted small">${esc(r?.worker)} · solicitud #${r?.id ?? "nuevo"} · fuera: ${fmt(fuera)}</div></div></div>
        <div class="row" style="margin-top:8px"><input class="qty" type="number" min="0.01" step="any" data-rq="${l.id}" value="${fuera}">
        <select data-rc="${l.id}" style="width:auto;flex:1"><option value="bueno">Buen estado</option><option value="danado">Dañado</option><option value="perdido">Perdido</option></select>
        <button class="btn sm" data-ret="${l.id}">Devolver</button></div></div>`; }).join("") : `<div class="empty">Nada pendiente de devolución</div>`}`;
  $$("[data-deliver]", root).forEach((b) => (b.onclick = async () => {
    const r = S.snap.requests.find((x) => x.client_id === b.dataset.deliver);
    if (!r.id) return toast("Esta solicitud aún no llegó al servidor; sincronizá primero", true);
    const quantities = {};
    linesOf(r).forEach((l) => { const v = Number($(`[data-dq="${l.id}"]`, root).value); if (v > 0) quantities[l.id] = v; });
    if (!Object.keys(quantities).length) return toast("Indicá cuánto se entrega", true);
    await act("deliver", { request_id: r.id, quantities }); toast("Entrega registrada"); render();
  }));
  $$("[data-close]", root).forEach((b) => (b.onclick = async () => {
    if (!confirm("¿Cerrar la solicitud y liberar lo que faltaba entregar?")) return;
    await act("close", { request_id: Number(b.dataset.close) }); toast("Solicitud cerrada"); render();
  }));
  $$("[data-ret]", root).forEach((b) => (b.onclick = async () => {
    const l = S.snap.lines.find((x) => String(x.id) === b.dataset.ret);
    const qty = Number($(`[data-rq="${b.dataset.ret}"]`, root).value), condition = $(`[data-rc="${b.dataset.ret}"]`, root).value;
    if (!(qty > 0) || qty > l.qty_delivered - l.qty_returned - l.qty_lost) return toast("No se puede devolver más de lo entregado", true);
    await act("return", { ...lineKeyPayload(l), qty, condition }); toast("Devolución registrada"); render();
  }));
}

// ---------- inventario (encargado / admin) ----------
function renderInventory(root) {
  root.innerHTML = `<div class="row" style="margin-bottom:14px"><h2 class="grow" style="margin:0">Inventario</h2><button class="btn" id="newItem">${icon("mas")}<span>Nuevo</span></button></div>`;
  $("#newItem", root).onclick = () => itemForm(null);
  const setList = searchBar(root, (code) => {
    const it = S.snap.items.find((i) => i.barcode === code);
    if (it) itemDetail(it); else { toast(`Código nuevo: ${code}. Ponele nombre.`); itemForm(null, code); }
  });
  setList(() => {
    const items = filteredItems().slice(0, 300);
    let last = null;
    $("#list", root).innerHTML = items.length ? items.map((i) => {
      const g = ubic(i); const head = g !== last ? `<h3>${esc(g)}</h3>` : ""; last = g;
      return `${head}<div class="card row" data-item="${i.id}" style="cursor:pointer">
        <div class="grow"><div class="name">${esc(i.name)} ${i.local ? '<span class="tag local">Sin enviar</span>' : ""}</div><div class="muted small">${esc(i.category || "")}${i.barcode ? " · " + esc(i.barcode) : ""}${i.condition_note ? " · " + esc(i.condition_note) : ""}</div></div>
        <div class="stock ${i.stock <= i.min_stock && i.min_stock > 0 ? "low" : ""}">${fmt(i.stock)}<div class="muted small">${i.reserved ? "reserv. " + fmt(i.reserved) : esc(i.unit)}</div></div></div>`;
    }).join("") : `<div class="empty">No hay artículos con ese filtro</div>`;
    $$("[data-item]", root).forEach((c) => (c.onclick = () => itemDetail(S.snap.items.find((i) => i.id === Number(c.dataset.item)))));
  });
}

function itemDetail(it) {
  const sheet = modal(`<h2>${esc(it.name)}</h2>
    <div class="muted">${esc(it.category || "")} · ${esc(ubic(it))}${it.barcode ? " · código " + esc(it.barcode) : ""}</div>
    <div class="grid2" style="margin-top:12px"><div class="card"><div class="muted small">Existencia</div><div class="stock" style="text-align:left;font-size:22px">${fmt(it.stock)} ${esc(it.unit)}</div></div>
    <div class="card"><div class="muted small">Disponible</div><div class="stock" style="text-align:left;font-size:22px">${fmt(it.available)}</div></div></div>
    <label>Entrada de material (cantidad que llega)</label><div class="row"><input class="grow" type="number" min="0.01" step="any" inputmode="decimal" id="entQty">
      ${it.pack_unit ? `<select id="entMode" style="width:auto"><option value="u">${esc(it.unit)}</option><option value="p">${esc(it.pack_unit)} (${fmt(it.pack_size)} ${esc(it.unit)})</option></select>` : `<span class="muted">${esc(it.unit)}</span>`}
      <button class="btn" id="ent">Sumar</button></div>
    ${it.pack_unit ? `<div class="muted small" id="entHint">1 ${esc(it.pack_unit)} = ${fmt(it.pack_size)} ${esc(it.unit)}</div>` : ""}
    <label>Ajuste por conteo (existencia real)</label><div class="row"><input class="qty" type="number" min="0" step="any" id="adjQty" value="${it.stock}"><input class="grow" id="adjNote" placeholder="Motivo del ajuste"><button class="btn warn" id="adj">Ajustar</button></div>
    <div class="row" style="margin-top:16px"><button class="btn alt grow" id="edit">Editar</button><button class="btn danger" id="del">Dar de baja</button><button class="btn alt" id="close">Cerrar</button></div>`);
  const isTemp = it.id < 0;
  $("#close", sheet).onclick = closeModal;
  const hint = $("#entHint", sheet);
  if (hint) {
    const upd = () => { const n = Number($("#entQty", sheet).value) || 0;
      hint.textContent = $("#entMode", sheet).value === "p" && n ? `${fmt(n)} ${it.pack_unit} = ${fmt(n * it.pack_size)} ${it.unit}` : `1 ${it.pack_unit} = ${fmt(it.pack_size)} ${it.unit}`; };
    $("#entQty", sheet).oninput = upd; $("#entMode", sheet).onchange = upd;
  }
  $("#ent", sheet).onclick = async () => {
    const n = Number($("#entQty", sheet).value);
    if (!(n > 0)) return toast("Indicá la cantidad", true);
    if (isTemp) return toast("Sincronizá primero el artículo nuevo", true);
    const packs = it.pack_unit && $("#entMode", sheet).value === "p";
    const qty = packs ? n * it.pack_size : n;
    const note = packs ? `${fmt(n)} ${it.pack_unit} × ${fmt(it.pack_size)} ${it.unit}` : null;
    await act("stock_entry", { item_id: it.id, qty, note }); closeModal(); toast(`Entrada registrada: ${fmt(qty)} ${it.unit}`); render();
  };
  $("#adj", sheet).onclick = async () => {
    const v = Number($("#adjQty", sheet).value), note = $("#adjNote", sheet).value.trim();
    if (!(v >= 0)) return toast("Existencia inválida", true);
    if (!note) return toast("Escribí el motivo del ajuste", true);
    if (isTemp) return toast("Sincronizá primero el artículo nuevo", true);
    await act("stock_adjust", { item_id: it.id, new_stock: v, note }); closeModal(); toast("Ajuste registrado"); render();
  };
  $("#edit", sheet).onclick = () => (isTemp ? toast("Sincronizá primero el artículo nuevo", true) : itemForm(it));
  $("#del", sheet).onclick = async () => {
    if (!confirm(`¿Dar de baja "${it.name}"? Su historial se conserva.`)) return;
    try { await http("DELETE", `/api/items/${it.id}`); await refresh(); closeModal(); toast("Artículo dado de baja"); }
    catch (e) { toast(e.status === 0 ? "Necesitás conexión para dar de baja" : e.message, true); }
  };
}

function itemForm(it, barcode = "") {
  const v = it || { name: "", barcode, unit: "unidad", min_stock: 0, default_returnable: 0, condition_note: "", category_id: null, ubicacion_id: null };
  const sheet = modal(`<h2>${it ? "Editar artículo" : "Nuevo artículo"}</h2>
    <label>Nombre</label><input id="f_name" value="${esc(v.name)}">
    <label>Código de barras</label><div class="row"><input class="grow" id="f_bar" value="${esc(v.barcode || "")}"><button class="btn alt" id="f_scan" title="Escanear código">${icon("camara")}<span>Escanear</span></button></div>
    <label>Categoría</label><select id="f_cat"><option value="">—</option>${S.snap.categories.map((c) => `<option value="${c.id}" ${v.category_id === c.id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select>
    <label>Ubicación (locker / estante)</label><select id="f_ub"><option value="">—</option>${S.snap.ubicaciones.map((u) => `<option value="${u.id}" ${v.ubicacion_id === u.id ? "selected" : ""}>${esc(u.grupo)}${u.estante ? " · " + esc(u.estante) : ""}</option>`).join("")}</select>
    <div class="grid2"><div><label>Unidad (cómo se cuenta y se pide)</label><input id="f_unit" list="unidades" value="${esc(v.unit)}">
      <datalist id="unidades">${["unidad", "metro", "pie", "rollo", "caja", "par", "litro", "galón", "kg", "libra"].map((u) => `<option value="${u}">`).join("")}</datalist></div><div><label>Mínimo (alerta)</label><input id="f_min" type="number" min="0" step="any" value="${v.min_stock}"></div></div>
    <label>Presentación (opcional), ej. cable: 1 rollo = 100 metro</label>
    <div class="row"><span class="muted">1</span><input id="f_pu" list="presentaciones" placeholder="rollo" style="flex:1" value="${esc(v.pack_unit || "")}">
      <datalist id="presentaciones">${["rollo", "carrete", "caja", "bolsa", "paquete", "cubeta"].map((u) => `<option value="${u}">`).join("")}</datalist>
      <span class="muted">=</span><input id="f_ps" type="number" min="0" step="any" inputmode="decimal" placeholder="100" style="width:90px" value="${v.pack_size ?? ""}"><span class="muted" id="f_pu_unit">${esc(v.unit)}</span></div>
    ${it ? "" : `<label>Existencia inicial</label><input id="f_stock" type="number" min="0" step="any" value="0">`}
    <label>Estado / nota</label><input id="f_note" value="${esc(v.condition_note || "")}" placeholder="ej. incompleto, usado">
    <div class="row" style="margin-top:12px"><input type="checkbox" id="f_ret" ${v.default_returnable ? "checked" : ""}><span>Se devuelve (herramienta)</span></div>
    <div class="row" style="margin-top:16px"><button class="btn grow" id="f_save">Guardar</button><button class="btn alt" id="f_cancel">Cancelar</button></div>`);
  $("#f_cancel", sheet).onclick = closeModal;
  $("#f_unit", sheet).oninput = (e) => { $("#f_pu_unit", sheet).textContent = e.target.value || "unidad"; };
  $("#f_scan", sheet).onclick = () => openScanner((code) => { itemForm({ ...v, ...read(), barcode: code, id: it?.id }, code); }, true);
  const read = () => ({ name: $("#f_name", sheet).value.trim(), barcode: $("#f_bar", sheet).value.trim() || null,
    category_id: Number($("#f_cat", sheet).value) || null, ubicacion_id: Number($("#f_ub", sheet).value) || null,
    unit: $("#f_unit", sheet).value.trim() || "unidad", min_stock: Number($("#f_min", sheet).value) || 0,
    pack_unit: $("#f_pu", sheet).value.trim() || null, pack_size: Number($("#f_ps", sheet).value) || null,
    condition_note: $("#f_note", sheet).value.trim() || null, default_returnable: $("#f_ret", sheet).checked });
  $("#f_save", sheet).onclick = async () => {
    const data = read();
    if (!data.name) return toast("El nombre es obligatorio", true);
    if (data.pack_unit && !(data.pack_size > 0)) return toast("Indicá cuánto trae cada " + data.pack_unit, true);
    if (!data.pack_unit) { data.pack_unit = it ? "" : null; data.pack_size = null; }
    if (data.barcode && S.snap.items.some((i) => i.barcode === data.barcode && i.id !== it?.id)) return toast("Ese código ya está asignado a otro artículo", true);
    if (it && it.id) {
      try { await http("PATCH", `/api/items/${it.id}`, data); await refresh(); closeModal(); toast("Artículo actualizado"); }
      catch (e) { toast(e.status === 0 ? "Necesitás conexión para editar" : e.message, true); }
    } else {
      await act("item_create", { ...data, stock: Number($("#f_stock", sheet).value) || 0 }); closeModal(); toast("Artículo creado"); render();
    }
  };
}

const VIEWS = {
  catalogo: renderCatalog, carrito: renderCart, mis: renderMine, solicitudes: renderAdminRequests,
  entregas: renderDeliveries, inventario: renderInventory, panel: renderPanel, ajustes: renderSettings,
};

// ---------- notificaciones ----------
function onPush(n, tapped) {
  trySync({ force: true });
  if (tapped) { ui.tab = "solicitudes"; ui.reqFilter = "pendiente"; closeModal(); render(); }
  else toast(n?.title || "Nueva solicitud");
}

// ---------- arranque ----------
window.addEventListener("sync-rejected", (e) => toast("El servidor no aceptó: " + e.detail.join(" · "), true));
// Al sincronizar en segundo plano: nunca se borra lo que se está escribiendo.
// Ajustes y Panel no se redibujan solos; las listas solo si nadie está editando.
onChange(() => {
  if (!S.token || !$("#view")) return render();
  updateChrome();
  if (!$("#modal").classList.contains("hidden")) return;
  if (S.snap === renderedSnap) return;
  if (["ajustes", "panel"].includes(ui.tab) || isEditing()) return;
  render();
});

(async () => {
  const splash = playSplash();
  await boot();
  if ("serviceWorker" in navigator && location.protocol.startsWith("http") && !window.Capacitor) {
    // Cuando se publica una versión nueva, la app se recarga sola una vez
    const hadController = !!navigator.serviceWorker.controller;
    let reloaded = false;
    navigator.serviceWorker.addEventListener("controllerchange", () => {
      if (hadController && !reloaded) { reloaded = true; location.reload(); }
    });
    navigator.serviceWorker.register("sw.js", { updateViaCache: "none" }).then((r) => r.update()).catch(() => {});
  }
  await splash;
  render();
  if (S.token) { trySync({ force: true }); setupPush(onPush); }
})();

export { ui, logout };
