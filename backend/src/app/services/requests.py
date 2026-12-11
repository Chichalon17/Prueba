"""Ciclo de vida de una solicitud: crear, aprobar (reserva), rechazar, cancelar, entregar, devolver."""
from __future__ import annotations

import uuid

from ..errors import AppError, now_iso
from .movements import record_movement

EPS = 1e-9


async def _active(db, table, rid, msg):
    if not rid or not await db.fetch_one(f"SELECT id FROM {table} WHERE id = ? AND active = 1", (rid,)):
        raise AppError(400, msg)


async def get_request(db, rid: int, viewer: dict | None = None) -> dict:
    req = await db.fetch_one(
        "SELECT r.*, w.full_name AS worker, p.name AS planta, a.name AS area, d.full_name AS decided_by_name "
        "FROM requests r JOIN users w ON w.id = r.worker_id JOIN plantas p ON p.id = r.planta_id "
        "JOIN areas a ON a.id = r.area_id LEFT JOIN users d ON d.id = r.decided_by WHERE r.id = ?", (rid,))
    if not req or (viewer and viewer["role"] == "trabajador" and req["worker_id"] != viewer["id"]):
        raise AppError(404, "Solicitud no encontrada")
    req["lines"] = await db.fetch_all(
        "SELECT l.*, i.name AS item, i.unit FROM request_lines l JOIN items i ON i.id = l.item_id "
        "WHERE l.request_id = ? ORDER BY l.id", (rid,))
    return req


async def list_requests(db, viewer: dict, status=None, mine=False, needs_review=None):
    where, params = [], []
    if viewer["role"] == "trabajador" or mine:
        where.append("r.worker_id = ?"); params.append(viewer["id"])
    if status:
        where.append("r.status = ?"); params.append(status)
    if needs_review is not None:
        where.append("r.needs_review = ?"); params.append(1 if needs_review else 0)
    sql = ("SELECT r.*, w.full_name AS worker, p.name AS planta, a.name AS area, "
           "(SELECT COUNT(*) FROM request_lines l WHERE l.request_id = r.id) AS n_lines "
           "FROM requests r JOIN users w ON w.id = r.worker_id JOIN plantas p ON p.id = r.planta_id "
           "JOIN areas a ON a.id = r.area_id")
    if where:
        sql += " WHERE " + " AND ".join(where)
    return await db.fetch_all(sql + " ORDER BY r.id DESC LIMIT 500", params)


async def create_request(db, worker_id: int, planta_id: int, area_id: int, lines: list[dict],
                         comment=None, client_id=None) -> int:
    if client_id:
        prev = await db.fetch_one("SELECT id FROM requests WHERE client_id = ?", (client_id,))
        if prev:
            return prev["id"]
    await _active(db, "plantas", planta_id, "La planta seleccionada no está disponible")
    await _active(db, "areas", area_id, "El área seleccionada no está disponible")
    if not lines:
        raise AppError(422, "Agregá al menos un artículo")
    for ln in lines:
        if not ln.get("qty") or ln["qty"] <= 0:
            raise AppError(422, "Las cantidades deben ser mayores que cero")
        if not await db.fetch_one("SELECT id FROM items WHERE id = ? AND active = 1", (ln.get("item_id"),)):
            raise AppError(400, "El artículo ya no está disponible")
    cid = client_id or str(uuid.uuid4())
    stmts = [("INSERT INTO requests (client_id, worker_id, planta_id, area_id, comment, status, created_at) "
              "VALUES (?,?,?,?,?,'pendiente',?)", (cid, worker_id, planta_id, area_id, comment, now_iso()))]
    for ln in lines:
        stmts.append(("INSERT INTO request_lines (request_id, item_id, qty_requested, returnable) "
                      "VALUES ((SELECT id FROM requests WHERE client_id = ?), ?, ?, ?)",
                      (cid, ln["item_id"], ln["qty"], 1 if ln.get("returnable") else 0)))
        stmts.append(record_movement(type="solicitud_creada", user_id=worker_id, item_id=ln["item_id"], qty=ln["qty"],
                                     request_client_id=cid, planta_id=planta_id, area_id=area_id))
    await db.batch(stmts)
    return (await db.fetch_one("SELECT id FROM requests WHERE client_id = ?", (cid,)))["id"]


