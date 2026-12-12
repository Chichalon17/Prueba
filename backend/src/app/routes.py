"""Todos los endpoints de la API (/api/...). Validan, verifican rol y llaman a los servicios."""
from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .deps import current_user, get_db, get_secret, require_roles
from .errors import AppError
from .security import create_token, verify_password
from .services import catalog, reports, sync
from .services import requests as reqs
from .services import users as users_svc

router = APIRouter(prefix="/api")
ADMIN = require_roles("admin")
STAFF = require_roles("admin", "encargado")


def public_user(u):
    return {k: u.get(k) for k in ("id", "username", "full_name", "role", "cargo_id", "cedula")}


# ---------- auth ----------
class LoginIn(BaseModel):
    username: str
    password: str


@router.get("/health")
async def health():
    return {"ok": True}


@router.get("/diag")
async def diag(part: str = "db", db=Depends(get_db)):
    """Diagnóstico sin datos sensibles: ¿responde la base? ¿cuánto tarda un hash?"""
    import time
    out = {"part": part}
    if part == "db":
      try:
        out["items"] = (await db.fetch_one("SELECT COUNT(*) AS n FROM items"))["n"]
        out["admins"] = (await db.fetch_one("SELECT COUNT(*) AS n FROM users WHERE role='admin' AND username<>'sistema'"))["n"]
      except Exception as e:  # noqa: BLE001
        out["db_error"] = f"{type(e).__name__}: {e}"[:300]
      return out
    if part == "req":
      import uuid
      from .services.movements import record_movement
      from .errors import now_iso
      w = await db.fetch_one("SELECT id FROM users WHERE role='trabajador' LIMIT 1")
      pl = await db.fetch_one("SELECT id FROM plantas LIMIT 1")
      ar = await db.fetch_one("SELECT id FROM areas LIMIT 1")
      it = await db.fetch_one("SELECT id FROM items WHERE active=1 LIMIT 1")
      out["ids"] = {"w": w and w["id"], "pl": pl and pl["id"], "ar": ar and ar["id"], "it": it and it["id"]}
      if not (w and pl and ar and it):
          return out
      cid = "diag-" + str(uuid.uuid4())
      stmts = [("INSERT INTO requests (client_id, worker_id, planta_id, area_id, comment, status, created_at) VALUES (?,?,?,?,?,'pendiente',?)",
                (cid, w["id"], pl["id"], ar["id"], None, now_iso())),
               ("INSERT INTO request_lines (request_id, item_id, qty_requested, returnable) VALUES ((SELECT id FROM requests WHERE client_id = ?), ?, ?, ?)",
                (cid, it["id"], 1.0, 0)),
               record_movement(type="solicitud_creada", user_id=w["id"], item_id=it["id"], qty=1.0, request_client_id=cid,
                               planta_id=pl["id"], area_id=ar["id"]),
               ("INSERT INTO plantas (name) VALUES ('HEMCO')", ())]  # falla a propósito para deshacer todo
      try:
          await db.batch(stmts)
          out["result"] = "sin error (no debería pasar)"
      except Exception as e:  # noqa: BLE001
          out["result"] = f"{type(e).__name__}: {e}"[:400]
      out["left_behind"] = (await db.fetch_one("SELECT COUNT(*) n FROM requests WHERE client_id = ?", (cid,)))["n"]
      return out
    from .security import _pbkdf2
    n = int(part.split("-")[1]) if part.startswith("hash-") else 1000
    t = time.perf_counter()
    await _pbkdf2(b"x", b"salt", n)
    out["hash_ms"] = round((time.perf_counter() - t) * 1000, 2)
    return out


@router.post("/auth/login")
async def login(body: LoginIn, db=Depends(get_db), secret=Depends(get_secret)):
    u = await users_svc.get_by_username(db, body.username)
    if not u or not u["active"] or not await verify_password(body.password, u["password_hash"]):
        raise AppError(401, "Usuario o contraseña incorrectos")
    return {"token": create_token(u["id"], u["role"], u["token_version"], secret), "user": public_user(u)}


