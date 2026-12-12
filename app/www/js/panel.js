// Panel del administrador: gráficas y exportación a Excel (necesita conexión).
import { S, http } from "./api.js";
import { $, esc, fmt, toast } from "./app.js";
import { icon } from "./icons.js";

const charts = [];
const pf = { date_from: "", date_to: "", planta_id: "", area_id: "" };
const qs = (extra = {}) => "?" + new URLSearchParams(Object.entries({ ...pf, ...extra }).filter(([, v]) => v)).toString();

export async function renderPanel(root) {
  root.innerHTML = `<h2>Panel</h2>
    <div class="card"><div class="grid2">
      <div><label>Desde</label><input type="date" id="df" value="${pf.date_from}"></div>
      <div><label>Hasta</label><input type="date" id="dt" value="${pf.date_to}"></div>
      <div><label>Plantel</label><select id="fp"><option value="">Todos</option>${S.snap.plantas.map((p) => `<option value="${p.id}" ${String(p.id) === pf.planta_id ? "selected" : ""}>${esc(p.name)}</option>`).join("")}</select></div>
      <div><label>Área</label><select id="fa"><option value="">Todas</option>${S.snap.areas.map((a) => `<option value="${a.id}" ${String(a.id) === pf.area_id ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</select></div>
    </div><div class="row" style="margin-top:12px"><button class="btn grow" id="apply">Aplicar filtros</button><button class="btn warn" id="xls">${icon("descargar")}<span>Exportar Excel</span></button></div></div>
    <div id="pbody"><div class="empty">Cargando…</div></div>`;
  $("#apply").onclick = () => { pf.date_from = $("#df").value; pf.date_to = $("#dt").value; pf.planta_id = $("#fp").value; pf.area_id = $("#fa").value; renderPanel(root); };
  $("#xls").onclick = exportExcel;
  charts.splice(0).forEach((c) => c.destroy());
  try {
    const epp = S.snap.categories.find((c) => c.name === "EPP");
    const [byW, cons, out, low, review] = await Promise.all([
      http("GET", "/api/reports/by-worker" + qs(epp ? { category_id: epp.id } : {})),
      http("GET", "/api/reports/consumption" + qs()),
      http("GET", "/api/reports/outstanding-returns"),
      http("GET", "/api/reports/low-stock"),
      http("GET", "/api/reports/review"),
    ]);
    const byArea = {};
    cons.forEach((c) => Object.entries(c.by_area).forEach(([a, n]) => (byArea[a] = (byArea[a] || 0) + n)));
    $("#pbody").innerHTML = `
      <div class="grid2 wide">
        <div class="card"><h3>Quién pide más EPP</h3><div class="chart-box"><canvas id="c1"></canvas></div></div>
        <div class="card"><h3>Artículos más usados</h3><div class="chart-box"><canvas id="c2"></canvas></div></div>
        <div class="card"><h3>Consumo por área</h3><div class="chart-box"><canvas id="c3"></canvas></div></div>
        <div class="card"><h3>Herramientas fuera sin devolver (${out.length})</h3>${table(out, [["worker", "Trabajador"], ["item", "Artículo"], ["qty_out", "Cant."], ["days_out", "Días"]])}</div>
        <div class="card"><h3>Bajo el mínimo (${low.length})</h3>${table(low, [["name", "Artículo"], ["stock", "Hay"], ["min_stock", "Mín."]])}</div>
        <div class="card"><h3>Para revisar (${review.length})</h3>${table(review, [["id", "#"], ["worker", "Trabajador"], ["review_note", "Motivo"]])}</div>
      </div>`;
    if (!window.Chart) return;
    const bar = (id, rows, label, color, horizontal = true) => charts.push(new window.Chart($(id), {
      type: "bar",
      data: { labels: rows.map((r) => r[0]), datasets: [{ label, data: rows.map((r) => r[1]), backgroundColor: color, borderRadius: 6 }] },
      options: { indexAxis: horizontal ? "y" : "x", maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { x: { beginAtZero: true } } },
    }));
    bar("#c1", byW.slice(0, 10).map((r) => [r.worker, r.qty_net]), "EPP", "#7AC943");
    bar("#c2", cons.slice(0, 10).map((r) => [r.item.slice(0, 28), r.qty_net]), "Consumo neto", "#0B4D3B");
    bar("#c3", Object.entries(byArea).sort((a, b) => b[1] - a[1]), "Consumo", "#F28C00");
  } catch (e) {
    $("#pbody").innerHTML = `<div class="empty">${e.status === 0 ? "El panel necesita conexión a internet." : esc(e.message)}</div>`;
  }
}

function table(rows, cols) {
  if (!rows.length) return `<div class="muted">Nada por ahora</div>`;
  return `<table><tr>${cols.map(([, h]) => `<th>${h}</th>`).join("")}</tr>${rows.slice(0, 50).map((r) => `<tr>${cols.map(([k]) => `<td>${typeof r[k] === "number" ? fmt(r[k]) : esc(r[k])}</td>`).join("")}</tr>`).join("")}</table>`;
}

async function exportExcel() {
  if (window.Capacitor?.isNativePlatform?.()) return toast("Para descargar el Excel usá la app desde la PC o el navegador", true);
  if (!window.XLSX) return toast("Excel no disponible", true);
  try {
    toast("Preparando Excel…");
    const [cons, byW, inv, out, movs] = await Promise.all([
      http("GET", "/api/reports/consumption" + qs()), http("GET", "/api/reports/by-worker" + qs()),
      http("GET", "/api/reports/inventory"), http("GET", "/api/reports/outstanding-returns"),
      http("GET", "/api/reports/movements" + qs({ size: 500 })),
    ]);
    const X = window.XLSX, wb = X.utils.book_new();
    const add = (name, rows) => X.utils.book_append_sheet(wb, X.utils.json_to_sheet(rows.length ? rows : [{ "Sin datos": "" }]), name);
    add("Consumo por artículo", cons.map((c) => ({ Artículo: c.item, Categoría: c.category, Unidad: c.unit, Entregado: c.qty_delivered,
      "Devuelto en buen estado": c.qty_returned_good, "Consumo neto": c.qty_net,
      "Por plantel": Object.entries(c.by_planta).map(([k, v]) => `${k}: ${v}`).join("; "),
      "Por área": Object.entries(c.by_area).map(([k, v]) => `${k}: ${v}`).join("; ") })));
    add("Por trabajador", byW.map((w) => ({ Trabajador: w.worker, "Cantidad neta": w.qty_net, Solicitudes: w.requests })));
    add("Inventario", inv.map((i) => ({ Artículo: i.name, Categoría: i.category, "Locker/Área": i.grupo, Estante: i.estante, Código: i.barcode,
      Unidad: i.unit, Existencia: i.stock, Reservado: i.reserved, Disponible: i.available, Mínimo: i.min_stock, Nota: i.condition_note })));
    add("Pendientes devolución", out.map((o) => ({ Solicitud: o.request_id, Trabajador: o.worker, Artículo: o.item, Cantidad: o.qty_out, "Días fuera": o.days_out })));
    add("Movimientos", movs.map((m) => ({ Fecha: m.created_at, Tipo: m.type, Artículo: m.item, Cantidad: m.qty, Usuario: m.user,
      Solicitud: m.request_id, Plantel: m.planta, Área: m.area, Nota: m.note })));
    X.writeFile(wb, `Inventario HEMCO ${new Date().toISOString().slice(0, 10)}.xlsx`);
  } catch (e) {
    toast(e.status === 0 ? "Exportar necesita conexión" : e.message, true);
  }
}
