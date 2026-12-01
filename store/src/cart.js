import { useCallback, useEffect, useState } from "react";

import { productById } from "./catalog.js";
import { trackAddToCart, trackPurchase } from "./motive.js";

const CART_KEY = "mockstore.cart";

function loadCart() {
  try {
    const saved = JSON.parse(localStorage.getItem(CART_KEY));
    return Array.isArray(saved) ? saved.filter((line) => productById(line.itemid)) : [];
  } catch {
    return [];
  }
}

// Cart lines: [{ itemid, quantity }], kept in localStorage.
export function useCart() {
  const [lines, setLines] = useState(loadCart);

  useEffect(() => {
    localStorage.setItem(CART_KEY, JSON.stringify(lines));
  }, [lines]);

  const add = useCallback((itemid) => {
    setLines((current) => {
      const existing = current.find((line) => line.itemid === itemid);
      if (existing) {
        return current.map((line) =>
          line.itemid === itemid ? { ...line, quantity: line.quantity + 1 } : line,
        );
      }
      return [...current, { itemid, quantity: 1 }];
    });
    trackAddToCart(itemid);
  }, []);

  const setQuantity = useCallback((itemid, quantity) => {
    setLines((current) =>
      quantity <= 0
        ? current.filter((line) => line.itemid !== itemid)
        : current.map((line) => (line.itemid === itemid ? { ...line, quantity } : line)),
    );
  }, []);

  // Each purchased product is one purchase event, as in the store's data.
  const checkout = useCallback(() => {
    const order = lines.map((line) => ({ ...line }));
    order.forEach((line) => trackPurchase(line.itemid));
    setLines([]);
    return order;
  }, [lines]);

  const count = lines.reduce((sum, line) => sum + line.quantity, 0);
  const total = lines.reduce(
    (sum, line) => sum + line.quantity * productById(line.itemid).price,
    0,
  );

  return { lines, count, total, add, setQuantity, checkout };
}
