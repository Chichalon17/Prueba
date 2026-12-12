"""Aplica en orden la cola de acciones hechas sin conexión. Idempotente por client_id."""
from __future__ import annotations

import json

from ..errors import AppError, now_iso
from . import catalog, requests as reqs

ROLES = {
    "create_request": ("admin", "encargado", "trabajador"),
    "cancel": ("admin", "encargado", "trabajador"),
    "approve": ("admin",),
    "reject": ("admin",),
    "deliver": ("admin", "encargado"),
    "close": ("admin",),
    "return": ("admin", "encargado"),
    "stock_entry": ("admin", "encargado"),
    "stock_adjust": ("admin", "encargado"),
    "item_create": ("admin", "encargado"),
}


async def _request_id(db, p):
    if p.get("request_id"):
        return int(p["request_id"])
    row = await db.fetch_one("SELECT id FROM requests WHERE client_id = ?", (p.get("request_client_id"),))
    if not row:
        raise AppError(404, "La solicitud de esta acción no existe en el servidor")
    return row["id"]


async def _line_id(db, p):
    if p.get("line_id"):
        return int(p["line_id"])
    rid = await _request_id(db, p)
    if p.get("line_index") is not None:
        row = await db.fetch_one("SELECT id FROM request_lines WHERE request_id = ? ORDER BY id LIMIT 1 OFFSET ?",
                                 (rid, int(p["line_index"])))
    else:
        row = await db.fetch_one("SELECT id FROM request_lines WHERE request_id = ? AND item_id = ? ORDER BY id LIMIT 1",
                                 (rid, p.get("item_id")))
    if not row:
        raise AppError(404, "La línea de esta devolución no existe")
    return row["id"]


async def _apply(db, user, t, p, cid):
    uid = user["id"]
    if t == "create_request":
        rid = await reqs.create_request(db, uid, p.get("planta_id"), p.get("area_id"), p.get("lines") or [],
                                        p.get("comment"), client_id=cid)
        return {"server_id": rid}
    if t == "cancel":
        await reqs.cancel_request(db, user, await _request_id(db, p)); return {}
    if t == "approve":
        return {"warnings": await reqs.approve_request(db, uid, await _request_id(db, p), p.get("approved"))}
    if t == "reject":
        await reqs.reject_request(db, uid, await _request_id(db, p), p.get("reason")); return {}
    if t == "deliver":
        return await reqs.deliver(db, uid, await _request_id(db, p), p.get("quantities") or {}, client_id=cid)
    if t == "close":
        return await reqs.close_request(db, uid, await _request_id(db, p), p.get("note"))
    if t == "return":
        return await reqs.register_return(db, uid, await _line_id(db, p), p.get("qty"), p.get("condition"), client_id=cid)
    if t == "stock_entry":
        await catalog.stock_entry(db, uid, p.get("item_id"), p.get("qty"), p.get("note"), client_id=cid); return {}
    if t == "stock_adjust":
        await catalog.adjust_stock(db, uid, p.get("item_id"), p.get("new_stock"), p.get("note"), client_id=cid); return {}
    if t == "item_create":
        return {"server_id": await catalog.create_item(db, uid, p, client_id=cid)}
    raise AppError(422, f"Acción desconocida: {t}")


async def apply_actions(db, user: dict, actions: list[dict]) -> list[dict]:
    results = []
    for a in actions:
        cid, t, p = a.get("client_id"), a.get("type"), a.get("payload") or {}
        if not cid:
            results.append({"client_id": None, "status": "rejected", "message": "Falta client_id"}); continue
        prev = await db.fetch_one("SELECT result FROM sync_log WHERE client_id = ?", (cid,))
        if prev:
            res = json.loads(prev["result"]); res["status"] = "duplicate"; results.append(res); continue
        if user["role"] not in ROLES.get(t, ()):
            res = {"client_id": cid, "status": "rejected", "message": "No tenés permiso para esta acción"}
        else:
            try:
                extra = dict(await _apply(db, user, t, p, cid) or {})
                if "status" in extra:
                    extra["request_status"] = extra.pop("status")
                res = {"client_id": cid, "status": "applied", "message": None, **extra}
            except AppError as e:
                res = {"client_id": cid, "status": "rejected", "message": e.message}
            except Exception as e:  # nunca bloquear la cola por una acción rota
                res = {"client_id": cid, "status": "rejected", "message": f"Error inesperado: {type(e).__name__}: {e}"[:300]}
        await db.execute("INSERT INTO sync_log (client_id, user_id, result, created_at) VALUES (?,?,?,?)",
                         (cid, user["id"], json.dumps(res, ensure_ascii=False), now_iso()))
        results.append(res)
    return results


async def _lines(db, ids):
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    return await db.fetch_all(
        "SELECT l.*, i.name AS item, i.unit FROM request_lines l JOIN items i ON i.id = l.item_id "
        f"WHERE l.request_id IN ({marks}) ORDER BY l.id", ids)


async def snapshot(db, user: dict) -> dict:
    requests = await reqs.list_requests(db, user)
    return {
        "items": await catalog.list_items(db),
        "plantas": await catalog.list_simple(db, "plantas"),
        "areas": await catalog.list_simple(db, "areas"),
        "categories": await catalog.list_simple(db, "categories"),
        "cargos": await catalog.list_simple(db, "cargos"),
        "ubicaciones": await catalog.list_ubicaciones(db),
        "requests": requests,
        "lines": await _lines(db, [r["id"] for r in requests]),
        "snapshot_at": now_iso(),
    }
