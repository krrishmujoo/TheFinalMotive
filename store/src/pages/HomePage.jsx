import { categories, productsIn } from "../catalog.js";
import ProductCard from "./ProductCard.jsx";

export default function HomePage() {
  return (
    <>
      <section className="hero">
        <h1>Everyday goods for home, garden and the road</h1>
        <p>Browse twelve departments of carefully chosen essentials.</p>
      </section>

      {categories.map((category) => (
        <section key={category.slug} className="shelf">
          <div className="shelf-head">
            <h2>{category.name}</h2>
            <a href={`#/c/${category.slug}`}>See all</a>
          </div>
          <div className="grid">
            {productsIn(category.slug).slice(0, 4).map((p) => (
              <ProductCard key={p.itemid} product={p} />
            ))}
          </div>
        </section>
      ))}
    </>
  );
}
