from __future__ import annotations

from ..errors import now_iso


def record_movement(*, type: str, user_id: int, item_id=None, qty=None, request_id=None,
                    request_client_id: str | None = None, planta_id=None, area_id=None,
                    note=None, client_id=None):
    """Devuelve el INSERT del movimiento para meterlo en el mismo batch que el cambio.

    request_client_id permite apuntar a una solicitud creada en el mismo batch.
    """
    req_sql = "?"
    req_param = request_id
    if request_client_id is not None:
        req_sql = "(SELECT id FROM requests WHERE client_id = ?)"
        req_param = request_client_id
    sql = ("INSERT INTO movements (client_id, type, item_id, qty, user_id, request_id, planta_id, area_id, note, created_at) "
           f"VALUES (?, ?, ?, ?, ?, {req_sql}, ?, ?, ?, ?)")
    return sql, (client_id, type, item_id, qty, user_id, req_param, planta_id, area_id, note, now_iso())
