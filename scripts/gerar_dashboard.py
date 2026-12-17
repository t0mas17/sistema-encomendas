import json

P = {"type": "prometheus", "uid": "prometheus"}
L = {"type": "loki", "uid": "loki"}

# stock: escala de 0 a 200; vermelho abaixo de 20, amarelo entre 20 e 50, verde acima de 50
STOCK_FIELD = {
    "min": 0, "max": 200,
    "color": {"mode": "thresholds"},
    "thresholds": {"mode": "absolute", "steps": [
        {"color": "red", "value": None},
        {"color": "yellow", "value": 20},
        {"color": "green", "value": 50},
    ]},
}


def panel(i, title, kind, exprs, x, y, w, h, ds=P, unit=None, extra=None):
    defaults = {"unit": unit} if unit else {}
    if extra:
        defaults.update(extra)
    return {
        "id": i, "title": title, "type": kind, "datasource": ds,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [{"refId": chr(65 + n), "expr": e, "legendFormat": lg, "datasource": ds}
                    for n, (e, lg) in enumerate(exprs)],
        "fieldConfig": {"defaults": defaults, "overrides": []},
        "options": {},
    }


panels = [
    panel(1, "Encomendas criadas (total)", "stat", [("sum(orders_created_total)", "")], 0, 0, 6, 5),
    panel(2, "Encomendas por estado", "bargauge", [("orders_by_state", "{{state}}")], 6, 0, 18, 5),
    panel(3, "Pedidos HTTP/s (order-api)", "timeseries",
          [('sum(rate(http_requests_total{service="order-api"}[1m])) by (method, path, status)',
            "{{method}} {{path}} {{status}}")], 0, 5, 12, 8, unit="reqps"),
    panel(4, "Latência p95 (order-api)", "timeseries",
          [('histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{service="order-api"}[1m])) by (le, path))',
            "{{path}}")], 12, 5, 12, 8, unit="s"),
    panel(5, "Eventos publicados/s", "timeseries",
          [("sum(rate(events_published_total[1m])) by (event_type)", "{{event_type}}")], 0, 13, 12, 8),
    panel(6, "Tempo de processamento de eventos (p95)", "timeseries",
          [("histogram_quantile(0.95, sum(rate(event_processing_seconds_bucket[1m])) by (le, service, event_type))",
            "{{service}} {{event_type}}")], 12, 13, 12, 8, unit="s"),
    panel(7, "Stock por produto", "bargauge", [("stock_level", "{{product}}")], 0, 21, 12, 8,
          extra=STOCK_FIELD),
    panel(8, "Mensagens na fila (RabbitMQ)", "timeseries",
          [("sum(rabbitmq_queue_messages_ready) by (queue)", "{{queue}}")], 12, 21, 12, 8),
    panel(9, "Logs de todos os serviços", "logs",
          [('{service=~"order-api|payment-service|inventory-service|order-state-service"}', "")],
          0, 29, 24, 12, ds=L),
]

dash = {"uid": "encomendas", "title": "Sistema de Encomendas", "schemaVersion": 39, "version": 1,
        "refresh": "5s", "time": {"from": "now-15m", "to": "now"}, "panels": panels}

json.dump(dash, open("observability/grafana/dashboards/encomendas.json", "w"), indent=2)
print("dashboard criado")
