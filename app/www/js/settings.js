// Ajustes del administrador: usuarios, plantas, áreas, categorías y ubicaciones (necesita conexión).
import { S, http, logout, refresh, trySync } from "./api.js";
import { $, $$, esc, rerender, toast } from "./app.js";

const ROLES = { admin: "Administrador", encargado: "Encargado de inventario", trabajador: "Trabajador" };

export async function renderSettings(root) {
  root.innerHTML = `<h2>Ajustes</h2>
    <div class="row" style="margin-bottom:12px"><button class="btn alt" id="sync">Sincronizar ahora</button><button class="btn alt" id="out">Cerrar sesión</button></div>
    <div id="sbody"><div class="empty">Cargando…</div></div>`;
  $("#sync").onclick = () => trySync();
  $("#out").onclick = async () => { await logout(); rerender(); };
  let users;
  try { users = await http("GET", "/api/users"); }
  catch (e) { $("#sbody").innerHTML = `<div class="empty">${e.status === 0 ? "Los ajustes necesitan conexión a internet." : esc(e.message)}</div>`; return; }
  const [plantas, areas, cats, ubics] = await Promise.all(["plantas", "areas", "categories", "ubicaciones"].map((p) => http("GET", `/api/${p}?include_inactive=1`)));
  $("#sbody").innerHTML = `
    <h3>Usuarios</h3>
    <div class="card"><div class="grid2">
      <div><label>Usuario</label><input id="nu_u" autocapitalize="none"></div><div><label>Nombre completo</label><input id="nu_n"></div>
      <div><label>Contraseña (mín. 6)</label><input id="nu_p" type="password"></div>
      <div><label>Rol</label><select id="nu_r">${Object.entries(ROLES).map(([k, v]) => `<option value="${k}" ${k === "trabajador" ? "selected" : ""}>${v}</option>`).join("")}</select></div>
    </div><div style="height:10px"></div><button class="btn" id="nu_add">Crear usuario</button></div>
    ${users.map((u) => `<div class="card row"><div class="grow"><div class="name">${esc(u.full_name)} ${u.active ? "" : '<span class="tag cancelada">Inactivo</span>'}</div><div class="muted small">${esc(u.username)}</div></div>
      <select data-role="${u.id}" style="width:auto">${Object.entries(ROLES).map(([k, v]) => `<option value="${k}" ${u.role === k ? "selected" : ""}>${v}</option>`).join("")}</select>
      <button class="btn alt sm" data-pw="${u.id}">Contraseña</button>
      ${u.id === S.user.id ? "" : `<button class="btn ${u.active ? "danger" : "alt"} sm" data-act="${u.id}" data-v="${u.active ? 0 : 1}">${u.active ? "Desactivar" : "Activar"}</button>`}</div>`).join("")}
    ${simpleSection("Planteles", "plantas", plantas)}
    ${simpleSection("Áreas de la empresa", "areas", areas)}
    ${simpleSection("Categorías", "categories", cats)}
    <h3>Ubicaciones (locker / estante)</h3>
    <div class="card row"><input class="grow" id="ub_g" placeholder="Locker o área, ej. Locker 4"><input class="grow" id="ub_e" placeholder="Estante, ej. Estante 2"><button class="btn" id="ub_add">Agregar</button></div>
    <div class="card">${ubics.map((u) => `<div class="row" style="padding:4px 0"><div class="grow">${esc(u.grupo)}${u.estante ? " · " + esc(u.estante) : ""}</div><button class="btn alt sm" data-ub="${u.id}" data-v="${u.active ? 0 : 1}">${u.active ? "Ocultar" : "Mostrar"}</button></div>`).join("")}</div>`;

  const run = async (fn, ok) => { try { await fn(); await refresh(); toast(ok); renderSettings(root); } catch (e) { toast(e.message, true); } };
  $("#nu_add").onclick = () => run(() => http("POST", "/api/users", { username: $("#nu_u").value.trim(), full_name: $("#nu_n").value.trim(), password: $("#nu_p").value, role: $("#nu_r").value }), "Usuario creado");
  $$("[data-role]").forEach((s) => (s.onchange = () => run(() => http("PATCH", `/api/users/${s.dataset.role}`, { role: s.value }), "Rol actualizado")));
  $$("[data-act]").forEach((b) => (b.onclick = () => run(() => http("PATCH", `/api/users/${b.dataset.act}`, { active: Number(b.dataset.v) }), "Usuario actualizado")));
  $$("[data-pw]").forEach((b) => (b.onclick = () => {
    const pw = prompt("Nueva contraseña (mínimo 6 caracteres)");
    if (pw) run(() => http("POST", `/api/users/${b.dataset.pw}/reset-password`, { new_password: pw }), "Contraseña cambiada");
  }));
  $$("[data-add]").forEach((b) => (b.onclick = () => {
    const inp = $(`#add_${b.dataset.add}`);
    run(() => http("POST", `/api/${b.dataset.add}`, { name: inp.value.trim() }), "Agregado");
  }));
  $$("[data-tog]").forEach((b) => (b.onclick = () => run(() => http("PATCH", `/api/${b.dataset.tog}/${b.dataset.id}`, { active: Number(b.dataset.v) }), "Actualizado")));
  $$("[data-ren]").forEach((b) => (b.onclick = () => {
    const name = prompt("Nuevo nombre", b.dataset.name);
    if (name) run(() => http("PATCH", `/api/${b.dataset.ren}/${b.dataset.id}`, { name }), "Nombre cambiado");
  }));
  $("#ub_add").onclick = () => run(() => http("POST", "/api/ubicaciones", { grupo: $("#ub_g").value.trim(), estante: $("#ub_e").value.trim() }), "Ubicación agregada");
  $$("[data-ub]").forEach((b) => (b.onclick = () => run(() => http("PATCH", `/api/ubicaciones/${b.dataset.ub}`, { active: Number(b.dataset.v) }), "Actualizado")));
}

function simpleSection(title, path, rows) {
  return `<h3>${title}</h3>
    <div class="card row"><input class="grow" id="add_${path}" placeholder="Nombre nuevo"><button class="btn" data-add="${path}">Agregar</button></div>
    <div class="card">${rows.map((r) => `<div class="row" style="padding:4px 0"><div class="grow">${esc(r.name)} ${r.active ? "" : '<span class="tag cancelada">Inactivo</span>'}</div>
      <button class="btn alt sm" data-ren="${path}" data-id="${r.id}" data-name="${esc(r.name)}">Renombrar</button>
      <button class="btn alt sm" data-tog="${path}" data-id="${r.id}" data-v="${r.active ? 0 : 1}">${r.active ? "Desactivar" : "Activar"}</button></div>`).join("") || '<div class="muted">Vacío</div>'}</div>`;
}
