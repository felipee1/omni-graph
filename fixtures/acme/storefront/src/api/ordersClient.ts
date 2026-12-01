import { API_BASE } from "../config";
import type { Cart, Order } from "../types";

async function send<T>(method: string, url: string, body?: unknown): Promise<T> {
  const response = await fetch(url, {
    method,
    headers: { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(`${method} ${url} failed with ${response.status}`);
  }
  return (await response.json()) as T;
}

export const ordersClient = {
  create(cart: Cart): Promise<Order> {
    const lines = cart.lines.map((l) => ({ sku: l.sku, quantity: l.quantity, unit_price: l.unitPrice }));
    return send<Order>("POST", `${API_BASE}/v1/orders`, { customer_id: cart.customerId, currency: cart.currency, lines });
  },

  get(orderId: string): Promise<Order> {
    return send<Order>("GET", `${API_BASE}/v1/orders/${orderId}`);
  },

  cancel(orderId: string): Promise<Order> {
    return send<Order>("POST", `${API_BASE}/v1/orders/${orderId}/cancel`);
  },
};
