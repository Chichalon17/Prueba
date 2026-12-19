"""Plantas, áreas, categorías, ubicaciones y artículos (con entradas y ajustes de stock)."""
from __future__ import annotations

from ..errors import AppError, now_iso
from .movements import record_movement

SIMPLE = {"plantas": "Esa planta ya existe", "areas": "Esa área ya existe", "categories": "Esa categoría ya existe",
          "cargos": "Ese cargo ya existe"}


async def list_simple(db, table: str, include_inactive=False):
    where = "" if include_inactive else "WHERE active = 1"
    return await db.fetch_all(f"SELECT id, name, active FROM {table} {where} ORDER BY name")


async def create_simple(db, table: str, name: str) -> int:
    name = (name or "").strip()
    if not name:
        raise AppError(422, "El nombre es obligatorio")
    if await db.fetch_one(f"SELECT id FROM {table} WHERE name = ?", (name,)):
        raise AppError(409, SIMPLE[table])
    return await db.execute(f"INSERT INTO {table} (name) VALUES (?)", (name,))


async def update_simple(db, table: str, rid: int, name=None, active=None):
    if not await db.fetch_one(f"SELECT id FROM {table} WHERE id = ?", (rid,)):
        raise AppError(404, "No encontrado")
    if name and await db.fetch_one(f"SELECT id FROM {table} WHERE name = ? AND id <> ?", (name.strip(), rid)):
        raise AppError(409, SIMPLE[table])
    await db.execute(f"UPDATE {table} SET name = COALESCE(?, name), active = COALESCE(?, active) WHERE id = ?",
                     (name.strip() if name else None, active, rid))


async def list_ubicaciones(db, include_inactive=False):
    where = "" if include_inactive else "WHERE active = 1"
    return await db.fetch_all(f"SELECT id, grupo, estante, active FROM ubicaciones {where} ORDER BY grupo, estante")


async def create_ubicacion(db, grupo: str, estante: str = "") -> int:
    grupo, estante = (grupo or "").strip(), (estante or "").strip()
    if not grupo:
        raise AppError(422, "El locker o área es obligatorio")
    if await db.fetch_one("SELECT id FROM ubicaciones WHERE grupo = ? AND estante = ?", (grupo, estante)):
        raise AppError(409, "Esa ubicación ya existe")
    return await db.execute("INSERT INTO ubicaciones (grupo, estante) VALUES (?, ?)", (grupo, estante))


async def update_ubicacion(db, rid: int, grupo=None, estante=None, active=None):
    if not await db.fetch_one("SELECT id FROM ubicaciones WHERE id = ?", (rid,)):
        raise AppError(404, "No encontrado")
    await db.execute("UPDATE ubicaciones SET grupo = COALESCE(?, grupo), estante = COALESCE(?, estante), "
                     "active = COALESCE(?, active) WHERE id = ?", (grupo, estante, active, rid))


ITEM_SELECT = """
SELECT i.*, (i.stock - i.reserved) AS available, (i.stock <= i.min_stock) AS low_stock,
       c.name AS category, u.grupo AS ubicacion_grupo, u.estante AS ubicacion_estante
FROM items i
LEFT JOIN categories c ON c.id = i.category_id
LEFT JOIN ubicaciones u ON u.id = i.ubicacion_id
"""


async def list_items(db, q=None, category_id=None, ubicacion_id=None, include_inactive=False):
    where, params = [], []
    if not include_inactive:
        where.append("i.active = 1")
    if q:
        where.append("(i.name LIKE ? OR i.barcode = ?)")
        params += [f"%{q}%", q]
    if category_id:
        where.append("i.category_id = ?"); params.append(category_id)
    if ubicacion_id:
        where.append("i.ubicacion_id = ?"); params.append(ubicacion_id)
    sql = ITEM_SELECT + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY u.grupo, u.estante, i.name"
    return await db.fetch_all(sql, params)


async def get_item(db, item_id: int):
    item = await db.fetch_one(ITEM_SELECT + " WHERE i.id = ?", (item_id,))
    if not item:
        raise AppError(404, "Artículo no encontrado")
    return item


async def get_by_barcode(db, code: str):
    item = await db.fetch_one(ITEM_SELECT + " WHERE i.barcode = ? AND i.active = 1", (code.strip(),))
    if not item:
        raise AppError(404, "Código no registrado")
    return item


async def _check_barcode(db, barcode, item_id=None):
    if barcode:
        other = await db.fetch_one("SELECT id FROM items WHERE barcode = ? AND id <> ?", (barcode, item_id or -1))
        if other:
            raise AppError(409, "Ese código ya está asignado a otro artículo")


