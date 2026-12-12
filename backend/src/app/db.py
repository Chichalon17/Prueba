"""Acceso a datos: un protocolo único con dos implementaciones.

- D1Database: Cloudflare D1 (producción en Workers).
- SqliteDatabase: sqlite3 (pruebas y servidor local de respaldo).
Los servicios solo usan fetch_all / fetch_one / execute / batch.
"""
from __future__ import annotations

import sqlite3
from typing import Any, Protocol, Sequence

Stmt = tuple[str, Sequence[Any]]


class Database(Protocol):
    async def fetch_all(self, sql: str, params: Sequence[Any] = ()) -> list[dict]: ...
    async def fetch_one(self, sql: str, params: Sequence[Any] = ()) -> dict | None: ...
    async def execute(self, sql: str, params: Sequence[Any] = ()) -> int: ...
    async def batch(self, statements: list[Stmt]) -> None: ...


class SqliteDatabase:
    def __init__(self, path: str = ":memory:"):
        self.conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")

    async def apply_schema(self, sql: str) -> None:
        self.conn.executescript(sql)

    async def fetch_all(self, sql, params=()):
        return [dict(r) for r in self.conn.execute(sql, tuple(params)).fetchall()]

    async def fetch_one(self, sql, params=()):
        r = self.conn.execute(sql, tuple(params)).fetchone()
        return dict(r) if r else None

    async def execute(self, sql, params=()):
        cur = self.conn.execute(sql, tuple(params))
        return cur.lastrowid

    async def batch(self, statements):
        cur = self.conn.cursor()
        cur.execute("BEGIN")
        try:
            for sql, params in statements:
                cur.execute(sql, tuple(params))
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise


class D1Database:  # pragma: no cover - solo corre dentro de Cloudflare Workers
    def __init__(self, binding):
        self.binding = binding

    def _prepare(self, sql, params):
        from pyodide.ffi import jsnull  # type: ignore

        stmt = self.binding.prepare(sql)
        if params:
            stmt = stmt.bind(*[jsnull if p is None else p for p in params])
        return stmt

    @staticmethod
    def _rows(result) -> list[dict]:
        rows = result.results
        rows = rows.to_py() if hasattr(rows, "to_py") else rows
        return [dict(r) for r in rows]

    async def fetch_all(self, sql, params=()):
        return self._rows(await self._prepare(sql, params).all())

    async def fetch_one(self, sql, params=()):
        rows = await self.fetch_all(sql, params)
        return rows[0] if rows else None

    async def execute(self, sql, params=()):
        res = await self._prepare(sql, params).run()
        meta = res.meta.to_py() if hasattr(res.meta, "to_py") else res.meta
        return meta.get("last_row_id")

    async def batch(self, statements):
        # Se arma el arreglo directamente en JS: con una lista de Python los
        # proxies de cada sentencia se destruían antes de llegar a D1.
        from js import Array  # type: ignore

        if not statements:
            return
        arr = Array.new()
        for sql, params in statements:
            arr.push(self._prepare(sql, params))
        await self.binding.batch(arr)
