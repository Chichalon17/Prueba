from pathlib import Path

import httpx
import pytest

from app.db import SqliteDatabase
from app.main import create_app
from app.services import users as users_svc

MIG = Path(__file__).resolve().parents[1] / "migrations"


@pytest.fixture
async def db():
    d = SqliteDatabase()
    for f in ("0001_init.sql", "0003_cargos_cedula.sql", "0004_presentacion.sql", "0005_push.sql"):
        await d.apply_schema((MIG / f).read_text(encoding="utf-8"))
    return d


@pytest.fixture
async def client(db):
    app = create_app(db=db, secret="test-secret")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        yield c


@pytest.fixture
async def seed(db):
    ids = {}
    for u, name, pw, role in [("admin", "Admin", "admin123", "admin"), ("enc", "Encargado", "enc123", "encargado"),
                              ("juan", "Juan", "juan123", "trabajador"), ("pedro", "Pedro", "pedro123", "trabajador")]:
        ids[u] = await users_svc.create_user(db, u, name, pw, role)
    ids["planta"] = (await db.fetch_one("SELECT id FROM plantas WHERE name='HEMCO'"))["id"]
    ids["area"] = await db.execute("INSERT INTO areas (name) VALUES ('Mantenimiento')")
    epp = (await db.fetch_one("SELECT id FROM categories WHERE name='EPP'"))["id"]
    herr = (await db.fetch_one("SELECT id FROM categories WHERE name='Herramientas'"))["id"]
    now = "2026-12-01T00:00:00Z"
    ids["guantes"] = await db.execute("INSERT INTO items (name, category_id, stock, default_returnable, updated_at) VALUES ('Guantes', ?, 5, 0, ?)", (epp, now))
    ids["taladro"] = await db.execute("INSERT INTO items (name, category_id, stock, default_returnable, updated_at) VALUES ('Taladro', ?, 2, 1, ?)", (herr, now))
    ids["epp"] = epp
    return ids


async def login(client, u, pw):
    r = await client.post("/api/auth/login", json={"username": u, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


@pytest.fixture
async def h(client, seed):
    return {"admin": await login(client, "admin", "admin123"), "enc": await login(client, "enc", "enc123"),
            "juan": await login(client, "juan", "juan123"), "pedro": await login(client, "pedro", "pedro123")}