async def approve_request(db, admin_id: int, rid: int, approved: dict | None = None) -> list[str]:
    req = await get_request(db, rid)
    if req["status"] != "pendiente":
        raise AppError(409, "La solicitud ya no está pendiente")
    approved = {int(k): float(v) for k, v in (approved or {}).items()}
    warnings, stmts, used = [], [], {}
    for ln in req["lines"]:
        qa = approved.get(ln["id"], ln["qty_requested"])
        if qa < 0:
            raise AppError(422, "La cantidad aprobada no puede ser negativa")
        item = await db.fetch_one("SELECT name, stock, reserved FROM items WHERE id = ?", (ln["item_id"],))
        available = item["stock"] - item["reserved"] - used.get(ln["item_id"], 0)
        if qa > available + EPS:
            warnings.append(f"Stock insuficiente de {item['name']}: disponible {max(available, 0):g}")
        used[ln["item_id"]] = used.get(ln["item_id"], 0) + qa
        stmts += [("UPDATE request_lines SET qty_approved = ? WHERE id = ?", (qa, ln["id"])),
                  ("UPDATE items SET reserved = reserved + ? WHERE id = ?", (qa, ln["item_id"]))]
    stmts += [("UPDATE requests SET status = 'aprobada', decided_by = ?, decided_at = ? WHERE id = ?", (admin_id, now_iso(), rid)),
              record_movement(type="aprobada", user_id=admin_id, request_id=rid, planta_id=req["planta_id"],
                              area_id=req["area_id"], note="; ".join(warnings) or None)]
    await db.batch(stmts)
    return warnings


async def reject_request(db, admin_id: int, rid: int, reason: str):
    if not (reason or "").strip():
        raise AppError(422, "Indicá el motivo del rechazo")
    req = await get_request(db, rid)
    if req["status"] != "pendiente":
        raise AppError(409, "La solicitud ya no está pendiente")
    await db.batch([
        ("UPDATE requests SET status = 'rechazada', decided_by = ?, decided_at = ?, reject_reason = ? WHERE id = ?",
         (admin_id, now_iso(), reason.strip(), rid)),
        record_movement(type="rechazada", user_id=admin_id, request_id=rid, note=reason.strip()),
    ])


async def cancel_request(db, user: dict, rid: int):
    req = await get_request(db, rid, viewer={"role": "trabajador", "id": user["id"]})
    if req["status"] != "pendiente":
        raise AppError(409, "Solo se puede cancelar una solicitud pendiente")
    await db.batch([("UPDATE requests SET status = 'cancelada' WHERE id = ?", (rid,)),
                    record_movement(type="cancelada", user_id=user["id"], request_id=rid)])


def _target(ln):
    return ln["qty_approved"] if ln["qty_approved"] is not None else ln["qty_requested"]


def _next_status(lines) -> str:
    if any(ln["qty_delivered"] + EPS < _target(ln) for ln in lines):
        return "entregada_parcial"
    if all(ln["qty_returned"] + ln["qty_lost"] + EPS >= ln["qty_delivered"] for ln in lines if ln["returnable"]):
        return "cerrada"
    return "entregada"


async def deliver(db, user_id: int, rid: int, quantities: dict, client_id=None) -> dict:
    req = await get_request(db, rid)
    if client_id and await db.fetch_one("SELECT id FROM movements WHERE client_id LIKE ?", (client_id + ":%",)):
        return {"status": req["status"], "needs_review": req["needs_review"]}
    quantities = {int(k): float(v) for k, v in quantities.items() if float(v) > 0}
    if not quantities:
        raise AppError(422, "Indicá cuánto se entrega")
    by_id = {ln["id"]: ln for ln in req["lines"]}
    if any(k not in by_id for k in quantities):
        raise AppError(400, "Hay artículos que no son de esta solicitud")
    reviews = []
    was_approved = req["status"] in ("aprobada", "entregada_parcial")
    if not was_approved:
        reviews.append(f"Entregada con la solicitud en estado '{req['status']}'")
    stock_after, stmts = {}, []
    for lid, qty in quantities.items():
        ln = by_id[lid]
        pending = max(_target(ln) - ln["qty_delivered"], 0)
        if qty > pending + EPS:
            reviews.append(f"Se entregó más de lo aprobado en {ln['item']}")
        item = await db.fetch_one("SELECT stock FROM items WHERE id = ?", (ln["item_id"],))
        stock_after[ln["item_id"]] = stock_after.get(ln["item_id"], item["stock"]) - qty
        if stock_after[ln["item_id"]] < -EPS:
            reviews.append(f"El stock de {ln['item']} quedó negativo ({stock_after[ln['item_id']]:g})")
        unreserve = min(qty, pending) if was_approved else 0
        stmts += [
            ("UPDATE request_lines SET qty_delivered = qty_delivered + ? WHERE id = ?", (qty, lid)),
            ("UPDATE items SET stock = stock - ?, reserved = MAX(reserved - ?, 0), updated_at = ? WHERE id = ?",
             (qty, unreserve, now_iso(), ln["item_id"])),
            record_movement(type="entrega", user_id=user_id, item_id=ln["item_id"], qty=qty, request_id=rid,
                            planta_id=req["planta_id"], area_id=req["area_id"],
                            client_id=f"{client_id}:{lid}" if client_id else None),
        ]
        ln["qty_delivered"] += qty
    status = _next_status(req["lines"])
    needs_review = 1 if (reviews or req["needs_review"]) else 0
    note = "; ".join(filter(None, [req["review_note"], *reviews])) or None
    stmts.append(("UPDATE requests SET status = ?, needs_review = ?, review_note = ? WHERE id = ?",
                  (status, needs_review, note, rid)))
    await db.batch(stmts)
    return {"status": status, "needs_review": needs_review}


