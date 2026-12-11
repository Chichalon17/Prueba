# Servidor en la nube (API) — Plan de implementación (Parte 1 de 3)

> **Para agentes:** SUB-SKILL REQUERIDA: usar superpowers:subagent-driven-development (recomendado) o superpowers:executing-plans para implementar este plan tarea por tarea. Los pasos usan casillas (`- [ ]`).

**Meta:** API en Python que guarda inventario, solicitudes, movimientos y reportes de la app HEMCO, desplegada en Cloudflare y lista para que la app (Parte 2) y el modo sin conexión (Parte 3) la consuman.

**Arquitectura:** FastAPI corriendo en Cloudflare Python Workers con base de datos D1 (SQLite). Toda la lógica de negocio vive en servicios Python puros que reciben un objeto `Database` asíncrono; en producción es un adaptador de D1 y en pruebas es `sqlite3` en memoria, así todo se prueba con pytest sin Cloudflare. Los routers solo validan, verifican el rol y llaman a los servicios.

**Tecnología:** Python 3.12, FastAPI, Pydantic v2, Cloudflare Workers (Python, `workers.asgi`), D1, `uv` + `pywrangler`, pytest + pytest-asyncio + httpx.

**Spec:** `docs/superpowers/specs/2026-12-11-inventario-hemco-design.md`

**Partes siguientes (planes aparte):** Parte 2 — app PWA (pantalla de inicio animada, pantallas por rol, escáner, gráficas, Excel). Parte 3 — modo sin conexión en el cliente + APK con Capacitor.

## Restricciones globales

- Roles exactos: `admin`, `encargado`, `trabajador`.
- Estados de solicitud exactos: `pendiente`, `aprobada`, `rechazada`, `entregada_parcial`, `entregada`, `cerrada`, `cancelada`.
- Tipos de movimiento exactos: `alta_articulo`, `edicion_articulo`, `baja_articulo`, `entrada`, `ajuste`, `solicitud_creada`, `aprobada`, `rechazada`, `cancelada`, `entrega`, `devolucion`.
- Estado de devolución: `bueno`, `danado`, `perdido`. Solo `bueno` regresa a existencias.
- Una sola bodega: `items.stock` es global; `planta_id` en solicitudes y movimientos indica dónde se usa.
- Control por cantidad (sin números de serie).
- Tabla `movements` es solo-inserción: ningún endpoint la actualiza ni la borra. Bajas de artículos/usuarios/áreas/plantas son lógicas (`active = 0`).
- Sin dependencias con extensiones en C (no `bcrypt`, no `cryptography`): contraseñas con `hashlib.pbkdf2_hmac` y tokens firmados con `hmac` de la biblioteca estándar.
- Mensajes de error en español. Fechas en ISO-8601 UTC en la BD; la zona horaria `America/Managua` se aplica en la app.
- Toda acción que pueda venir de la cola sin conexión acepta un `client_id` (UUID) y es idempotente por ese valor.
- Sesión: token válido 30 días. Sin correo; el admin restablece contraseñas.

## Foco de revisión

1. **La misma acción sin conexión enviada dos veces** (reintento con señal débil) → se aplica una sola vez; la segunda responde `duplicate`. *(Test en Tarea 7.)*
2. **Entrega que deja el stock negativo o sobre una solicitud ya rechazada** → se registra igual y la solicitud queda `needs_review = 1`; nunca se rechaza. *(Tests en Tareas 6 y 7.)*
3. **Dos aprobaciones compiten por el mismo stock** → la segunda devuelve aviso de stock insuficiente y `available` nunca cuenta dos veces lo reservado. *(Test en Tarea 5.)*
4. **Un trabajador intenta ver solicitudes ajenas o usar endpoints de admin/encargado** → 403 (o 404 para solicitudes ajenas). *(Tests en Tareas 2 y 5.)*
5. **Devolver más de lo entregado, o pedir un artículo/área/planta inactivo** → 400 con mensaje claro; el historial de lo inactivo queda intacto. *(Tests en Tareas 4 y 6.)*

---

## Estructura de archivos

