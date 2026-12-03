import { fetchOrders, formatTotal } from "./api";

export function OrdersPage({ client, total }) {
  fetchOrders(client);
  return <section className="orders">{formatTotal(total)}</section>;
}
