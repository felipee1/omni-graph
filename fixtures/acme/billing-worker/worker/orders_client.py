import os

import requests


def fetch_order(order_id: str) -> dict:
    """Read the full order from the orders API when an invoice needs its lines."""
    base = os.environ["ORDERS_API_URL"]
    response = requests.get(f"{base}/v1/orders/{order_id}", timeout=5)
    response.raise_for_status()
    return response.json()