```
backend/
  pyproject.toml            dependencias y config de pytest
  wrangler.toml             Worker + binding D1 "DB"
  migrations/0001_init.sql  esquema completo
  src/entry.py              punto de entrada del Worker (D1 → create_app)
  src/app/main.py           create_app(db) -> FastAPI
  src/app/db.py             protocolo Database, D1Database, SqliteDatabase
  src/app/security.py       hash/verificación de contraseñas, tokens
  src/app/deps.py           get_db, current_user, require_roles
  src/app/schemas.py        modelos Pydantic de entrada/salida
  src/app/services/users.py
  src/app/services/catalog.py      plantas, áreas, categorías, artículos, entradas/ajustes
  src/app/services/requests.py     ciclo de vida de solicitudes, entregas, devoluciones
  src/app/services/movements.py    record_movement + consultas de historial
  src/app/services/sync.py         aplicar cola de acciones sin conexión
  src/app/services/reports.py
  src/app/routers/{auth,users,catalog,items,requests,sync,reports}.py
  tests/conftest.py         db sqlite en memoria + cliente httpx + usuarios semilla
  tests/test_*.py
```

## Esquema (migrations/0001_init.sql)

- `users(id INTEGER PK, username TEXT UNIQUE NOT NULL, full_name TEXT NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','encargado','trabajador')), active INTEGER NOT NULL DEFAULT 1, token_version INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)`
- `plantas(id, name UNIQUE, active)` · `areas(id, name UNIQUE, active)` · `categories(id, name UNIQUE, active)`
- `items(id, name NOT NULL, category_id FK, barcode TEXT UNIQUE NULL, unit TEXT NOT NULL, stock REAL NOT NULL DEFAULT 0, reserved REAL NOT NULL DEFAULT 0, min_stock REAL NOT NULL DEFAULT 0, default_returnable INTEGER NOT NULL, photo_url TEXT NULL, active INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL)`
- `requests(id, client_id TEXT UNIQUE NULL, worker_id FK, planta_id FK, area_id FK, comment TEXT, status TEXT NOT NULL, created_at, decided_by NULL, decided_at NULL, reject_reason NULL, needs_review INTEGER NOT NULL DEFAULT 0, review_note TEXT NULL)`
- `request_lines(id, request_id FK, item_id FK, qty_requested REAL, qty_approved REAL NULL, qty_delivered REAL DEFAULT 0, qty_returned REAL DEFAULT 0, qty_lost REAL DEFAULT 0, returnable INTEGER NOT NULL)`
- `movements(id, client_id TEXT UNIQUE NULL, type TEXT NOT NULL, item_id NULL, qty REAL NULL, user_id FK, request_id NULL, planta_id NULL, area_id NULL, note TEXT NULL, created_at TEXT NOT NULL)`
- `sync_log(client_id TEXT PK, user_id, result TEXT NOT NULL, created_at)` — resultado guardado de cada acción de la cola.
- Semilla: categorías iniciales del spec §3 (Herramientas, Material de instalaciones residenciales, Repuestos y consumibles de motor, EPP, Material eléctrico, Instrumentación) y planta `HEMCO`.

---

### Tarea 1: Proyecto, adaptador de BD y prueba de humo en Cloudflare

**Archivos:**
- Crear: `backend/pyproject.toml`, `backend/wrangler.toml`, `backend/migrations/0001_init.sql`, `backend/src/entry.py`, `backend/src/app/main.py`, `backend/src/app/db.py`, `backend/tests/conftest.py`
- Test: `backend/tests/test_db.py`, `backend/tests/test_health.py`

**Interfaces:**
- Produce:
  - `class Database(Protocol)`: `async def fetch_all(sql: str, params: Sequence = ()) -> list[dict]`, `async def fetch_one(sql, params=()) -> dict | None`, `async def execute(sql, params=()) -> int` (devuelve `lastrowid`), `async def batch(statements: list[tuple[str, Sequence]]) -> None` (atómico).
  - `SqliteDatabase(path=":memory:")` con `async def apply_schema(sql: str)`; `D1Database(binding)`.
  - `create_app(db: Database) -> FastAPI`; `GET /api/health -> {"ok": true}`.
  - Fixtures de pytest: `db`, `client` (httpx.AsyncClient con ASGITransport).

