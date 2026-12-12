from __future__ import annotations

import json

from ..db import now_utc


def audit(conn, actor, action, entity, entity_id, before=None, after=None, reason=None, correlation_id="-"):
    conn.execute("""INSERT INTO audit_logs(actor_user_id,action,entity,entity_id,before_json,after_json,reason,recorded_at,correlation_id)
                    VALUES (?,?,?,?,?,?,?,?,?)""",
                 (actor, action, entity, entity_id,
                  None if before is None else json.dumps(before, ensure_ascii=False, default=str, sort_keys=True),
                  None if after is None else json.dumps(after, ensure_ascii=False, default=str, sort_keys=True),
                  reason, now_utc(), correlation_id))


def row(conn, table, key, value):
    r = conn.execute(f"SELECT * FROM {table} WHERE {key} = ?", (value,)).fetchone()
    return dict(r) if r else None
