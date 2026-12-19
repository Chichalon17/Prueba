-- Presentación opcional de un artículo (ej. 1 rollo = 100 metro) para registrar entradas por rollo
ALTER TABLE items ADD COLUMN pack_unit TEXT;
ALTER TABLE items ADD COLUMN pack_size REAL;