- [ ] **Paso 1: Tests que fallan**
```python
async def test_batch_is_atomic(db):
    with pytest.raises(Exception):
        await db.batch([("INSERT INTO plantas(name, active) VALUES (?,1)", ("X",)),
                        ("INSERT INTO plantas(name, active) VALUES (?,1)", ("X",))])  # UNIQUE
    assert await db.fetch_one("SELECT * FROM plantas WHERE name='X'") is None

async def test_seed_has_hemco_and_categories(db):
    assert await db.fetch_one("SELECT id FROM plantas WHERE name='HEMCO'")
    assert len(await db.fetch_all("SELECT id FROM categories")) == 6

async def test_health(client):
    r = await client.get("/api/health"); assert r.json() == {"ok": True}
```
- [ ] **Paso 2:** `cd backend && uv run pytest -q` → FALLA (módulos inexistentes).
- [ ] **Paso 3:** Implementar `db.py`, el esquema y `create_app`. `D1Database.batch` usa `binding.batch([...prepare(sql).bind(*params)])`; `SqliteDatabase` ejecuta en una transacción. `entry.py` sigue el patrón oficial de FastAPI en Python Workers (`workers.asgi`), construyendo `create_app(D1Database(self.env.DB))`.
- [ ] **Paso 4:** `uv run pytest -q` → PASA.
- [ ] **Paso 5: Prueba de humo real (decide el plan de Cloudflare).** Crear la BD D1, aplicar la migración, `uv run pywrangler deploy`, y llamar `/api/health`. Revisar en el panel de Cloudflare el **tiempo de CPU** por petición. Si `/api/health` en caliente supera los 10 ms del plan gratis, anotarlo en `backend/README.md`: se necesitará el plan Workers Paid (USD 5/mes) y avisar a César antes de seguir.
- [ ] **Paso 6:** Commit `feat(api): proyecto base, adaptador D1/sqlite y esquema`.

### Tarea 2: Autenticación y roles

**Archivos:** Crear `src/app/security.py`, `src/app/deps.py`, `src/app/routers/auth.py`, `src/app/services/users.py` (solo `get_by_username`, `create_user`). Test: `tests/test_auth.py`.

**Interfaces:**
- Consume: `Database`.
- Produce:
  - `hash_password(pw: str) -> str` (formato `pbkdf2_sha256$<iter>$<salt_b64>$<hash_b64>`), `verify_password(pw, stored) -> bool` (comparación con `hmac.compare_digest`).
  - `create_token(user_id: int, role: str, token_version: int, secret: str, ttl_days=30) -> str`, `decode_token(token, secret) -> dict` (lanza `InvalidToken`).
  - `current_user` (dependencia FastAPI, lee `Authorization: Bearer`), `require_roles(*roles)`.
  - `POST /api/auth/login {username, password} -> {token, user:{id, username, full_name, role}}`; `GET /api/auth/me`.
  - `services.users.create_user(db, username, full_name, password, role) -> int`.
  - Script `backend/scripts/create_admin.py` que imprime el SQL de inserción del primer admin (para `wrangler d1 execute`).
- Número de iteraciones PBKDF2: constante `PBKDF2_ITERATIONS` en `security.py`, valor inicial 100_000; ajustable según la medición de la Tarea 1. El hash guarda su número de iteraciones, así subirlo luego no rompe contraseñas viejas.

- [ ] **Paso 1: Tests que fallan**
```python
def test_hash_roundtrip(): h = hash_password("clave1"); assert verify_password("clave1", h) and not verify_password("otra", h)
async def test_login_ok_and_bad(client, seed_users):
    assert (await client.post("/api/auth/login", json={"username":"admin","password":"admin123"})).status_code == 200
    r = await client.post("/api/auth/login", json={"username":"admin","password":"x"})
    assert r.status_code == 401 and r.json()["detail"] == "Usuario o contraseña incorrectos"
async def test_inactive_user_cannot_login(client, seed_users, db): ...  # active=0 → 401
async def test_token_revoked_after_version_bump(client, seed_users, db): ...  # token_version+1 → 401
async def test_trabajador_forbidden_on_admin_route(client, token_trabajador):
    r = await client.get("/api/users", headers=auth(token_trabajador)); assert r.status_code == 403
```
(`seed_users` crea `admin/admin123`, `enc/enc123` (encargado), `juan/juan123` y `pedro/pedro123` (trabajadores); fixtures `token_admin`, `token_encargado`, `token_trabajador`.)
- [ ] **Paso 2:** `uv run pytest tests/test_auth.py -q` → FALLA.
- [ ] **Paso 3:** Implementar. El secreto viene de `env.JWT_SECRET` (secreto de Wrangler); en tests, `"test-secret"`.
- [ ] **Paso 4:** → PASA. **Paso 5:** Commit `feat(api): login, tokens y control por rol`.

