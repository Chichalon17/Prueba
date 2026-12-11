"""Datos para gráficas y exportación a Excel (el .xlsx se arma en el navegador)."""
from __future__ import annotations

from datetime import datetime, timezone


def _filters(f: dict, alias="m"):
    where, params = [], []
    if f.get("date_from"):
        where.append(f"{alias}.created_at >= ?"); params.append(f["date_from"][:10] + "T00:00:00Z")
    if f.get("date_to"):
        where.append(f"{alias}.created_at <= ?"); params.append(f["date_to"][:10] + "T23:59:59Z")
    for key in ("planta_id", "area_id"):
        if f.get(key):
            where.append(f"{alias}.{key} = ?"); params.append(f[key])
    if f.get("category_id"):
        where.append("i.category_id = ?"); params.append(f["category_id"])
    return where, params


async def consumption(db, f: dict):
    where, params = _filters(f)
    where.append("m.type IN ('entrega','devolucion')")
    rows = await db.fetch_all(
        "SELECT i.id AS item_id, i.name AS item, c.name AS category, i.unit, p.name AS planta, a.name AS area, "
        "SUM(CASE WHEN m.type='entrega' THEN m.qty ELSE 0 END) AS delivered, "
        "SUM(CASE WHEN m.type='devolucion' AND m.note='Devolución: buen estado' THEN m.qty ELSE 0 END) AS returned_good "
        "FROM movements m JOIN items i ON i.id = m.item_id LEFT JOIN categories c ON c.id = i.category_id "
        "LEFT JOIN plantas p ON p.id = m.planta_id LEFT JOIN areas a ON a.id = m.area_id "
        "WHERE " + " AND ".join(where) + " GROUP BY i.id, p.name, a.name", params)
    out: dict[int, dict] = {}
    for r in rows:
        o = out.setdefault(r["item_id"], {"item_id": r["item_id"], "item": r["item"], "category": r["category"], "unit": r["unit"],
                                          "qty_delivered": 0, "qty_returned_good": 0, "by_planta": {}, "by_area": {}})
        net = r["delivered"] - r["returned_good"]
        o["qty_delivered"] += r["delivered"]; o["qty_returned_good"] += r["returned_good"]
        o["by_planta"][r["planta"] or "-"] = o["by_planta"].get(r["planta"] or "-", 0) + net
        o["by_area"][r["area"] or "-"] = o["by_area"].get(r["area"] or "-", 0) + net
    res = [{**o, "qty_net": o["qty_delivered"] - o["qty_returned_good"]} for o in out.values()]
    return sorted(res, key=lambda o: -o["qty_net"])


async def by_worker(db, f: dict):
    where, params = _filters(f)
    where.append("m.type IN ('entrega','devolucion')")
    return await db.fetch_all(
        "SELECT r.worker_id, u.full_name AS worker, "
        "SUM(CASE WHEN m.type='entrega' THEN m.qty WHEN m.note='Devolución: buen estado' THEN -m.qty ELSE 0 END) AS qty_net, "
        "COUNT(DISTINCT r.id) AS requests "
        "FROM movements m JOIN requests r ON r.id = m.request_id JOIN users u ON u.id = r.worker_id "
        "JOIN items i ON i.id = m.item_id WHERE " + " AND ".join(where) +
        " GROUP BY r.worker_id ORDER BY qty_net DESC", params)


async def outstanding_returns(db):
    rows = await db.fetch_all(
        "SELECT r.id AS request_id, l.id AS line_id, u.full_name AS worker, i.name AS item, "
        "(l.qty_delivered - l.qty_returned - l.qty_lost) AS qty_out, "
        "(SELECT MIN(m.created_at) FROM movements m WHERE m.request_id = r.id AND m.item_id = l.item_id AND m.type='entrega') AS delivered_at "
        "FROM request_lines l JOIN requests r ON r.id = l.request_id JOIN users u ON u.id = r.worker_id "
        "JOIN items i ON i.id = l.item_id WHERE l.returnable = 1 AND l.qty_delivered > l.qty_returned + l.qty_lost "
        "ORDER BY delivered_at")
    now = datetime.now(timezone.utc)
    for r in rows:
        d = datetime.strptime(r["delivered_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) if r["delivered_at"] else now
        r["days_out"] = (now - d).days
    return rows


async def low_stock(db):
    return await db.fetch_all(
        "SELECT i.id, i.name, i.stock, i.min_stock, c.name AS category FROM items i LEFT JOIN categories c ON c.id = i.category_id "
        "WHERE i.active = 1 AND i.min_stock > 0 AND i.stock <= i.min_stock ORDER BY i.name")


async def inventory(db):
    return await db.fetch_all(
        "SELECT i.id, i.name, c.name AS category, u.grupo, u.estante, i.barcode, i.unit, i.stock, i.reserved, "
        "(i.stock - i.reserved) AS available, i.min_stock, i.condition_note FROM items i "
        "LEFT JOIN categories c ON c.id = i.category_id LEFT JOIN ubicaciones u ON u.id = i.ubicacion_id "
        "WHERE i.active = 1 ORDER BY u.grupo, u.estante, i.name")


async def movements(db, f: dict, page=1, size=200):
    size = max(1, min(int(size), 500))
    where, params = _filters(f)
    sql = ("SELECT m.id, m.created_at, m.type, i.name AS item, m.qty, u.full_name AS user, m.request_id, "
           "p.name AS planta, a.name AS area, m.note FROM movements m LEFT JOIN items i ON i.id = m.item_id "
           "LEFT JOIN users u ON u.id = m.user_id LEFT JOIN plantas p ON p.id = m.planta_id "
           "LEFT JOIN areas a ON a.id = m.area_id")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY m.id DESC LIMIT ? OFFSET ?"
    return await db.fetch_all(sql, [*params, size, (max(int(page), 1) - 1) * size])
