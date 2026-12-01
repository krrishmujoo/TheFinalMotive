import { useState } from "react";

import { categoryBySlug, productsIn } from "../catalog.js";
import NotFound from "./NotFound.jsx";
import ProductCard from "./ProductCard.jsx";

const SORTS = {
  featured: () => 0,
  "price-asc": (a, b) => a.price - b.price,
  "price-desc": (a, b) => b.price - a.price,
  name: (a, b) => a.name.localeCompare(b.name),
};

export default function CategoryPage({ slug }) {
  const [sort, setSort] = useState("featured");
  const category = categoryBySlug(slug);
  if (!category) return <NotFound />;

  const items = [...productsIn(slug)].sort(SORTS[sort]);

  return (
    <section>
      <div className="page-head">
        <h1>{category.name}</h1>
        <label className="sort">
          Sort by{" "}
          <select value={sort} onChange={(e) => setSort(e.target.value)}>
            <option value="featured">Featured</option>
            <option value="price-asc">Price: low to high</option>
            <option value="price-desc">Price: high to low</option>
            <option value="name">Name</option>
          </select>
        </label>
      </div>
      <p className="muted">{items.length} products</p>
      <div className="grid">
        {items.map((p) => <ProductCard key={p.itemid} product={p} />)}
      </div>
    </section>
  );
}
