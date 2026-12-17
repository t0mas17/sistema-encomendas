"""Ligação ao RabbitMQ: publicar e consumir eventos (exchange 'orders', tipo topic)."""
import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone

import pika

from common.metrics import EVENT_TIME, EVENTS_CONSUMED, EVENTS_PUBLISHED, SERVICE

EXCHANGE = "orders"
URL = os.getenv("RABBITMQ_URL", "amqp://guest:guest@rabbitmq:5672/")
log = logging.getLogger("mq")


def _connect(attempts=30):
    for i in range(attempts):
        try:
            return pika.BlockingConnection(pika.URLParameters(URL))
        except Exception:
            log.warning("RabbitMQ indisponível, a tentar novamente", extra={"attempt": i + 1})
            time.sleep(2)
    raise RuntimeError("Não foi possível ligar ao RabbitMQ")


def publish(event_type, order_id, data):
    msg = {
        "event_id": str(uuid.uuid4()),
        "type": event_type,
        "order_id": order_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": data,
    }
    conn = _connect(attempts=5)
    try:
        ch = conn.channel()
        ch.exchange_declare(EXCHANGE, "topic", durable=True)
        ch.basic_publish(
            EXCHANGE,
            event_type,  # routing key = tipo do evento
            json.dumps(msg),
            pika.BasicProperties(content_type="application/json", delivery_mode=2),
        )
    finally:
        conn.close()
    EVENTS_PUBLISHED.labels(SERVICE, event_type).inc()
    log.info("evento publicado", extra={"event_type": event_type, "order_id": order_id})


def consume(queue, event_types, handler):
    """Consome eventos para sempre (com reconexão). Bloqueia a thread."""
    while True:
        try:
            conn = _connect()
            ch = conn.channel()
            ch.exchange_declare(EXCHANGE, "topic", durable=True)
            ch.queue_declare(queue, durable=True)
            for key in event_types:
                ch.queue_bind(queue, EXCHANGE, key)
            ch.basic_qos(prefetch_count=10)

            def callback(channel, method, props, body):
                start = time.perf_counter()
                etype, result, order_id = "?", "ok", None
                try:
                    msg = json.loads(body)
                    etype, order_id = msg.get("type", "?"), msg.get("order_id")
                    log.info("evento recebido", extra={"event_type": etype, "order_id": order_id})
                    handler(msg)
                    channel.basic_ack(method.delivery_tag)
                except Exception:
                    result = "error"
                    log.exception("erro ao processar evento", extra={"event_type": etype, "order_id": order_id})
                    channel.basic_nack(method.delivery_tag, requeue=False)
                EVENTS_CONSUMED.labels(SERVICE, etype, result).inc()
                EVENT_TIME.labels(SERVICE, etype).observe(time.perf_counter() - start)

            ch.basic_consume(queue, callback)
            log.info("a consumir eventos", extra={"queue": queue, "events": list(event_types)})
            ch.start_consuming()
        except Exception:
            log.exception("ligação ao broker perdida, a reconectar")
            time.sleep(3)
