import { placeOrder } from "./orders";
import type { Cart } from "./types";

export class CheckoutError extends Error {}

export async function submitCheckout(cart: Cart): Promise<string> {
  if (cart.lines.length === 0) {
    throw new CheckoutError("Your cart is empty");
  }
  return placeOrder(cart);
}