async def register_return(db, user_id: int, line_id: int, qty: float, condition: str, client_id=None) -> dict:
    if condition not in ("bueno", "danado", "perdido"):
        raise AppError(422, "Estado de devolución inválido")
    ln = await db.fetch_one("SELECT l.*, i.name AS item FROM request_lines l JOIN items i ON i.id = l.item_id WHERE l.id = ?", (line_id,))
    if not ln:
        raise AppError(404, "Línea no encontrada")
    if client_id and await db.fetch_one("SELECT id FROM movements WHERE client_id = ?", (client_id,)):
        return {"status": (await get_request(db, ln["request_id"]))["status"]}
    if not ln["returnable"]:
        raise AppError(400, "Este artículo no es retornable")
    if qty is None or qty <= 0:
        raise AppError(422, "La cantidad debe ser mayor que cero")
    if ln["qty_returned"] + ln["qty_lost"] + qty > ln["qty_delivered"] + EPS:
        raise AppError(400, "No se puede devolver más de lo entregado")
    req = await get_request(db, ln["request_id"])
    col = "qty_lost" if condition == "perdido" else "qty_returned"
    stmts = [(f"UPDATE request_lines SET {col} = {col} + ? WHERE id = ?", (qty, line_id))]
    if condition == "bueno":
        stmts.append(("UPDATE items SET stock = stock + ?, updated_at = ? WHERE id = ?", (qty, now_iso(), ln["item_id"])))
    label = {"bueno": "buen estado", "danado": "dañado", "perdido": "perdido"}[condition]
    stmts.append(record_movement(type="devolucion", user_id=user_id, item_id=ln["item_id"], qty=qty, request_id=req["id"],
                                 planta_id=req["planta_id"], area_id=req["area_id"], note=f"Devolución: {label}",
                                 client_id=client_id))
    for l2 in req["lines"]:
        if l2["id"] == line_id:
            l2[col] += qty
    status = req["status"]
    if status == "entregada":
        status = _next_status(req["lines"])
    stmts.append(("UPDATE requests SET status = ? WHERE id = ?", (status, req["id"])))
    await db.batch(stmts)
    return {"status": status}


async def close_request(db, admin_id: int, rid: int, note: str | None = None) -> dict:
    """Cierra una solicitud aprobada sin entregar el resto y libera lo reservado."""
    req = await get_request(db, rid)
    if req["status"] not in ("aprobada", "entregada_parcial"):
        raise AppError(409, "Solo se puede cerrar una solicitud aprobada o con entrega parcial")
    stmts = []
    for ln in req["lines"]:
        rest = max(_target(ln) - ln["qty_delivered"], 0)
        if rest > 0:
            stmts.append(("UPDATE items SET reserved = MAX(reserved - ?, 0) WHERE id = ?", (rest, ln["item_id"])))
        ln["qty_approved"] = ln["qty_delivered"]
    status = _next_status(req["lines"])
    stmts += [("UPDATE request_lines SET qty_approved = qty_delivered WHERE request_id = ?", (rid,)),
              ("UPDATE requests SET status = ? WHERE id = ?", (status, rid)),
              record_movement(type="cancelada", user_id=admin_id, request_id=rid,
                              note="Cerrada sin entregar el resto" + (f": {note}" if note else ""))]
    await db.batch(stmts)
    return {"status": status}


async def resolve_review(db, admin_id: int, rid: int, note: str):
    req = await get_request(db, rid)
    final = "; ".join(filter(None, [req["review_note"], f"Revisado: {note.strip()}" if note else "Revisado"]))
    await db.execute("UPDATE requests SET needs_review = 0, review_note = ? WHERE id = ?", (final, rid))
