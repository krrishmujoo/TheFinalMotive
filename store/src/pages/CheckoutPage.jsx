import { useState } from "react";

import { formatPrice, productById } from "../catalog.js";

// A mock checkout: nothing is charged and the form stays in the browser.
export default function CheckoutPage({ cart, account }) {
  const [order, setOrder] = useState(null);

  if (order) {
    return (
      <section className="narrow">
        <h1>Thank you!</h1>
        <p>Order {order.number} is confirmed ({order.items} items).</p>
        <a href="#/">Continue shopping</a>
      </section>
    );
  }

  if (cart.lines.length === 0) {
    return (
      <section className="narrow">
        <h1>Checkout</h1>
        <p>Your cart is empty. <a href="#/">Keep shopping</a></p>
      </section>
    );
  }

  const placeOrder = (event) => {
    event.preventDefault();
    const lines = cart.checkout();
    setOrder({
      number: `HF-${Date.now().toString().slice(-6)}`,
      items: lines.reduce((sum, line) => sum + line.quantity, 0),
    });
  };

  return (
    <section className="narrow">
      <h1>Checkout</h1>
      <ul className="order-lines">
        {cart.lines.map((line) => {
          const product = productById(line.itemid);
          return (
            <li key={line.itemid}>
              <span>{product.name} × {line.quantity}</span>
              <span>{formatPrice(product.price * line.quantity)}</span>
            </li>
          );
        })}
      </ul>
      <div className="summary">
        <span>Total</span>
        <strong>{formatPrice(cart.total)}</strong>
      </div>

      <form className="checkout-form" onSubmit={placeOrder}>
        <label>
          Name
          <input required defaultValue={account ? account.displayName : ""} />
        </label>
        <label>
          Address
          <input required placeholder="123 Example Street" />
        </label>
        <p className="muted">This is a demo store: no payment is taken.</p>
        <button className="primary" type="submit">Place order</button>
      </form>
    </section>
  );
}
