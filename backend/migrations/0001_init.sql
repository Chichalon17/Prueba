-- Esquema de la app de inventario HEMCO (Cloudflare D1 / SQLite)

CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  full_name TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('admin','encargado','trabajador')),
  active INTEGER NOT NULL DEFAULT 1,
  token_version INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS plantas (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS areas (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS categories (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  active INTEGER NOT NULL DEFAULT 1
);

-- Dónde se guarda físicamente: grupo = locker / bodega / área; estante opcional
CREATE TABLE IF NOT EXISTS ubicaciones (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  grupo TEXT NOT NULL,
  estante TEXT NOT NULL DEFAULT '',
  active INTEGER NOT NULL DEFAULT 1,
  UNIQUE (grupo, estante)
);

CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  category_id INTEGER REFERENCES categories(id),
  ubicacion_id INTEGER REFERENCES ubicaciones(id),
  barcode TEXT UNIQUE,
  unit TEXT NOT NULL DEFAULT 'unidad',
  stock REAL NOT NULL DEFAULT 0,
  reserved REAL NOT NULL DEFAULT 0,
  min_stock REAL NOT NULL DEFAULT 0,
  default_returnable INTEGER NOT NULL DEFAULT 0,
  condition_note TEXT,
  photo_url TEXT,
  active INTEGER NOT NULL DEFAULT 1,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  client_id TEXT NOT NULL UNIQUE,
  worker_id INTEGER NOT NULL REFERENCES users(id),
  planta_id INTEGER NOT NULL REFERENCES plantas(id),
  area_id INTEGER NOT NULL REFERENCES areas(id),
  comment TEXT,
  status TEXT NOT NULL CHECK (status IN ('pendiente','aprobada','rechazada','entregada_parcial','entregada','cerrada','cancelada')),
  created_at TEXT NOT NULL,
  decided_by INTEGER REFERENCES users(id),
  decided_at TEXT,
  reject_reason TEXT,
  needs_review INTEGER NOT NULL DEFAULT 0,
  review_note TEXT
);

CREATE TABLE IF NOT EXISTS request_lines (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  request_id INTEGER NOT NULL REFERENCES requests(id),
  item_id INTEGER NOT NULL REFERENCES items(id),
  qty_requested REAL NOT NULL,
  qty_approved REAL,
  qty_delivered REAL NOT NULL DEFAULT 0,
  qty_returned REAL NOT NULL DEFAULT 0,
  qty_lost REAL NOT NULL DEFAULT 0,
  returnable INTEGER NOT NULL
);

-- Historial: solo inserción
CREATE TABLE IF NOT EXISTS movements (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  client_id TEXT UNIQUE,
  type TEXT NOT NULL CHECK (type IN ('alta_articulo','edicion_articulo','baja_articulo','entrada','ajuste','importacion','salida_historica','solicitud_creada','aprobada','rechazada','cancelada','entrega','devolucion')),
  item_id INTEGER REFERENCES items(id),
  qty REAL,
  user_id INTEGER REFERENCES users(id),
  request_id INTEGER REFERENCES requests(id),
  planta_id INTEGER REFERENCES plantas(id),
  area_id INTEGER REFERENCES areas(id),
  note TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_log (
  client_id TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL,
  result TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_mov_created ON movements(created_at);
CREATE INDEX IF NOT EXISTS idx_mov_item ON movements(item_id);
CREATE INDEX IF NOT EXISTS idx_req_worker ON requests(worker_id);
CREATE INDEX IF NOT EXISTS idx_lines_req ON request_lines(request_id);

CREATE TRIGGER IF NOT EXISTS movements_no_update BEFORE UPDATE ON movements
BEGIN SELECT RAISE(ABORT, 'El historial no se puede modificar'); END;
CREATE TRIGGER IF NOT EXISTS movements_no_delete BEFORE DELETE ON movements
BEGIN SELECT RAISE(ABORT, 'El historial no se puede borrar'); END;

INSERT OR IGNORE INTO plantas (name) VALUES ('HEMCO');
INSERT OR IGNORE INTO categories (name) VALUES
  ('Herramientas'), ('Material de instalaciones residenciales'),
  ('Repuestos y consumibles de motor'), ('EPP'),
  ('Material eléctrico'), ('Instrumentación');
