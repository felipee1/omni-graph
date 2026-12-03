export function fetchOrders(client) {
  return client.get("/v1/orders");
}

export const formatTotal = (cents) => `${(cents / 100).toFixed(2)} EUR`;

const API_URL = process.env.ORDERS_URL;

export async function refund(id, amountCents) {
  return fetch(`${API_URL}/v1/refunds/${id}`, { method: "POST", body: JSON.stringify({ amount_cents: amountCents }) });
}

export async function loyalty(customer) {
  return fetch(`${API_URL}/v1/loyalty/${customer}`);
}
