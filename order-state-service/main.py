"""Serviço de Estado de Encomendas - consome todos os eventos e mantém o estado."""
import json
import logging
import os
import sqlite3
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import uvicorn
from fastapi import FastAPI, HTTPException
from prometheus_client import Gauge

from common import mq
from common.logs import setup_logging
from common.metrics import instrument

setup_logging()
log = logging.getLogger("order-state-service")

DB = os.getenv("DB_PATH", "/data/state.db")
LOCK = threading.Lock()
ALL_STATES = ["CREATED", "PAYMENT_APPROVED", "PAYMENT_REJECTED", "STOCK_RESERVED",
              "STOCK_UNAVAILABLE", "CONFIRMED", "CANCELLED"]
ORDERS_BY_STATE = Gauge("orders_by_state", "Encomendas por estado atual", ["state"])

# evento -> sequência de estados por que a encomenda passa
TRANSITIONS = {
    "ORDER_CREATED": ["CREATED"],
    "PAYMENT_APPROVED": ["PAYMENT_APPROVED"],
    "PAYMENT_REJECTED": ["PAYMENT_REJECTED", "CANCELLED"],
    "STOCK_RESERVED": ["STOCK_RESERVED", "CONFIRMED"],      # o stock só é reservado após pagamento aprovado
    "STOCK_UNAVAILABLE": ["STOCK_UNAVAILABLE", "CANCELLED"],
}


def _exec(sql, args=()):
    with LOCK:
        c = sqlite3.connect(DB)
        try:
            rows = c.execute(sql, args).fetchall()
            c.commit()
            return rows
        finally:
            c.close()


def refresh_gauge():
    counts = dict(_exec("SELECT status, COUNT(*) FROM states GROUP BY status"))
    for s in ALL_STATES:
        ORDERS_BY_STATE.labels(s).set(counts.get(s, 0))


def handle(msg):
    order_id, etype = msg["order_id"], msg["type"]
    new_states = TRANSITIONS.get(etype)
    if not new_states:
        return
    rows = _exec("SELECT history FROM states WHERE order_id=?", (order_id,))
    if etype == "ORDER_CREATED" and rows:
        return  # já existe (evento duplicado ou chegou tarde)
    history = json.loads(rows[0][0]) if rows else []
    now = datetime.now(timezone.utc).isoformat()
    for s in new_states:
        history.append({"status": s, "at": now})
    _exec(
        "INSERT INTO states VALUES (?,?,?,?) ON CONFLICT(order_id) DO UPDATE SET "
        "status=excluded.status, history=excluded.history, updated_at=excluded.updated_at",
        (order_id, new_states[-1], json.dumps(history), now),
    )
    refresh_gauge()
    log.info("estado atualizado", extra={"order_id": order_id, "status": new_states[-1]})


@asynccontextmanager
async def lifespan(app):
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    _exec("CREATE TABLE IF NOT EXISTS states (order_id TEXT PRIMARY KEY, status TEXT NOT NULL, "
          "history TEXT NOT NULL, updated_at TEXT NOT NULL)")
    refresh_gauge()
    threading.Thread(target=mq.consume, args=("order-state.events", list(TRANSITIONS), handle), daemon=True).start()
    yield


app = FastAPI(title="Order State Service", lifespan=lifespan)
instrument(app)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/states")
def list_states():
    rows = _exec("SELECT order_id, status, updated_at FROM states ORDER BY updated_at DESC")
    return [{"order_id": r[0], "status": r[1], "updated_at": r[2]} for r in rows]


@app.get("/states/{order_id}")
def get_state(order_id: str):
    rows = _exec("SELECT order_id, status, history, updated_at FROM states WHERE order_id=?", (order_id,))
    if not rows:
        raise HTTPException(404, "Estado não encontrado")
    r = rows[0]
    return {"order_id": r[0], "status": r[1], "history": json.loads(r[2]), "updated_at": r[3]}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, log_config=None)