### Tarea 3: Configuración del admin (usuarios, plantas, áreas, categorías)

**Archivos:** Crear `src/app/routers/users.py`, `src/app/routers/catalog.py`, ampliar `services/users.py`, crear `services/catalog.py` (parte de configuración). Test: `tests/test_admin_config.py`.

**Interfaces:**
- Produce (todos `require_roles("admin")` salvo los GET de listas, que sirven a cualquier usuario con sesión):
  - `GET/POST /api/users`, `PATCH /api/users/{id}` (full_name, role, active), `POST /api/users/{id}/reset-password {new_password}` → incrementa `token_version`.
  - `GET/POST /api/plantas`, `PATCH /api/plantas/{id}`; igual para `/api/areas` y `/api/categories`. `GET` devuelve solo activos salvo `?include_inactive=1` (solo admin).
- [ ] **Paso 1: Tests que fallan:** crear usuario con username repetido → 409 `"Ese usuario ya existe"`; reset de contraseña invalida el token anterior y permite login con la nueva; desactivar un área la saca de `GET /api/areas` pero no borra la fila; `encargado` recibe 403 en `POST /api/areas`; contraseña de menos de 6 caracteres → 422.
- [ ] **Paso 2:** → FALLA. **Paso 3:** Implementar. **Paso 4:** → PASA.
- [ ] **Paso 5:** Commit `feat(api): gestión de usuarios, plantas, áreas y categorías`.

### Tarea 4: Artículos, código de barras, entradas y ajustes de stock

**Archivos:** Crear `services/movements.py`, ampliar `services/catalog.py`, crear `routers/items.py`. Test: `tests/test_items.py`.

**Interfaces:**
- Produce:
  - `record_movement(db, *, type, user_id, item_id=None, qty=None, request_id=None, planta_id=None, area_id=None, note=None, client_id=None) -> tuple[str, Sequence]` — devuelve la sentencia INSERT para meterla en un `batch` junto con el cambio que la origina (movimiento y cambio son atómicos).
  - `GET /api/items?q=&category_id=&barcode=` (cualquier rol; incluye `available = stock - reserved` y `low_stock = stock <= min_stock`).
  - `GET /api/items/by-barcode/{code}` → 200 con el artículo o 404 `"Código no registrado"`.
  - `POST /api/items`, `PATCH /api/items/{id}`, `DELETE /api/items/{id}` (baja lógica) — `require_roles("admin","encargado")`; generan `alta_articulo`/`edicion_articulo`/`baja_articulo`.
  - `POST /api/items/{id}/entries {qty>0, note, client_id?}` → `entrada`; `POST /api/items/{id}/adjust {new_stock, note (obligatoria), client_id?}` → `ajuste` con `qty = new_stock - stock`.
- [ ] **Paso 1: Tests que fallan:** barcode repetido → 409 `"Ese código ya está asignado a otro artículo"`; buscar por código existente/inexistente; entrada suma stock y deja un movimiento `entrada`; ajuste sin nota → 422; `trabajador` recibe 403 al crear; baja lógica oculta el artículo de `GET /api/items` pero sus movimientos siguen en BD.
- [ ] **Paso 2:** → FALLA. **Paso 3:** Implementar. **Paso 4:** → PASA.
- [ ] **Paso 5:** Commit `feat(api): artículos, códigos de barra y movimientos de stock`.

### Tarea 5: Solicitudes — crear, aprobar (reservar), rechazar, cancelar, consultar

**Archivos:** Crear `services/requests.py`, `routers/requests.py`, modelos en `schemas.py`. Test: `tests/test_requests.py`.

**Interfaces:**
- Produce:
  - `create_request(db, worker_id, planta_id, area_id, lines: list[{item_id, qty, returnable}], comment=None, client_id=None) -> int`. Valida planta, área y artículos activos; `qty > 0`. Movimiento `solicitud_creada`.
  - `approve_request(db, admin_id, request_id, approved: dict[line_id, qty] | None) -> list[str]` (avisos). Solo desde `pendiente`. `qty_approved` por defecto = `qty_requested`; suma a `items.reserved`. Si `available < qty`, aprueba igual y devuelve aviso `"Stock insuficiente de <nombre>: disponible <n>"`.
  - `reject_request(db, admin_id, request_id, reason: str)`; `cancel_request(db, worker_id, request_id)` (solo el dueño, solo `pendiente`).
  - Endpoints: `POST /api/requests` (trabajador, admin y encargado también pueden pedir), `POST /api/requests/{id}/approve`, `/reject` (admin), `/cancel` (dueño), `GET /api/requests?status=&mine=1` (trabajador solo ve las suyas siempre), `GET /api/requests/{id}` (ajena para trabajador → 404).
