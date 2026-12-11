"""Genera migrations/0002_inventario_inicial.sql a partir de data/inventario_inicial.csv.

Decisiones (avisadas a César):
- Páginas 005-011 sin locker -> grupo "Bodega general"; el segundo "Estante 8" -> "Estante 9".
- Las salidas anotadas se restan de la cantidad y quedan en el historial como 'salida_historica'.
- Filas sin cantidad se cargan con existencia 0 para que el encargado la complete.
Uso: python backend/scripts/build_seed.py
"""
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data" / "inventario_inicial.csv"
OUT = ROOT / "backend" / "migrations" / "0002_inventario_inicial.sql"
NOW = "2026-12-11T00:00:00Z"

INSTRUMENTACION = re.compile(
    r"sensor|transmisor|transductor|presostato|termocupla|indicador|medidor|calibrador|plc|logo|"
    r"et200|m[oó]dulo|hmi|switch|tarjeta|nodo|ph-metro|turbid|flujo|radar|celda|interruptor de presi[oó]n|"
    r"termopozo|analizador|controlador|monitor|detector|tac[oó]metro|alineador|flex i/o|fena|profinet|"
    r"bus ?adapter|unidad base|pesómetro|electrodo",
    re.I,
)


def q(s):
    return "NULL" if s is None else "'" + str(s).replace("'", "''") + "'"


def grupo_estante(row):
    g, e = row["ubicacion"].strip(), row["estante"].strip()
    if g.startswith("SIN LOCKER"):
        g = "Bodega general"
    if e == "Estante 8 (segundo)":
        e = "Estante 9"
    return g, e


def categoria(row):
    if row["ubicacion"] == "Herramientas inventariadas":
        return "Herramientas"
    if INSTRUMENTACION.search(row["articulo"]):
        return "Instrumentación"
    return "Material eléctrico"


def salidas(texto):
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", texto or "")]


def main():
    rows = list(csv.DictReader(SRC.open(encoding="utf-8")))
    out = ["-- Generado por backend/scripts/build_seed.py — inventario inicial desde las fotos del cuaderno"]
    ubic = sorted({grupo_estante(r) for r in rows})
    for g, e in ubic:
        out.append(f"INSERT OR IGNORE INTO ubicaciones (grupo, estante) VALUES ({q(g)}, {q(e)});")
    out.append("INSERT OR IGNORE INTO users (id, username, full_name, password_hash, role, active, token_version, created_at) "
               "VALUES (1, 'sistema', 'Importación inicial', '!', 'admin', 0, 0, " + q(NOW) + ");")
    for i, r in enumerate(rows, start=1):
        g, e = grupo_estante(r)
        cant = float(r["cantidad"]) if r["cantidad"] else 0.0
        sal = salidas(r["salidas_anotadas"])
        stock = max(cant - sum(sal), 0)
        returnable = 1 if categoria(r) == "Herramientas" else 0
        nota = r["nota"] or None
        ubic_sql = f"(SELECT id FROM ubicaciones WHERE grupo={q(g)} AND estante={q(e)})"
        cat_sql = f"(SELECT id FROM categories WHERE name={q(categoria(r))})"
        out.append(
            "INSERT INTO items (id, name, category_id, ubicacion_id, unit, stock, default_returnable, condition_note, updated_at) "
            f"VALUES ({i}, {q(r['articulo'])}, {cat_sql}, {ubic_sql}, 'unidad', {stock}, {returnable}, {q(nota)}, {q(NOW)});"
        )
        note = f"Inventario inicial (cuaderno pág. {r['pagina']})" + (f" — revisar: {r['revisar']}" if r["revisar"] else "")
        out.append(
            "INSERT INTO movements (type, item_id, qty, user_id, note, created_at) "
            f"VALUES ('importacion', {i}, {cant}, 1, {q(note)}, {q(NOW)});"
        )
        for s in sal:
            out.append(
                "INSERT INTO movements (type, item_id, qty, user_id, note, created_at) "
                f"VALUES ('salida_historica', {i}, {s}, 1, 'Salida anterior al sistema (anotada en el cuaderno)', {q(NOW)});"
            )
    OUT.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"{len(rows)} artículos, {len(ubic)} ubicaciones -> {OUT.name}")


if __name__ == "__main__":
    main()