@router.get("/auth/me")
async def me(user=Depends(current_user)):
    return public_user(user)


# ---------- usuarios ----------
class UserIn(BaseModel):
    username: str = Field(min_length=2)
    full_name: str = Field(min_length=2)
    password: str = Field(min_length=6)
    role: Literal["admin", "encargado", "trabajador"]
    cargo_id: Optional[int] = None
    cedula: Optional[str] = None


class UserPatch(BaseModel):
    full_name: Optional[str] = None
    role: Optional[Literal["admin", "encargado", "trabajador"]] = None
    active: Optional[int] = None
    cargo_id: Optional[int] = None  # 0 = quitar cargo
    cedula: Optional[str] = None    # "" = quitar cédula


class PasswordIn(BaseModel):
    new_password: str = Field(min_length=6)


@router.get("/users")
async def users_list(_=Depends(ADMIN), db=Depends(get_db)):
    return await users_svc.list_users(db)


@router.post("/users", status_code=201)
async def users_create(body: UserIn, _=Depends(ADMIN), db=Depends(get_db)):
    return {"id": await users_svc.create_user(db, body.username, body.full_name, body.password, body.role,
                                                   body.cargo_id, body.cedula)}


@router.patch("/users/{uid}")
async def users_update(uid: int, body: UserPatch, _=Depends(ADMIN), db=Depends(get_db)):
    await users_svc.update_user(db, uid, body.full_name, body.role, body.active, body.cargo_id, body.cedula)
    return {"ok": True}


@router.post("/users/{uid}/reset-password")
async def users_reset(uid: int, body: PasswordIn, _=Depends(ADMIN), db=Depends(get_db)):
    await users_svc.reset_password(db, uid, body.new_password)
    return {"ok": True}


# ---------- plantas / áreas / categorías ----------
class NameIn(BaseModel):
    name: str


class NamePatch(BaseModel):
    name: Optional[str] = None
    active: Optional[int] = None


def _simple(table: str, path: str):
    @router.get(f"/{path}")
    async def _list(include_inactive: int = 0, user=Depends(current_user), db=Depends(get_db)):
        return await catalog.list_simple(db, table, bool(include_inactive) and user["role"] == "admin")

    @router.post(f"/{path}", status_code=201)
    async def _create(body: NameIn, _=Depends(ADMIN), db=Depends(get_db)):
        return {"id": await catalog.create_simple(db, table, body.name)}

    @router.patch(f"/{path}/{{rid}}")
    async def _update(rid: int, body: NamePatch, _=Depends(ADMIN), db=Depends(get_db)):
        await catalog.update_simple(db, table, rid, body.name, body.active)
        return {"ok": True}


for _t, _p in (("plantas", "plantas"), ("areas", "areas"), ("categories", "categories"), ("cargos", "cargos")):
    _simple(_t, _p)


class UbicIn(BaseModel):
    grupo: str
    estante: str = ""


class UbicPatch(BaseModel):
    grupo: Optional[str] = None
    estante: Optional[str] = None
    active: Optional[int] = None


@router.get("/ubicaciones")
async def ubic_list(include_inactive: int = 0, user=Depends(current_user), db=Depends(get_db)):
    return await catalog.list_ubicaciones(db, bool(include_inactive) and user["role"] == "admin")


@router.post("/ubicaciones", status_code=201)
async def ubic_create(body: UbicIn, _=Depends(STAFF), db=Depends(get_db)):
    return {"id": await catalog.create_ubicacion(db, body.grupo, body.estante)}


@router.patch("/ubicaciones/{rid}")
async def ubic_update(rid: int, body: UbicPatch, _=Depends(STAFF), db=Depends(get_db)):
    await catalog.update_ubicacion(db, rid, body.grupo, body.estante, body.active)
    return {"ok": True}


# ---------- artículos ----------
class ItemIn(BaseModel):
    name: str
    category_id: Optional[int] = None
    ubicacion_id: Optional[int] = None
    barcode: Optional[str] = None
    unit: str = "unidad"
    stock: float = 0
    min_stock: float = 0
    default_returnable: bool = False
    condition_note: Optional[str] = None
    client_id: Optional[str] = None


