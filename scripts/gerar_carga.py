"""Cria N encomendas aleatórias para encher os dashboards.  Uso: python scripts/gerar_carga.py 30"""
import json
import random
import sys
import urllib.request

N = int(sys.argv[1]) if len(sys.argv) > 1 else 20
URL = "http://localhost:8000/orders"
PRODUCTS = {"pizza": 8.5, "hamburguer": 7.0, "salada": 5.5, "sumo": 2.0, "sobremesa": 4.0}

for _ in range(N):
    items = [{"product": p, "quantity": random.randint(1, 3), "unit_price": PRODUCTS[p]}
             for p in random.sample(list(PRODUCTS), random.randint(1, 3))]
    if random.random() < 0.1:
        items[0]["quantity"] = 200  # encomenda enorme -> pagamento rejeitado
    body = json.dumps({"customer": f"cliente-{random.randint(1, 10)}", "items": items}).encode()
    req = urllib.request.Request(URL, body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        print(r.status, json.loads(r.read())["id"])
