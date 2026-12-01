import { formatPrice, imageUrl } from "../catalog.js";

export default function ProductCard({ product }) {
  return (
    <a className="card" href={`#/p/${product.itemid}`}>
      <img src={imageUrl(product)} alt={product.name} loading="lazy" />
      <div className="card-body">
        <span className="card-name">{product.name}</span>
        <span className="card-price">{formatPrice(product.price)}</span>
        {product.stock === 0 && <span className="muted">Out of stock</span>}
      </div>
    </a>
  );
}
