# Sistema Distribuído de Encomendas

Mini-projeto com 4 serviços (Order API, Pagamentos, Inventário, Estado de Encomendas) que comunicam por REST e RabbitMQ, com observabilidade (Prometheus, Loki, Grafana).

## Executar
    python scripts/gerar_dashboard.py
    docker compose up --build

- Swagger: http://localhost:8000/docs
- Grafana: http://localhost:3000 (admin / admin)
- RabbitMQ: http://localhost:15672 (guest / guest)
