from pathlib import Path

import pytest

from app.db import SqliteDatabase
from app.security import hash_password, verify_password

MIG = Path(__file__).resolve().parents[1] / "migrations"


async def item(client, h, iid):
    return (await client.get(f"/api/items/{iid}", headers=h)).json()


async def new_req(client, h, seed, lines, **kw):
    body = {"planta_id": seed["planta"], "area_id": seed["area"], "lines": lines, **kw}
    r = await client.post("/api/requests", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


# ---------- base / seguridad ----------
async def test_health(client):
    assert (await client.get("/api/health")).json() == {"ok": True}


async def test_batch_is_atomic(db):
    with pytest.raises(Exception):
        await db.batch([("INSERT INTO plantas(name) VALUES (?)", ("X",)), ("INSERT INTO plantas(name) VALUES (?)", ("X",))])
    assert await db.fetch_one("SELECT * FROM plantas WHERE name='X'") is None


async def test_seed_migration_loads_full_inventory():
    d = SqliteDatabase()
    await d.apply_schema((MIG / "0001_init.sql").read_text(encoding="utf-8"))
    await d.apply_schema((MIG / "0002_inventario_inicial.sql").read_text(encoding="utf-8"))
    assert (await d.fetch_one("SELECT COUNT(*) n FROM items"))["n"] == 276
    # Módulo base ET200SP: 10 con salida 5 -> quedan 5
    row = await d.fetch_one("SELECT stock FROM items WHERE name='Módulo base ET200SP 6ES7193'")
    assert row["stock"] == 5
    assert await d.fetch_one("SELECT id FROM ubicaciones WHERE grupo='Bodega general' AND estante='Estante 9'")


async def test_history_cannot_be_modified(db, seed):
    await db.execute("INSERT INTO movements (type, user_id, created_at) VALUES ('entrada', ?, 'x')", (seed["admin"],))
    with pytest.raises(Exception):
        await db.execute("DELETE FROM movements")


async def test_hash_roundtrip():
    h = await hash_password("clave1")
    assert await verify_password("clave1", h) and not await verify_password("otra", h)
    from app.security import hash_password_sync
    assert await verify_password("clave2", hash_password_sync("clave2"))


async def test_login_errors(client, seed, db):
    r = await client.post("/api/auth/login", json={"username": "admin", "password": "x"})
    assert r.status_code == 401 and r.json()["detail"] == "Usuario o contraseña incorrectos"
    await db.execute("UPDATE users SET active = 0 WHERE username = 'pedro'")
    assert (await client.post("/api/auth/login", json={"username": "pedro", "password": "pedro123"})).status_code == 401


async def test_reset_password_revokes_old_token(client, h, seed):
    r = await client.post(f"/api/users/{seed['juan']}/reset-password", json={"new_password": "nueva123"}, headers=h["admin"])
    assert r.status_code == 200
    assert (await client.get("/api/auth/me", headers=h["juan"])).status_code == 401
    assert (await client.post("/api/auth/login", json={"username": "juan", "password": "nueva123"})).status_code == 200


async def test_role_guards(client, h):
    assert (await client.get("/api/users", headers=h["juan"])).status_code == 403
    assert (await client.post("/api/areas", json={"name": "X"}, headers=h["enc"])).status_code == 403
    assert (await client.post("/api/items", json={"name": "X"}, headers=h["juan"])).status_code == 403
    assert (await client.get("/api/reports/by-worker", headers=h["enc"])).status_code == 403


async def test_admin_config(client, h):
    r = await client.post("/api/users", json={"username": "juan", "full_name": "Otro", "password": "123456", "role": "trabajador"}, headers=h["admin"])
    assert r.status_code == 409 and r.json()["detail"] == "Ese usuario ya existe"
    r = await client.post("/api/users", json={"username": "ana", "full_name": "Ana", "password": "123", "role": "trabajador"}, headers=h["admin"])
    assert r.status_code == 422
    aid = (await client.post("/api/areas", json={"name": "Planta de muestreo"}, headers=h["admin"])).json()["id"]
    await client.patch(f"/api/areas/{aid}", json={"active": 0}, headers=h["admin"])
    names = [a["name"] for a in (await client.get("/api/areas", headers=h["juan"])).json()]
    assert "Planta de muestreo" not in names


# ---------- artículos ----------
async def test_items_barcode_and_stock(client, h, seed, db):
    r = await client.post("/api/items", json={"name": "Lentes", "barcode": "750100", "stock": 3}, headers=h["enc"])
    lid = r.json()["id"]
    r = await client.post("/api/items", json={"name": "Otro", "barcode": "750100"}, headers=h["enc"])
    assert r.status_code == 409 and r.json()["detail"] == "Ese código ya está asignado a otro artículo"
    assert (await client.get("/api/items/by-barcode/750100", headers=h["juan"])).json()["id"] == lid
    r = await client.get("/api/items/by-barcode/999", headers=h["juan"])
    assert r.status_code == 404 and r.json()["detail"] == "Código no registrado"
    assert (await client.post(f"/api/items/{lid}/entries", json={"qty": 10}, headers=h["enc"])).json()["stock"] == 13
    assert (await client.post(f"/api/items/{lid}/adjust", json={"new_stock": 2, "note": ""}, headers=h["enc"])).status_code == 422
    await client.delete(f"/api/items/{lid}", headers=h["enc"])
    assert lid not in [i["id"] for i in (await client.get("/api/items", headers=h["juan"])).json()]
    assert (await db.fetch_one("SELECT COUNT(*) n FROM movements WHERE item_id = ?", (lid,)))["n"] >= 3


# ---------- solicitudes ----------
async def test_two_approvals_compete_for_stock(client, h, seed):
    a = await new_req(client, h["juan"], seed, [{"item_id": seed["guantes"], "qty": 4}])
    b = await new_req(client, h["pedro"], seed, [{"item_id": seed["guantes"], "qty": 3}])
    assert (await client.post(f"/api/requests/{a['id']}/approve", json={}, headers=h["admin"])).json()["warnings"] == []
    w = (await client.post(f"/api/requests/{b['id']}/approve", json={}, headers=h["admin"])).json()["warnings"]
    assert w == ["Stock insuficiente de Guantes: disponible 1"]
    g = await item(client, h["admin"], seed["guantes"])
    assert g["reserved"] == 7 and g["stock"] == 5


async def test_request_visibility_and_rules(client, h, seed, db):
    a = await new_req(client, h["juan"], seed, [{"item_id": seed["guantes"], "qty": 1}])
    assert (await client.get(f"/api/requests/{a['id']}", headers=h["pedro"])).status_code == 404
    assert all(r["worker"] == "Pedro" for r in (await client.get("/api/requests", headers=h["pedro"])).json())
    assert (await client.post(f"/api/requests/{a['id']}/cancel", headers=h["pedro"])).status_code == 404
    assert (await client.post(f"/api/requests/{a['id']}/reject", json={"reason": ""}, headers=h["admin"])).status_code == 422
    await client.post(f"/api/requests/{a['id']}/reject", json={"reason": "No hay"}, headers=h["admin"])
    assert (await client.post(f"/api/requests/{a['id']}/approve", json={}, headers=h["admin"])).status_code == 409
    await db.execute("UPDATE items SET active = 0 WHERE id = ?", (seed["guantes"],))
    r = await client.post("/api/requests", json={"planta_id": seed["planta"], "area_id": seed["area"],
                                                 "lines": [{"item_id": seed["guantes"], "qty": 1}]}, headers=h["juan"])
    assert r.status_code == 400 and r.json()["detail"] == "El artículo ya no está disponible"


# ---------- entregas y devoluciones ----------
async def test_partial_then_full_delivery_and_return(client, h, seed):
    r = await new_req(client, h["juan"], seed, [{"item_id": seed["taladro"], "qty": 2, "returnable": True}])
    rid, lid = r["id"], r["lines"][0]["id"]
    await client.post(f"/api/requests/{rid}/approve", json={}, headers=h["admin"])
    d = (await client.post(f"/api/requests/{rid}/deliver", json={"quantities": {lid: 1}}, headers=h["enc"])).json()
    assert d["status"] == "entregada_parcial"
    d = (await client.post(f"/api/requests/{rid}/deliver", json={"quantities": {lid: 1}}, headers=h["enc"])).json()
    assert d["status"] == "entregada" and d["needs_review"] == 0
    t = await item(client, h["admin"], seed["taladro"])
    assert t["stock"] == 0 and t["reserved"] == 0
    r = await client.post(f"/api/request-lines/{lid}/return", json={"qty": 3, "condition": "bueno"}, headers=h["enc"])
    assert r.status_code == 400 and r.json()["detail"] == "No se puede devolver más de lo entregado"
    await client.post(f"/api/request-lines/{lid}/return", json={"qty": 1, "condition": "danado"}, headers=h["enc"])
    r = (await client.post(f"/api/request-lines/{lid}/return", json={"qty": 1, "condition": "bueno"}, headers=h["enc"])).json()
    assert r["status"] == "cerrada"
    assert (await item(client, h["admin"], seed["taladro"]))["stock"] == 1  # solo el de buen estado vuelve


async def test_consumable_closes_on_delivery(client, h, seed):
    r = await new_req(client, h["juan"], seed, [{"item_id": seed["guantes"], "qty": 2}])
    await client.post(f"/api/requests/{r['id']}/approve", json={}, headers=h["admin"])
    d = (await client.post(f"/api/requests/{r['id']}/deliver", json={"quantities": {r['lines'][0]['id']: 2}}, headers=h["enc"])).json()
    assert d["status"] == "cerrada"


async def test_negative_stock_and_rejected_delivery_flag_review(client, h, seed):
    r = await new_req(client, h["juan"], seed, [{"item_id": seed["guantes"], "qty": 7}])
    await client.post(f"/api/requests/{r['id']}/approve", json={}, headers=h["admin"])
    d = await client.post(f"/api/requests/{r['id']}/deliver", json={"quantities": {r['lines'][0]['id']: 7}}, headers=h["enc"])
    assert d.status_code == 200 and d.json()["needs_review"] == 1
    assert (await item(client, h["admin"], seed["guantes"]))["stock"] == -2
    r2 = await new_req(client, h["pedro"], seed, [{"item_id": seed["taladro"], "qty": 1, "returnable": True}])
    await client.post(f"/api/requests/{r2['id']}/reject", json={"reason": "no"}, headers=h["admin"])
    d = await client.post(f"/api/requests/{r2['id']}/deliver", json={"quantities": {r2['lines'][0]['id']: 1}}, headers=h["enc"])
    assert d.status_code == 200 and d.json()["needs_review"] == 1
    assert len((await client.get("/api/reports/review", headers=h["admin"])).json()) == 2


# ---------- sincronización ----------
async def sync(client, hh, actions):
    r = await client.post("/api/sync", json={"actions": actions}, headers=hh)
    assert r.status_code == 200, r.text
    return r.json()["results"]


async def test_same_action_twice_applies_once(client, h, seed):
    act = {"client_id": "c-1", "type": "stock_entry", "payload": {"item_id": seed["guantes"], "qty": 10}}
    assert (await sync(client, h["enc"], [act]))[0]["status"] == "applied"
    assert (await sync(client, h["enc"], [act]))[0]["status"] == "duplicate"
    assert (await item(client, h["admin"], seed["guantes"]))["stock"] == 15


async def test_offline_queue_create_then_deliver_and_permissions(client, h, seed):
    res = await sync(client, h["juan"], [
        {"client_id": "r-1", "type": "create_request",
         "payload": {"planta_id": seed["planta"], "area_id": seed["area"], "lines": [{"item_id": seed["guantes"], "qty": 1}]}},
        {"client_id": "a-1", "type": "approve", "payload": {"request_client_id": "r-1"}},
        {"client_id": "x-1", "type": "stock_entry", "payload": {"item_id": seed["guantes"], "qty": -1}},
    ])
    assert res[0]["status"] == "applied"
    assert res[1] == {"client_id": "a-1", "status": "rejected", "message": "No tenés permiso para esta acción"}
    assert res[2]["status"] == "rejected"
    res = await sync(client, h["enc"], [
        {"client_id": "d-1", "type": "deliver", "payload": {"request_client_id": "r-1", "quantities": {}}},
    ])
    assert res[0]["status"] == "rejected"  # sin cantidades
    rid = (await client.get("/api/requests", headers=h["juan"])).json()[0]["id"]
    lid = (await client.get(f"/api/requests/{rid}", headers=h["juan"])).json()["lines"][0]["id"]
    res = await sync(client, h["enc"], [
        {"client_id": "d-2", "type": "deliver", "payload": {"request_client_id": "r-1", "quantities": {str(lid): 1}}},
    ])
    assert res[0]["status"] == "applied" and res[0]["needs_review"] == 1  # entregada sin aprobar


# ---------- reportes ----------
async def test_reports(client, h, seed):
    for who, it, q, ret in (("juan", "guantes", 3, False), ("pedro", "guantes", 1, False), ("pedro", "taladro", 1, True)):
        r = await new_req(client, h[who], seed, [{"item_id": seed[it], "qty": q, "returnable": ret}])
        await client.post(f"/api/requests/{r['id']}/approve", json={}, headers=h["admin"])
        await client.post(f"/api/requests/{r['id']}/deliver", json={"quantities": {r['lines'][0]['id']: q}}, headers=h["enc"])
        if ret:
            pending = (await client.get("/api/reports/outstanding-returns", headers=h["enc"])).json()
            assert len(pending) == 1 and pending[0]["days_out"] == 0
            await client.post(f"/api/request-lines/{r['lines'][0]['id']}/return", json={"qty": 1, "condition": "bueno"}, headers=h["enc"])
    w = (await client.get(f"/api/reports/by-worker?category_id={seed['epp']}", headers=h["admin"])).json()
    assert [(x["worker"], x["qty_net"]) for x in w] == [("Juan", 3), ("Pedro", 1)]
    cons = {c["item"]: c for c in (await client.get("/api/reports/consumption", headers=h["admin"])).json()}
    assert cons["Taladro"]["qty_net"] == 0 and cons["Guantes"]["qty_net"] == 4
    assert (await client.get("/api/reports/outstanding-returns", headers=h["enc"])).json() == []
    old = (await client.get("/api/reports/consumption?date_to=2000-01-01", headers=h["admin"])).json()
    assert old == []


async def test_snapshot_has_lines(client, h, seed):
    await new_req(client, h["juan"], seed, [{"item_id": seed["guantes"], "qty": 1}])
    snap = (await client.get("/api/sync/snapshot", headers=h["enc"])).json()
    assert len(snap["requests"]) == 1 and snap["lines"][0]["item"] == "Guantes"
    assert {"items", "plantas", "areas", "categories", "ubicaciones"} <= set(snap)


async def test_close_releases_reservation(client, h, seed):
    r = await new_req(client, h["juan"], seed, [{"item_id": seed["guantes"], "qty": 4}])
    await client.post(f"/api/requests/{r['id']}/approve", json={}, headers=h["admin"])
    await client.post(f"/api/requests/{r['id']}/deliver", json={"quantities": {r['lines'][0]['id']: 1}}, headers=h["enc"])
    res = (await client.post(f"/api/requests/{r['id']}/close", json={}, headers=h["admin"])).json()
    assert res["status"] == "cerrada"
    g = await item(client, h["admin"], seed["guantes"])
    assert g["reserved"] == 0 and g["stock"] == 4


async def test_broken_action_does_not_block_queue(client, h, seed):
    res = await sync(client, h["enc"], [
        {"client_id": "b-1", "type": "stock_entry", "payload": {"item_id": seed["guantes"], "qty": "mucho"}},
        {"client_id": "b-2", "type": "stock_entry", "payload": {"item_id": seed["guantes"], "qty": 1}},
    ])
    assert [r["status"] for r in res] == ["rejected", "applied"]


async def test_cargo_and_cedula(client, h, seed):
    cargos = {c["name"]: c["id"] for c in (await client.get("/api/cargos", headers=h["admin"])).json()}
    assert {"Eléctrico C", "Eléctrico B", "Eléctrico A", "Instrumentista", "Programador", "Supervisor", "Jefe"} <= set(cargos)
    r = await client.post("/api/users", json={"username": "ana", "full_name": "Ana", "password": "123456", "role": "trabajador",
                                              "cargo_id": cargos["Eléctrico C"], "cedula": "001-120395-0012a"}, headers=h["admin"])
    assert r.status_code == 201, r.text
    uid = r.json()["id"]
    bad = await client.post("/api/users", json={"username": "xx", "full_name": "Xx", "password": "123456", "role": "trabajador",
                                                "cedula": "001-120395-00121"}, headers=h["admin"])
    assert bad.status_code == 422 and "Cédula inválida" in bad.json()["detail"]
    dup = await client.post("/api/users", json={"username": "yy", "full_name": "Yy", "password": "123456", "role": "trabajador",
                                                "cedula": "0011203950012A"}, headers=h["admin"])
    assert dup.status_code == 409
    # ascenso
    await client.patch(f"/api/users/{uid}", json={"cargo_id": cargos["Eléctrico B"]}, headers=h["admin"])
    ana = next(u for u in (await client.get("/api/users", headers=h["admin"])).json() if u["id"] == uid)
    assert ana["cargo"] == "Eléctrico B" and ana["cedula"] == "001-120395-0012A"
    # entrar con la cédula
    assert (await client.post("/api/auth/login", json={"username": "001-120395-0012A", "password": "123456"})).status_code == 200


async def test_inline_params_is_safe_and_equivalent(db, seed):
    from app.db import inline_params
    evil = "x'); DROP TABLE items; --"
    sql = inline_params("INSERT INTO plantas (name) VALUES (?)", (evil,))
    await db.execute(sql)
    assert (await db.fetch_one("SELECT name FROM plantas WHERE name = ?", (evil,)))["name"] == evil
    assert await db.fetch_one("SELECT COUNT(*) n FROM items")  # la tabla sigue ahí
    assert inline_params("SELECT '?' , ?, ?, ?", (None, 1.5, True)) == "SELECT '?' , NULL, 1.5, 1"
    import pytest
    with pytest.raises(ValueError):
        inline_params("SELECT ?, ?", (1,))


async def test_cable_en_metros_con_rollos(client, h, seed):
    r = await client.post("/api/items", json={"name": "Cable THHN #12", "unit": "metro", "stock": 50,
                                              "pack_unit": "rollo", "pack_size": 100}, headers=h["enc"])
    assert r.status_code == 201, r.text
    iid = r.json()["id"]
    it = await item(client, h["enc"], iid)
    assert it["unit"] == "metro" and it["pack_unit"] == "rollo" and it["pack_size"] == 100
    # entrada de 2 rollos = 200 m (la app convierte y manda metros)
    it = (await client.post(f"/api/items/{iid}/entries", json={"qty": 200, "note": "2 rollo × 100 metro"}, headers=h["enc"])).json()
    assert it["stock"] == 250
    # pedir 12.5 m
    rq = await new_req(client, h["juan"], seed, [{"item_id": iid, "qty": 12.5}])
    await client.post(f"/api/requests/{rq['id']}/approve", json={}, headers=h["admin"])
    await client.post(f"/api/requests/{rq['id']}/deliver", json={"quantities": {rq['lines'][0]['id']: 12.5}}, headers=h["enc"])
    assert (await item(client, h["enc"], iid))["stock"] == 237.5
    bad = await client.post("/api/items", json={"name": "X", "unit": "metro", "pack_unit": "rollo"}, headers=h["enc"])
    assert bad.status_code == 422
    # quitar la presentación
    await client.patch(f"/api/items/{iid}", json={"pack_unit": ""}, headers=h["enc"])
    assert (await item(client, h["enc"], iid))["pack_unit"] is None


class FakeSender:
    def __init__(self, dead=()):
        self.sent, self.dead = [], set(dead)

    async def send(self, tokens, title, body, data):
        self.sent.append((sorted(tokens), title, body, data))
        return [t for t in tokens if t in self.dead]


async def test_admins_get_notified_of_new_requests(client, h, seed, db):
    fake = FakeSender(dead={"tok-viejo-xxxxxxxx"})
    client._transport.app.state.push = fake
    assert (await client.post("/api/push/register", json={"token": "tok-admin-12345"}, headers=h["admin"])).status_code == 200
    await client.post("/api/push/register", json={"token": "tok-viejo-xxxxxxxx"}, headers=h["admin"])
    await client.post("/api/push/register", json={"token": "tok-juan-123456"}, headers=h["juan"])  # trabajador: no recibe
    await new_req(client, h["juan"], seed, [{"item_id": seed["guantes"], "qty": 2}])
    assert len(fake.sent) == 1
    toks, title, body, data = fake.sent[0]
    assert toks == ["tok-admin-12345", "tok-viejo-xxxxxxxx"] and title.startswith("Nueva solicitud #") and "Juan" in title
    assert "Guantes (2 unidad)" in body and data["type"] == "new_request"
    assert await db.fetch_one("SELECT 1 FROM push_tokens WHERE token='tok-viejo-xxxxxxxx'") is None  # limpiado
    # también por la cola sin conexión
    await client.post("/api/sync", json={"actions": [{"client_id": "n-1", "type": "create_request", "payload": {
        "planta_id": seed["planta"], "area_id": seed["area"], "lines": [{"item_id": seed["taladro"], "qty": 1}]}}]}, headers=h["pedro"])
    assert len(fake.sent) == 2 and "Pedro" in fake.sent[1][1]
    # una falla al notificar nunca rompe la solicitud
    class Boom:
        async def send(self, *a):
            raise RuntimeError("sin internet")
    client._transport.app.state.push = Boom()
    await new_req(client, h["juan"], seed, [{"item_id": seed["guantes"], "qty": 1}])
