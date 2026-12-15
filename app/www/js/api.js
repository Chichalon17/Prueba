// Conexión con el servidor + cola de acciones sin conexión.
import { apiBase } from "./config.js";
import * as store from "./store.js";

export const S = {
  token: null, user: null,
  snap: { items: [], plantas: [], areas: [], categories: [], ubicaciones: [], requests: [], lines: [], snapshot_at: null },
  queue: [], online: navigator.onLine, syncing: false, lastError: null, listeners: new Set(),
};

export const uuid = () =>
  (crypto.randomUUID ? crypto.randomUUID() : "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0; return (c === "x" ? r : (r & 3) | 8).toString(16);
  }));

const emit = () => S.listeners.forEach((f) => f());
export const onChange = (f) => S.listeners.add(f);

export class ApiError extends Error {
  constructor(msg, status) { super(msg); this.status = status; }
}

export async function http(method, path, body) {
  let r;
  try {
    r = await fetch(apiBase() + path, {
      method,
      headers: { "Content-Type": "application/json", ...(S.token ? { Authorization: "Bearer " + S.token } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    S.online = false; emit();
    throw new ApiError("Sin conexión con el servidor", 0);
  }
  S.online = true;
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && S.token && path !== "/api/auth/login") {
    // Sesión vencida: se pide entrar de nuevo pero la cola sin enviar se conserva
    S.token = null;
    await store.set("session", { token: null, user: S.user });
    emit();
  }
  if (!r.ok) throw new ApiError(data.detail || "Error del servidor", r.status);
  return data;
}

export async function boot() {
  const saved = (await store.get("session")) || {};
  S.token = saved.token || null;
  S.user = saved.user || null;
  S.snap = (await store.get("snap")) || S.snap;
  S.queue = (await store.get("queue")) || [];
  window.addEventListener("online", () => { S.online = true; emit(); trySync({ force: true }); });
  window.addEventListener("offline", () => { S.online = false; emit(); });
  // Sincronización automática cada 5 minutos, solo con la app en pantalla
  // (cuida el límite diario de lecturas del plan gratis de Cloudflare)
  setInterval(() => { if (document.visibilityState === "visible") trySync(); }, AUTO_SYNC_MS);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") trySync({ maxAge: 2 * 60_000 });
  });
}

export async function login(username, password) {
  const r = await http("POST", "/api/auth/login", { username, password });
  const prevUser = S.user;
  S.token = r.token; S.user = r.user;
  if (prevUser && prevUser.id !== r.user.id && S.queue.length) {
    S.queue = []; await store.set("queue", []); // eran cambios de otro usuario
  }
  await store.set("session", { token: S.token, user: S.user });
  await refresh();
  trySync();
}

export async function logout() {
  if (S.queue.length && !confirm(`Hay ${S.queue.length} cambios sin enviar. Si cerrás sesión se pierden. ¿Continuar?`)) return;
  S.token = null; S.user = null; S.queue = [];
  await store.del("session"); await store.set("queue", []); await store.del("snap");
  emit();
}

const AUTO_SYNC_MS = 5 * 60_000;
let lastRefresh = 0;

export async function refresh() {
  const snap = await http("GET", "/api/sync/snapshot");
  lastRefresh = Date.now();
  // Mantener visibles las acciones locales que aún no se enviaron
  S.snap = snap;
  for (const a of S.queue) applyLocal(a);
  await store.set("snap", S.snap);
  emit();
}

// Toda acción que cambia datos pasa por aquí: se guarda en la cola, se refleja
// en pantalla de inmediato y se envía cuando hay señal.
export async function act(type, payload) {
  const a = { client_id: uuid(), type, payload, created_at: new Date().toISOString() };
  S.queue.push(a);
  applyLocal(a);
  await store.set("queue", S.queue);
  await store.set("snap", S.snap);
  emit();
  trySync();
  return a;
}

// Envía lo pendiente y trae datos nuevos. Si no había nada que enviar, solo
// pide el inventario si la copia local tiene más de maxAge (por defecto ~5 min).
export async function trySync({ force = false, maxAge = AUTO_SYNC_MS - 15_000 } = {}) {
  if (S.syncing || !S.token) return;
  if (!force && !S.queue.length && Date.now() - lastRefresh < maxAge) return;
  S.syncing = true; emit();
  const rejected = [];
  try {
    while (S.queue.length) {
      const batch = S.queue.slice(0, 25);
      const { results } = await http("POST", "/api/sync", { actions: batch });
      const done = new Set(results.map((r) => r.client_id));
      results.filter((r) => r.status === "rejected").forEach((r) => rejected.push(r.message));
      S.queue = S.queue.filter((a) => !done.has(a.client_id));
      await store.set("queue", S.queue);
    }
    await refresh();
    S.lastError = null;
  } catch (e) {
    S.lastError = e.message;
  } finally {
    S.syncing = false; emit();
  }
  if (rejected.length) window.dispatchEvent(new CustomEvent("sync-rejected", { detail: rejected }));
}

// ---------- reflejo local (optimista) ----------
const findReq = (p) => S.snap.requests.find((r) => (p.request_id && r.id === p.request_id) || (p.request_client_id && r.client_id === p.request_client_id));
const findItem = (id) => S.snap.items.find((i) => i.id === Number(id));

function applyLocal(a) {
  const p = a.payload, now = a.created_at;
  if (a.type === "create_request") {
    const pl = S.snap.plantas.find((x) => x.id === p.planta_id), ar = S.snap.areas.find((x) => x.id === p.area_id);
    S.snap.requests.unshift({ id: null, client_id: a.client_id, worker_id: S.user.id, worker: S.user.full_name, status: "pendiente",
      planta_id: p.planta_id, area_id: p.area_id, planta: pl?.name, area: ar?.name, comment: p.comment, created_at: now,
      n_lines: p.lines.length, needs_review: 0, local: true });
    p.lines.forEach((ln, i) => S.snap.lines.push({ id: `${a.client_id}:${i}`, request_id: null, request_client_id: a.client_id,
      item_id: ln.item_id, item: findItem(ln.item_id)?.name, qty_requested: ln.qty, qty_approved: null, qty_delivered: 0,
      qty_returned: 0, qty_lost: 0, returnable: ln.returnable ? 1 : 0 }));
    return;
  }
  const req = findReq(p);
  const linesOf = (r) => S.snap.lines.filter((l) => (r.id && l.request_id === r.id) || (r.client_id && l.request_client_id === r.client_id));
  if (a.type === "approve" && req) {
    req.status = "aprobada"; req.local = true;
    linesOf(req).forEach((l) => { l.qty_approved = p.approved?.[l.id] ?? l.qty_requested; const it = findItem(l.item_id); if (it) { it.reserved += l.qty_approved; it.available = it.stock - it.reserved; } });
  } else if (a.type === "close" && req) {
    linesOf(req).forEach((l) => { const rest = Math.max((l.qty_approved ?? l.qty_requested) - l.qty_delivered, 0); const it = findItem(l.item_id);
      if (it) { it.reserved = Math.max(it.reserved - rest, 0); it.available = it.stock - it.reserved; } l.qty_approved = l.qty_delivered; });
    req.status = "cerrada"; req.local = true;
  } else if (a.type === "reject" && req) { req.status = "rechazada"; req.local = true; }
  else if (a.type === "cancel" && req) { req.status = "cancelada"; req.local = true; }
  else if (a.type === "deliver" && req) {
    for (const [lid, q] of Object.entries(p.quantities)) {
      const l = S.snap.lines.find((x) => String(x.id) === String(lid)); if (!l) continue;
      l.qty_delivered += Number(q);
      const it = findItem(l.item_id); if (it) { it.stock -= Number(q); it.reserved = Math.max(it.reserved - Number(q), 0); it.available = it.stock - it.reserved; }
    }
    const ls = linesOf(req);
    req.status = ls.some((l) => l.qty_delivered < (l.qty_approved ?? l.qty_requested)) ? "entregada_parcial" : "entregada"; req.local = true;
  } else if (a.type === "return") {
    const l = S.snap.lines.find((x) => String(x.id) === String(p.line_id)); if (!l) return;
    if (p.condition === "perdido") l.qty_lost += p.qty; else l.qty_returned += p.qty;
    if (p.condition === "bueno") { const it = findItem(l.item_id); if (it) { it.stock += p.qty; it.available = it.stock - it.reserved; } }
  } else if (a.type === "stock_entry") {
    const it = findItem(p.item_id); if (it) { it.stock += p.qty; it.available = it.stock - it.reserved; it.local = true; }
  } else if (a.type === "stock_adjust") {
    const it = findItem(p.item_id); if (it) { it.stock = p.new_stock; it.available = it.stock - it.reserved; it.local = true; }
  } else if (a.type === "item_create") {
    const cat = S.snap.categories.find((c) => c.id === p.category_id), ub = S.snap.ubicaciones.find((u) => u.id === p.ubicacion_id);
    S.snap.items.push({ id: -parseInt(a.client_id.replace(/[^0-9]/g, "").slice(0, 12) || "1", 10), name: p.name, barcode: p.barcode, unit: p.unit || "unidad", stock: p.stock || 0, reserved: 0,
      available: p.stock || 0, min_stock: p.min_stock || 0, default_returnable: p.default_returnable ? 1 : 0, category: cat?.name,
      category_id: p.category_id, ubicacion_id: p.ubicacion_id, ubicacion_grupo: ub?.grupo, ubicacion_estante: ub?.estante, local: true });
  }
}

export const lineKeyPayload = (l) => (typeof l.id === "number" ? { line_id: l.id }
  : { request_client_id: l.request_client_id, item_id: l.item_id, line_index: Number(String(l.id).split(":").pop()) });
export const reqKeyPayload = (r) => (r.id ? { request_id: r.id } : { request_client_id: r.client_id });
