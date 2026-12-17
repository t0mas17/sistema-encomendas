"""Order API - expõe a API REST aos clientes e publica ORDER_CREATED."""
import json
import logging
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timezone

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Query
from prometheus_client import Counter
from pydantic import BaseModel, Field

from common import mq
from common.logs import setup_logging
from common.metrics import instrument

setup_logging()
log = logging.getLogger("order-api")

DB = os.getenv("DB_PATH", "/data/orders.db")
STATE_URL = os.getenv("STATE_SERVICE_URL", "http://order-state-service:8000")
LOCK = threading.Lock()
ORDERS_CREATED = Counter("orders_created_total", "Encomendas criadas")

app = FastAPI(title="Order API")
instrument(app)


def _exec(sql, args=()):
    with LOCK:
        c = sqlite3.connect(DB)
        try:
            rows = c.execute(sql, args).fetchall()
            c.commit()
            return rows
        finally:
            c.close()


os.makedirs(os.path.dirname(DB), exist_ok=True)
_exec("CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, customer TEXT, items TEXT, total REAL, created_at TEXT)")


class Item(BaseModel):
    product: str = Field(min_length=1)
    quantity: int = Field(gt=0)
    unit_price: float = Field(ge=0)


class OrderIn(BaseModel):
    customer: str = Field(min_length=1)
    items: list[Item] = Field(min_length=1)


def to_order(r):
    return {"id": r[0], "customer": r[1], "items": json.loads(r[2]), "total": r[3], "created_at": r[4]}


def fetch_state(order_id):
    """Pergunta o estado ao Serviço de Estado (REST)."""
    try:
        r = httpx.get(f"{STATE_URL}/states/{order_id}", timeout=3)
        if r.status_code == 200:
            return r.json()
        if r.status_code == 404:
            return {"status": "CREATED", "history": []}
    except httpx.HTTPError:
        log.warning("serviço de estado indisponível", extra={"order_id": order_id})
    return {"status": "UNKNOWN", "history": []}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/orders", status_code=201)
def create_order(body: OrderIn):
    order_id = str(uuid.uuid4())
    items = [i.model_dump() for i in body.items]
    total = round(sum(i["quantity"] * i["unit_price"] for i in items), 2)
    now = datetime.now(timezone.utc).isoformat()
    _exec("INSERT INTO orders VALUES (?,?,?,?,?)", (order_id, body.customer, json.dumps(items), total, now))
    try:
        mq.publish("ORDER_CREATED", order_id, {"customer": body.customer, "items": items, "total": total})
    except Exception:
        log.exception("falha a publicar ORDER_CREATED", extra={"order_id": order_id})
        _exec("DELETE FROM orders WHERE id=?", (order_id,))
        raise HTTPException(503, "Broker indisponível, tente novamente")
    ORDERS_CREATED.inc()
    log.info("encomenda criada", extra={"order_id": order_id, "total": total})
    return {"id": order_id, "customer": body.customer, "items": items, "total": total,
            "created_at": now, "status": "CREATED"}


@app.get("/orders")
def list_orders(limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
    rows = _exec("SELECT * FROM orders ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset))
    statuses, down = {}, False
    try:
        r = httpx.get(f"{STATE_URL}/states", timeout=3)
        statuses = {s["order_id"]: s["status"] for s in r.json()}
    except Exception:
        down = True
    default = "UNKNOWN" if down else "CREATED"
    return [{**to_order(r), "status": statuses.get(r[0], default)} for r in rows]


@app.get("/orders/{order_id}")
def get_order(order_id: str):
    rows = _exec("SELECT * FROM orders WHERE id=?", (order_id,))
    if not rows:
        raise HTTPException(404, "Encomenda não encontrada")
    return {**to_order(rows[0]), "status": fetch_state(order_id)["status"]}


@app.get("/orders/{order_id}/status")
def get_status(order_id: str):
    if not _exec("SELECT 1 FROM orders WHERE id=?", (order_id,)):
        raise HTTPException(404, "Encomenda não encontrada")
    st = fetch_state(order_id)
    return {"order_id": order_id, "status": st["status"], "history": st.get("history", [])}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, log_config=None)
