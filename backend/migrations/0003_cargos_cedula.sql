-- Cargo y cédula de cada usuario
CREATE TABLE IF NOT EXISTS cargos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  active INTEGER NOT NULL DEFAULT 1
);
INSERT OR IGNORE INTO cargos (name) VALUES
  ('Eléctrico C'), ('Eléctrico B'), ('Eléctrico A'), ('Instrumentista'), ('Programador'), ('Supervisor'), ('Jefe');
ALTER TABLE users ADD COLUMN cargo_id INTEGER REFERENCES cargos(id);
ALTER TABLE users ADD COLUMN cedula TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_cedula ON users(cedula);
