import { ordersClient } from "./api/ordersClient";
import { formatMoney } from "./money";
import type { Cart, Order } from "./types";

export function renderOrderTotal(order: Order): string {
  return `Total: ${formatMoney(order.total, order.currency)}`;
}

export function renderOrderSummary(order: Order): string {
  const items = order.lines.map((l) => `${l.quantity} x ${l.sku}`).join(", ");
  return `Order ${order.order_id} (${order.status}): ${items}. ${renderOrderTotal(order)}`;
}

export async function placeOrder(cart: Cart): Promise<string> {
  const order = await ordersClient.create(cart);
  return renderOrderSummary(order);
}

export async function showOrder(orderId: string): Promise<string> {
  const order = await ordersClient.get(orderId);
  return renderOrderSummary(order);
}

export async function cancelOrder(orderId: string): Promise<string> {
  const order = await ordersClient.cancel(orderId);
  return renderOrderSummary(order);
}
