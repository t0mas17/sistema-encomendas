"""Serviço de Inventário - consome PAYMENT_APPROVED, publica STOCK_RESERVED/UNAVAILABLE."""
import logging
import os
import random
import threading
import time

from prometheus_client import Gauge, start_http_server

from common import mq
from common.logs import setup_logging

setup_logging()
log = logging.getLogger("inventory-service")

INITIAL_STOCK = int(os.getenv("INITIAL_STOCK", "200"))      # stock inicial e máximo de cada produto
RESTOCK_SECONDS = int(os.getenv("RESTOCK_SECONDS", "30"))   # de quanto em quanto tempo chega mercadoria
RESTOCK_QTY = int(os.getenv("RESTOCK_QTY", "20"))           # unidades repostas por produto

PRODUCTS = ["pizza", "hamburguer", "salada", "sumo", "sobremesa"]
STOCK = {p: INITIAL_STOCK for p in PRODUCTS}
LOCK = threading.Lock()
STOCK_LEVEL = Gauge("stock_level", "Stock disponível por produto", ["product"])
for _p, _q in STOCK.items():
    STOCK_LEVEL.labels(_p).set(_q)


def restock_loop():
    """Repõe stock periodicamente, até ao máximo INITIAL_STOCK."""
    while True:
        time.sleep(RESTOCK_SECONDS)
        with LOCK:
            for p in PRODUCTS:
                STOCK[p] = min(INITIAL_STOCK, STOCK[p] + RESTOCK_QTY)
                STOCK_LEVEL.labels(p).set(STOCK[p])
        log.info("stock reposto", extra={"quantity_per_product": RESTOCK_QTY})


def handle(msg):
    if msg["type"] != "PAYMENT_APPROVED":
        return
    order_id, items = msg["order_id"], msg["data"]["items"]
    time.sleep(random.uniform(0.5, 2.0))  # simula o tempo de verificar e reservar o stock
    missing = []
    with LOCK:
        for it in items:
            if STOCK.get(it["product"], 0) < it["quantity"]:
                missing.append(it["product"])
        if not missing:  # reserva tudo ou nada
            for it in items:
                STOCK[it["product"]] -= it["quantity"]
                STOCK_LEVEL.labels(it["product"]).set(STOCK[it["product"]])
    if missing:
        log.warning("stock indisponível", extra={"order_id": order_id, "missing": missing})
        mq.publish("STOCK_UNAVAILABLE", order_id, {"missing": missing})
    else:
        log.info("stock reservado", extra={"order_id": order_id})
        mq.publish("STOCK_RESERVED", order_id, {})


if __name__ == "__main__":
    start_http_server(8000)  # /metrics
    threading.Thread(target=restock_loop, daemon=True).start()
    mq.consume("inventory.payment_approved", ["PAYMENT_APPROVED"], handle)