class ItemPatch(BaseModel):
    name: Optional[str] = None
    category_id: Optional[int] = None
    ubicacion_id: Optional[int] = None
    barcode: Optional[str] = None
    unit: Optional[str] = None
    min_stock: Optional[float] = None
    default_returnable: Optional[bool] = None
    condition_note: Optional[str] = None
    photo_url: Optional[str] = None


class EntryIn(BaseModel):
    qty: float = Field(gt=0)
    note: Optional[str] = None
    client_id: Optional[str] = None


class AdjustIn(BaseModel):
    new_stock: float = Field(ge=0)
    note: str = Field(min_length=1)
    client_id: Optional[str] = None


@router.get("/items")
async def items_list(q: Optional[str] = None, category_id: Optional[int] = None, ubicacion_id: Optional[int] = None,
                     _=Depends(current_user), db=Depends(get_db)):
    return await catalog.list_items(db, q, category_id, ubicacion_id)


@router.get("/items/by-barcode/{code}")
async def items_barcode(code: str, _=Depends(current_user), db=Depends(get_db)):
    return await catalog.get_by_barcode(db, code)


@router.get("/items/{item_id}")
async def items_get(item_id: int, _=Depends(current_user), db=Depends(get_db)):
    return await catalog.get_item(db, item_id)


@router.post("/items", status_code=201)
async def items_create(body: ItemIn, user=Depends(STAFF), db=Depends(get_db)):
    data = body.model_dump()
    return {"id": await catalog.create_item(db, user["id"], data, client_id=data.pop("client_id"))}


@router.patch("/items/{item_id}")
async def items_update(item_id: int, body: ItemPatch, user=Depends(STAFF), db=Depends(get_db)):
    await catalog.update_item(db, user["id"], item_id, body.model_dump(exclude_unset=True))
    return {"ok": True}


@router.delete("/items/{item_id}")
async def items_delete(item_id: int, user=Depends(STAFF), db=Depends(get_db)):
    await catalog.deactivate_item(db, user["id"], item_id)
    return {"ok": True}


@router.post("/items/{item_id}/entries")
async def items_entry(item_id: int, body: EntryIn, user=Depends(STAFF), db=Depends(get_db)):
    await catalog.stock_entry(db, user["id"], item_id, body.qty, body.note, body.client_id)
    return await catalog.get_item(db, item_id)


@router.post("/items/{item_id}/adjust")
async def items_adjust(item_id: int, body: AdjustIn, user=Depends(STAFF), db=Depends(get_db)):
    await catalog.adjust_stock(db, user["id"], item_id, body.new_stock, body.note, body.client_id)
    return await catalog.get_item(db, item_id)


# ---------- solicitudes ----------
class LineIn(BaseModel):
    item_id: int
    qty: float = Field(gt=0)
    returnable: bool = False


class RequestIn(BaseModel):
    planta_id: int
    area_id: int
    lines: list[LineIn] = Field(min_length=1)
    comment: Optional[str] = None
    client_id: Optional[str] = None


class ApproveIn(BaseModel):
    approved: Optional[dict[int, float]] = None


class RejectIn(BaseModel):
    reason: str = Field(min_length=1)


class DeliverIn(BaseModel):
    quantities: dict[int, float]
    client_id: Optional[str] = None


class ReturnIn(BaseModel):
    qty: float = Field(gt=0)
    condition: Literal["bueno", "danado", "perdido"]
    client_id: Optional[str] = None


class ReviewIn(BaseModel):
    note: str = ""


@router.post("/requests", status_code=201)
async def requests_create(body: RequestIn, user=Depends(current_user), db=Depends(get_db)):
    rid = await reqs.create_request(db, user["id"], body.planta_id, body.area_id,
                                    [ln.model_dump() for ln in body.lines], body.comment, body.client_id)
    return await reqs.get_request(db, rid)


@router.get("/requests")
async def requests_list(status: Optional[str] = None, mine: int = 0, needs_review: Optional[int] = None,
                        user=Depends(current_user), db=Depends(get_db)):
    return await reqs.list_requests(db, user, status, bool(mine), needs_review)


