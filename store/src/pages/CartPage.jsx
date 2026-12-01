import { formatPrice, imageUrl, productById } from "../catalog.js";

export default function CartPage({ cart }) {
  if (cart.lines.length === 0) {
    return (
      <section className="narrow">
        <h1>Your cart</h1>
        <p>Your cart is empty. <a href="#/">Keep shopping</a></p>
      </section>
    );
  }

  return (
    <section className="narrow">
      <h1>Your cart</h1>
      <ul className="lines">
        {cart.lines.map((line) => {
          const product = productById(line.itemid);
          return (
            <li key={line.itemid} className="line">
              <img src={imageUrl(product)} alt="" />
              <a href={`#/p/${product.itemid}`} className="line-name">{product.name}</a>
              <label className="qty">
                Qty{" "}
                <input
                  type="number"
                  min="0"
                  max={product.stock}
                  value={line.quantity}
                  onChange={(e) => cart.setQuantity(line.itemid, Number(e.target.value))}
                />
              </label>
              <span className="line-total">{formatPrice(product.price * line.quantity)}</span>
              <button className="link" onClick={() => cart.setQuantity(line.itemid, 0)}>
                Remove
              </button>
            </li>
          );
        })}
      </ul>
      <div className="summary">
        <span>Subtotal</span>
        <strong>{formatPrice(cart.total)}</strong>
      </div>
      <a className="primary button" href="#/checkout">Check out</a>
    </section>
  );
}