async def create_item(db, user_id: int, data: dict, client_id=None) -> int:
    if client_id:
        prev = await db.fetch_one("SELECT item_id FROM movements WHERE client_id = ?", (client_id,))
        if prev:
            return prev["item_id"]
    name = (data.get("name") or "").strip()
    if not name:
        raise AppError(422, "El nombre es obligatorio")
    barcode = (data.get("barcode") or "").strip() or None
    await _check_barcode(db, barcode)
    stock = float(data.get("stock") or 0)
    if stock < 0:
        raise AppError(422, "La existencia no puede ser negativa")
    pack_unit, pack_size = _check_pack(data.get("pack_unit"), data.get("pack_size"))
    new_id = await db.execute(
        "INSERT INTO items (name, category_id, ubicacion_id, barcode, unit, stock, min_stock, default_returnable, condition_note, "
        "pack_unit, pack_size, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (name, data.get("category_id"), data.get("ubicacion_id"), barcode, data.get("unit") or "unidad", stock,
         float(data.get("min_stock") or 0), 1 if data.get("default_returnable") else 0, data.get("condition_note"),
         pack_unit, pack_size, now_iso()),
    )
    await db.batch([record_movement(type="alta_articulo", user_id=user_id, item_id=new_id, qty=stock,
                                    note=f"Alta: {name}", client_id=client_id)])
    return new_id


EDITABLE = ("name", "category_id", "ubicacion_id", "barcode", "unit", "min_stock", "default_returnable", "condition_note", "photo_url",
            "pack_unit", "pack_size")


def _check_pack(unit, size):
    """Presentación: las dos cosas juntas o ninguna; tamaño mayor que cero."""
    unit = (unit or "").strip() or None
    if unit and not (size and size > 0):
        raise AppError(422, "Indicá cuánto trae cada presentación (mayor que cero)")
    return unit, (size if unit else None)


async def update_item(db, user_id: int, item_id: int, data: dict):
    item = await get_item(db, item_id)
    changes = {k: data[k] for k in EDITABLE if k in data}
    if "barcode" in changes:
        changes["barcode"] = (changes["barcode"] or "").strip() or None
        await _check_barcode(db, changes["barcode"], item_id)
    if "default_returnable" in changes:
        changes["default_returnable"] = 1 if changes["default_returnable"] else 0
    if "pack_unit" in changes or "pack_size" in changes:
        changes["pack_unit"], changes["pack_size"] = _check_pack(
            changes.get("pack_unit", item.get("pack_unit")), changes.get("pack_size", item.get("pack_size")))
    if not changes:
        return
    sets = ", ".join(f"{k} = ?" for k in changes) + ", updated_at = ?"
    await db.batch([
        (f"UPDATE items SET {sets} WHERE id = ?", (*changes.values(), now_iso(), item_id)),
        record_movement(type="edicion_articulo", user_id=user_id, item_id=item_id,
                        note="Cambios: " + ", ".join(changes) + f" ({item['name']})"),
    ])


async def deactivate_item(db, user_id: int, item_id: int):
    item = await get_item(db, item_id)
    await db.batch([
        ("UPDATE items SET active = 0, updated_at = ? WHERE id = ?", (now_iso(), item_id)),
        record_movement(type="baja_articulo", user_id=user_id, item_id=item_id, note=f"Baja: {item['name']}"),
    ])


async def _seen(db, client_id):
    return bool(client_id) and bool(await db.fetch_one("SELECT id FROM movements WHERE client_id = ?", (client_id,)))


async def stock_entry(db, user_id: int, item_id: int, qty: float, note=None, client_id=None):
    if qty is None or qty <= 0:
        raise AppError(422, "La cantidad debe ser mayor que cero")
    await get_item(db, item_id)
    if await _seen(db, client_id):
        return
    await db.batch([
        ("UPDATE items SET stock = stock + ?, updated_at = ? WHERE id = ?", (qty, now_iso(), item_id)),
        record_movement(type="entrada", user_id=user_id, item_id=item_id, qty=qty, note=note, client_id=client_id),
    ])


async def adjust_stock(db, user_id: int, item_id: int, new_stock: float, note: str, client_id=None):
    if not (note or "").strip():
        raise AppError(422, "El ajuste necesita una nota con el motivo")
    if new_stock is None or new_stock < 0:
        raise AppError(422, "La existencia no puede ser negativa")
    item = await get_item(db, item_id)
    if await _seen(db, client_id):
        return
    await db.batch([
        ("UPDATE items SET stock = ?, updated_at = ? WHERE id = ?", (new_stock, now_iso(), item_id)),
        record_movement(type="ajuste", user_id=user_id, item_id=item_id, qty=new_stock - item["stock"],
                        note=note, client_id=client_id),
    ])
