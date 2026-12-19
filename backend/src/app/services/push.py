"""Notificaciones al teléfono con Firebase Cloud Messaging (FCM HTTP v1).

El servidor firma un JWT con la cuenta de servicio de Firebase (WebCrypto en
Cloudflare), lo cambia por un token de acceso de Google y envía un mensaje a
cada teléfono registrado. Nada de esto puede romper una solicitud: los errores
se registran y se ignoran.
"""
from __future__ import annotations

import base64
import json
import time
import traceback

from ..errors import AppError, now_iso

FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
_token_cache = {"token": None, "exp": 0.0}


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


class FcmSender:  # pragma: no cover - solo corre dentro de Cloudflare Workers
    def __init__(self, service_account: dict):
        self.sa = service_account

    async def _fetch(self, url: str, method: str, headers: dict, body: str):
        from js import Object, fetch  # type: ignore
        from pyodide.ffi import to_js  # type: ignore

        resp = await fetch(url, to_js({"method": method, "headers": headers, "body": body},
                                      dict_converter=Object.fromEntries))
        text = await resp.text()
        return int(resp.status), str(text)

    async def _access_token(self) -> str:
        if _token_cache["token"] and _token_cache["exp"] > time.time() + 60:
            return _token_cache["token"]
        from js import Object, Uint8Array, crypto  # type: ignore
        from pyodide.ffi import to_js  # type: ignore

        now = int(time.time())
        token_uri = self.sa.get("token_uri", "https://oauth2.googleapis.com/token")
        head = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
        claim = _b64url(json.dumps({"iss": self.sa["client_email"], "scope": FCM_SCOPE, "aud": token_uri,
                                    "iat": now, "exp": now + 3600}).encode())
        signing = f"{head}.{claim}".encode()
        pem = self.sa["private_key"]
        der = base64.b64decode("".join(l for l in pem.splitlines() if "-----" not in l))
        algo = to_js({"name": "RSASSA-PKCS1-v1_5", "hash": "SHA-256"}, dict_converter=Object.fromEntries)
        key = await crypto.subtle.importKey("pkcs8", to_js(der), algo, False, to_js(["sign"]))
        sig = await crypto.subtle.sign("RSASSA-PKCS1-v1_5", key, to_js(signing))
        jwt = f"{head}.{claim}.{_b64url(bytes(Uint8Array.new(sig).to_py()))}"
        status, text = await self._fetch(
            token_uri, "POST", {"Content-Type": "application/x-www-form-urlencoded"},
            "grant_type=urn%3Aietf%3Aparams%3Aoauth%3Agrant-type%3Ajwt-bearer&assertion=" + jwt)
        if status != 200:
            raise RuntimeError(f"Google no dio el token ({status}): {text[:200]}")
        data = json.loads(text)
        _token_cache.update(token=data["access_token"], exp=time.time() + int(data.get("expires_in", 3600)))
        return data["access_token"]

    async def send(self, tokens: list[str], title: str, body: str, data: dict) -> list[str]:
        """Envía a cada token; devuelve los tokens que ya no sirven (app desinstalada, etc.)."""
        access = await self._access_token()
        url = f"https://fcm.googleapis.com/v1/projects/{self.sa['project_id']}/messages:send"
        dead = []
        for tok in tokens:
            msg = {"message": {
                "token": tok,
                "notification": {"title": title, "body": body},
                "data": {k: str(v) for k, v in data.items()},
                "android": {"priority": "high", "notification": {
                    "channel_id": "solicitudes", "sound": "default", "icon": "ic_stat_notify", "color": "#0B4D3B"}},
            }}
            status, text = await self._fetch(url, "POST", {"Authorization": "Bearer " + access,
                                                           "Content-Type": "application/json"}, json.dumps(msg))
            if status == 404 or "UNREGISTERED" in text or ("INVALID_ARGUMENT" in text and "token" in text.lower()):
                dead.append(tok)
            elif status != 200:
                print(f"FCM {status}: {text[:300]}")
        return dead


def sender_from_env(env):
    raw = getattr(env, "FCM_SERVICE_ACCOUNT", None) if env is not None else None
    if not raw:
        return None
    try:
        return FcmSender(json.loads(str(raw)))
    except Exception:  # noqa: BLE001
        print("FCM_SERVICE_ACCOUNT no es un JSON válido")
        return None


async def register_token(db, user_id: int, token: str, platform: str = "android"):
    token = (token or "").strip()
    if not token or len(token) > 4096:
        raise AppError(422, "Token de notificaciones inválido")
    await db.execute("DELETE FROM push_tokens WHERE token = ?", (token,))
    await db.execute("INSERT INTO push_tokens (token, user_id, platform, updated_at) VALUES (?,?,?,?)",
                     (token, user_id, platform, now_iso()))


async def unregister_token(db, user_id: int, token: str):
    await db.execute("DELETE FROM push_tokens WHERE token = ? AND user_id = ?", (token, user_id))


async def notify_new_requests(db, sender, request_ids: list[int]):
    """Avisa a los administradores activos de cada solicitud nueva (sin avisar a quien la hizo)."""
    if not sender or not request_ids:
        return
    try:
        for rid in request_ids:
            req = await db.fetch_one(
                "SELECT r.id, r.worker_id, u.full_name AS worker, a.name AS area FROM requests r "
                "JOIN users u ON u.id = r.worker_id JOIN areas a ON a.id = r.area_id WHERE r.id = ?", (rid,))
            if not req:
                continue
            lines = await db.fetch_all(
                "SELECT i.name, l.qty_requested AS q, i.unit FROM request_lines l JOIN items i ON i.id = l.item_id "
                "WHERE l.request_id = ? ORDER BY l.id", (rid,))
            rows = await db.fetch_all(
                "SELECT t.token FROM push_tokens t JOIN users u ON u.id = t.user_id "
                "WHERE u.active = 1 AND u.role = 'admin' AND u.id <> ?", (req["worker_id"],))
            tokens = [r["token"] for r in rows]
            if not tokens:
                continue
            items = ", ".join(f"{l['name']} ({l['q']:g} {l['unit']})" for l in lines[:3])
            if len(lines) > 3:
                items += f" y {len(lines) - 3} más"
            title = f"Nueva solicitud #{rid} · {req['worker']}"
            body = f"{items} — Área: {req['area']}"
            dead = await sender.send(tokens, title, body[:240], {"type": "new_request", "request_id": rid})
            for tok in dead:
                await db.execute("DELETE FROM push_tokens WHERE token = ?", (tok,))
    except Exception:  # noqa: BLE001
        traceback.print_exc()