@router.get("/requests/{rid}")
async def requests_get(rid: int, user=Depends(current_user), db=Depends(get_db)):
    return await reqs.get_request(db, rid, viewer=user)


@router.post("/requests/{rid}/approve")
async def requests_approve(rid: int, body: ApproveIn, user=Depends(ADMIN), db=Depends(get_db)):
    return {"warnings": await reqs.approve_request(db, user["id"], rid, body.approved)}


@router.post("/requests/{rid}/reject")
async def requests_reject(rid: int, body: RejectIn, user=Depends(ADMIN), db=Depends(get_db)):
    await reqs.reject_request(db, user["id"], rid, body.reason)
    return {"ok": True}


@router.post("/requests/{rid}/cancel")
async def requests_cancel(rid: int, user=Depends(current_user), db=Depends(get_db)):
    await reqs.cancel_request(db, user, rid)
    return {"ok": True}


@router.post("/requests/{rid}/deliver")
async def requests_deliver(rid: int, body: DeliverIn, user=Depends(STAFF), db=Depends(get_db)):
    return await reqs.deliver(db, user["id"], rid, body.quantities, body.client_id)


@router.post("/request-lines/{line_id}/return")
async def requests_return(line_id: int, body: ReturnIn, user=Depends(STAFF), db=Depends(get_db)):
    return await reqs.register_return(db, user["id"], line_id, body.qty, body.condition, body.client_id)


@router.post("/requests/{rid}/close")
async def requests_close(rid: int, body: ReviewIn, user=Depends(ADMIN), db=Depends(get_db)):
    return await reqs.close_request(db, user["id"], rid, body.note or None)


@router.post("/requests/{rid}/resolve-review")
async def requests_review(rid: int, body: ReviewIn, user=Depends(ADMIN), db=Depends(get_db)):
    await reqs.resolve_review(db, user["id"], rid, body.note)
    return {"ok": True}


# ---------- sincronización ----------
class Action(BaseModel):
    client_id: str
    type: str
    created_at: Optional[str] = None
    payload: dict = {}


class SyncIn(BaseModel):
    actions: list[Action]


@router.post("/sync")
async def sync_post(body: SyncIn, user=Depends(current_user), db=Depends(get_db)):
    results = await sync.apply_actions(db, user, [a.model_dump() for a in body.actions])
    from .errors import now_iso
    return {"results": results, "snapshot_at": now_iso()}


@router.get("/sync/snapshot")
async def sync_snapshot(user=Depends(current_user), db=Depends(get_db)):
    return await sync.snapshot(db, user)


# ---------- reportes ----------
def _f(date_from=None, date_to=None, planta_id=None, area_id=None, category_id=None):
    return {"date_from": date_from, "date_to": date_to, "planta_id": planta_id, "area_id": area_id, "category_id": category_id}


@router.get("/reports/consumption")
async def r_consumption(f: dict = Depends(_f), _=Depends(ADMIN), db=Depends(get_db)):
    return await reports.consumption(db, f)


@router.get("/reports/by-worker")
async def r_by_worker(f: dict = Depends(_f), _=Depends(ADMIN), db=Depends(get_db)):
    return await reports.by_worker(db, f)


@router.get("/reports/outstanding-returns")
async def r_outstanding(_=Depends(STAFF), db=Depends(get_db)):
    return await reports.outstanding_returns(db)


@router.get("/reports/low-stock")
async def r_low(_=Depends(STAFF), db=Depends(get_db)):
    return await reports.low_stock(db)


@router.get("/reports/inventory")
async def r_inventory(_=Depends(STAFF), db=Depends(get_db)):
    return await reports.inventory(db)


@router.get("/reports/movements")
async def r_movements(f: dict = Depends(_f), page: int = 1, size: int = 200, _=Depends(ADMIN), db=Depends(get_db)):
    return await reports.movements(db, f, page, size)


@router.get("/reports/review")
async def r_review(user=Depends(ADMIN), db=Depends(get_db)):
    return await reqs.list_requests(db, user, needs_review=True)
