export function fetchOrders(client) {
  return client.get("/v1/orders");
}

export const formatTotal = (cents) => `${(cents / 100).toFixed(2)} EUR`;
