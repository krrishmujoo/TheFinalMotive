import { useState } from "react";

import { categoryBySlug, formatPrice, imageUrl, productById } from "../catalog.js";
import { ITEM_ATTRIBUTE, PLACEHOLDER_ID } from "../motive.js";
import NotFound from "./NotFound.jsx";

export default function ProductPage({ itemid, cart }) {
  const [added, setAdded] = useState(false);
  const product = productById(itemid);
  if (!product) return <NotFound />;

  const category = categoryBySlug(product.categorySlug);
  const inStock = product.stock > 0;

  const addToCart = () => {
    cart.add(product.itemid);
    setAdded(true);
  };

  // The placeholder is empty: the Motive snippet fills it. Its key makes a
  // new product page start with a fresh, empty placeholder.
  const placeholder = { id: PLACEHOLDER_ID, [ITEM_ATTRIBUTE]: product.itemid };

  return (
    <article className="product" data-product-id={product.itemid}>
      <p className="crumbs">
        <a href="#/">Home</a> / <a href={`#/c/${category.slug}`}>{category.name}</a>
      </p>
      <div className="product-main">
        <img className="product-image" src={imageUrl(product)} alt={product.name} />
        <div className="product-info">
          <h1>{product.name}</h1>
          <p className="product-price">{formatPrice(product.price)}</p>
          <p className={inStock ? "stock" : "stock out"}>
            {inStock ? `In stock (${product.stock} left)` : "Out of stock"}
          </p>
          <button className="primary" onClick={addToCart} disabled={!inStock}>
            Add to cart
          </button>
          {added && (
            <p className="added">
              Added. <a href="#/cart">View cart</a>
            </p>
          )}
          <p className="sku">Product ID: {product.itemid}</p>
        </div>
      </div>

      <div key={product.itemid} {...placeholder}></div>
    </article>
  );
}
