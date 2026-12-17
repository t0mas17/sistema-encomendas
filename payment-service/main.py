"""Serviço de Pagamentos - consome ORDER_CREATED, publica PAYMENT_APPROVED/REJECTED."""
import logging
import os
import random
import time

from prometheus_client import start_http_server

from common import mq
from common.logs import setup_logging

setup_logging()
log = logging.getLogger("payment-service")

REJECT_RATE = float(os.getenv("REJECT_RATE", "0.15"))   # probabilidade de rejeição aleatória
MAX_AMOUNT = float(os.getenv("MAX_AMOUNT", "1000"))     # acima disto é sempre rejeitado


def handle(msg):
    if msg["type"] != "ORDER_CREATED":
        return
    order_id, data = msg["order_id"], msg["data"]
    time.sleep(random.uniform(0.2, 1.5))  # simula o processamento do pagamento
    if data["total"] > MAX_AMOUNT:
        reason = "valor acima do limite"
    elif random.random() < REJECT_RATE:
        reason = "cartão recusado"
    else:
        log.info("pagamento aprovado", extra={"order_id": order_id, "total": data["total"]})
        mq.publish("PAYMENT_APPROVED", order_id, {"total": data["total"], "items": data["items"]})
        return
    log.warning("pagamento rejeitado", extra={"order_id": order_id, "reason": reason})
    mq.publish("PAYMENT_REJECTED", order_id, {"reason": reason})


if __name__ == "__main__":
    start_http_server(8000)  # /metrics
    mq.consume("payment.order_created", ["ORDER_CREATED"], handle)