- [ ] **Paso 1: Tests que fallan:**
```python
async def test_two_approvals_compete_for_stock(...):
    # item stock 5; solicitud A pide 4, B pide 3
    assert await approve_request(db, admin, a, None) == []
    warns = await approve_request(db, admin, b, None)
    assert warns == ["Stock insuficiente de Guantes: disponible 1"]
    item = await get_item(db, guantes); assert item["reserved"] == 7 and item["stock"] == 5
```
  Más: pedir artículo inactivo → 400 `"El artículo ya no está disponible"`; trabajador ve solo sus solicitudes y recibe 404 en una ajena; aprobar una `rechazada` → 409; cancelar ajena → 404; rechazo sin motivo → 422.
- [ ] **Paso 2:** → FALLA. **Paso 3:** Implementar. **Paso 4:** → PASA.
- [ ] **Paso 5:** Commit `feat(api): ciclo de solicitudes con reserva de stock`.

### Tarea 6: Entregas y devoluciones

**Archivos:** Ampliar `services/requests.py` y `routers/requests.py`. Test: `tests/test_delivery.py`.

**Interfaces:**
- Produce:
  - `deliver(db, encargado_id, request_id, quantities: dict[line_id, qty], client_id=None) -> dict` → `{status, needs_review}`. Resta de `stock`, resta de `reserved` hasta lo reservado de esa línea. Estado `entregada` si todas las líneas llegan a `qty_approved`, si no `entregada_parcial`. Si la solicitud no está `aprobada`/`entregada_parcial` **o** el stock queda negativo: aplica igual, `needs_review = 1`, `review_note` explica la causa. Movimiento `entrega`.
  - `register_return(db, encargado_id, line_id, qty, condition: "bueno"|"danado"|"perdido", client_id=None)`. Solo líneas `returnable`; `qty_returned + qty_lost + qty <= qty_delivered`, si no 400 `"No se puede devolver más de lo entregado"`. `bueno` suma a stock; `danado` y `perdido` no (perdido suma a `qty_lost`). Movimiento `devolucion` con la condición en `note`.
  - Cierre automático: `cerrada` cuando todo lo aprobado se entregó y toda línea retornable quedó saldada.
  - `POST /api/requests/{id}/deliver`, `POST /api/request-lines/{id}/return` — `require_roles("admin","encargado")`. `POST /api/requests/{id}/resolve-review {note}` (admin) pone `needs_review = 0`.
- [ ] **Paso 1: Tests que fallan:** entrega parcial y luego total cambia estado; solicitud solo de consumibles pasa a `cerrada` al entregarse; retornable queda `entregada` hasta devolverse y luego `cerrada`; devolución `bueno` repone stock y `danado` no; devolver de más → 400; **entrega que deja stock en −2 → 200, `needs_review == 1`**; entrega sobre `rechazada` → 200 con `needs_review == 1`.
- [ ] **Paso 2:** → FALLA. **Paso 3:** Implementar. **Paso 4:** → PASA.
- [ ] **Paso 5:** Commit `feat(api): entregas, devoluciones y marcas de revisión`.

### Tarea 7: Sincronización de la cola sin conexión

**Archivos:** Crear `services/sync.py`, `routers/sync.py`. Test: `tests/test_sync.py`.

**Interfaces:**
- Consume: `create_request`, `approve_request`, `reject_request`, `cancel_request`, `deliver`, `register_return` y las entradas/ajustes de la Tarea 4.
- Produce:
  - `POST /api/sync {actions: [{client_id, type, created_at, payload}]}` → `{results: [{client_id, status: "applied"|"duplicate"|"rejected", message, server_id?}], snapshot_at}`. Tipos: `create_request`, `approve`, `reject`, `cancel`, `deliver`, `return`, `stock_entry`, `stock_adjust`, `item_create`.
  - Aplica en orden. Cada acción verifica el rol del usuario igual que su endpoint. Si `client_id` ya está en `sync_log`, devuelve el resultado guardado con status `duplicate`. Errores de validación → `rejected` con el mensaje en español, y se sigue con las demás.
  - Referencias locales: una acción puede apuntar a una solicitud creada en la misma cola con `payload.request_client_id`; el servidor la resuelve buscando `requests.client_id`.
  - `GET /api/sync/snapshot` → artículos activos (con `available`), plantas, áreas, categorías y las solicitudes visibles para el usuario; lo usa la Parte 3 para refrescar el caché.
