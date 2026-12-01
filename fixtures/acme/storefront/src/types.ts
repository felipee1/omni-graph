export interface CartLine {
  sku: string;
  quantity: number;
  unitPrice: string;
}

export interface Cart {
  customerId: string;
  currency: string;
  lines: CartLine[];
}

export interface Order {
  order_id: string;
  customer_id: string;
  total: number;
  currency: string;
  status: "created" | "paid" | "cancelled";
  lines: { sku: string; quantity: number; unit_price: string }[];
}
