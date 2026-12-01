import { describe, expect, it } from "vitest";
import { renderOrderTotal } from "../src/orders";

describe("renderOrderTotal", () => {
  it("shows cents as major units", () => {
    const order = { order_id: "ord_1", customer_id: "c1", total: 1250, currency: "EUR", status: "created" as const, lines: [] };
    expect(renderOrderTotal(order)).toBe("Total: 12.50 EUR");
  });
});