- [ ] **Paso 1: Tests que fallan:**
```python
async def test_same_action_twice_applies_once(...):
    act = {"client_id": "c-1", "type": "stock_entry", "created_at": "...", "payload": {"item_id": guantes, "qty": 10}}
    r1 = await sync(client, enc, [act]); r2 = await sync(client, enc, [act])
    assert r1[0]["status"] == "applied" and r2[0]["status"] == "duplicate"
    assert (await get_item(db, guantes))["stock"] == 15  # 5 + 10, no 25
```
  Más: cola con `create_request` y luego `deliver` con `request_client_id` funciona en un solo envío; trabajador enviando `approve` → `rejected` `"No tenés permiso para esta acción"` y las demás acciones siguen; `deliver` offline sobre solicitud rechazada → `applied` con `needs_review`.
- [ ] **Paso 2:** → FALLA. **Paso 3:** Implementar. **Paso 4:** → PASA.
- [ ] **Paso 5:** Commit `feat(api): sincronización idempotente de acciones sin conexión`.

### Tarea 8: Reportes y datos para gráficas/Excel

**Archivos:** Crear `services/reports.py`, `routers/reports.py`. Test: `tests/test_reports.py`.

**Interfaces:**
- Produce (todos `require_roles("admin")`, filtros comunes `from`, `to`, `planta_id`, `area_id`, `category_id`; fechas límite inclusivas):
  - `GET /api/reports/consumption` → `[{item_id, item, category, unit, qty_delivered, qty_returned_good, qty_net, by_planta: {...}, by_area: {...}}]` (neto = entregado − devuelto bueno).
  - `GET /api/reports/by-worker?category_id=` → `[{worker_id, worker, qty_net, requests}]` ordenado desc (el de EPP se pide con la categoría EPP).
  - `GET /api/reports/outstanding-returns` → `[{request_id, worker, item, qty_out, delivered_at, days_out}]`.
  - `GET /api/reports/low-stock`, `GET /api/reports/inventory`, `GET /api/reports/movements` (paginado `?page=&size=`, máx. 500).
  - `GET /api/reports/review` → solicitudes con `needs_review = 1`.
- [ ] **Paso 1: Tests que fallan:** con un escenario fijo (Juan pide 3 pares de guantes EPP y Pedro 1, ambos entregados; Pedro devuelve 1 taladro en buen estado) verificar: `by-worker` con EPP da Juan 3 y Pedro 1 en ese orden; el consumo neto del taladro es 0; `outstanding-returns` lista solo lo no devuelto con `days_out` correcto; el filtro por fechas excluye movimientos fuera del rango; el encargado recibe 403.
- [ ] **Paso 2:** → FALLA. **Paso 3:** Implementar con SQL de agregación (GROUP BY sobre `movements` y `request_lines`). **Paso 4:** → PASA.
- [ ] **Paso 5:** Commit `feat(api): reportes de consumo, por trabajador y pendientes`.

### Tarea 9: Despliegue final y verificación en Cloudflare

**Archivos:** Crear `backend/README.md` (cómo desplegar, crear admin y cambiar el secreto) y `backend/scripts/smoke.py` (recorre el flujo completo contra una URL).

- [ ] **Paso 1:** `uv run pytest -q` → todo PASA.
- [ ] **Paso 2:** Aplicar migraciones a la D1 remota, configurar `JWT_SECRET` con `pywrangler secret put`, crear el admin con `scripts/create_admin.py` y desplegar.
- [ ] **Paso 3:** `uv run python scripts/smoke.py https://<worker>.workers.dev` → login admin, crear trabajador, artículo con código de barras, solicitud, aprobación, entrega, devolución, sync duplicado y reporte; imprime `SMOKE OK`.
- [ ] **Paso 4:** Revisar el CPU por petición en el panel (sobre todo el login). Anotar en el README el plan necesario (gratis o USD 5/mes).
- [ ] **Paso 5:** Commit `chore(api): despliegue en Cloudflare y prueba de humo`.
