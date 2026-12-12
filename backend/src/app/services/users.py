from __future__ import annotations

from ..errors import AppError, now_iso
from ..security import hash_password

ROLES = ("admin", "encargado", "trabajador")
PUBLIC = "id, username, full_name, role, active, created_at"


async def get_by_username(db, username: str):
    return await db.fetch_one("SELECT * FROM users WHERE username = ?", (username.strip(),))


async def get_by_id(db, uid: int):
    return await db.fetch_one("SELECT * FROM users WHERE id = ?", (uid,))


async def list_users(db):
    return await db.fetch_all(f"SELECT {PUBLIC} FROM users WHERE username <> 'sistema' ORDER BY active DESC, full_name")


async def create_user(db, username: str, full_name: str, password: str, role: str) -> int:
    if role not in ROLES:
        raise AppError(422, "Rol inválido")
    if len(password) < 6:
        raise AppError(422, "La contraseña debe tener al menos 6 caracteres")
    if await get_by_username(db, username):
        raise AppError(409, "Ese usuario ya existe")
    return await db.execute(
        "INSERT INTO users (username, full_name, password_hash, role, created_at) VALUES (?,?,?,?,?)",
        (username.strip(), full_name.strip(), await hash_password(password), role, now_iso()),
    )


async def update_user(db, uid: int, full_name=None, role=None, active=None):
    u = await get_by_id(db, uid)
    if not u:
        raise AppError(404, "Usuario no encontrado")
    if role is not None and role not in ROLES:
        raise AppError(422, "Rol inválido")
    bump = 1 if (active == 0 or (role and role != u["role"])) else 0
    await db.execute(
        "UPDATE users SET full_name = COALESCE(?, full_name), role = COALESCE(?, role), "
        "active = COALESCE(?, active), token_version = token_version + ? WHERE id = ?",
        (full_name, role, active, bump, uid),
    )


async def reset_password(db, uid: int, new_password: str):
    if len(new_password) < 6:
        raise AppError(422, "La contraseña debe tener al menos 6 caracteres")
    if not await get_by_id(db, uid):
        raise AppError(404, "Usuario no encontrado")
    await db.execute("UPDATE users SET password_hash = ?, token_version = token_version + 1 WHERE id = ?",
                     (await hash_password(new_password), uid))
