// The store's own catalog, exported from data/mock by
// `python -m scripts.export_store_catalog`.
import catalog from "./data/catalog.json";

export const categories = catalog.categories;
export const products = catalog.products;
export const shoppers = catalog.shoppers;

const byId = new Map(products.map((p) => [p.itemid, p]));

export function productById(itemid) {
  return byId.get(Number(itemid)) || null;
}

export function productsIn(slug) {
  return products.filter((p) => p.categorySlug === slug);
}

export function categoryBySlug(slug) {
  return categories.find((c) => c.slug === slug) || null;
}

export function imageUrl(product) {
  return `${import.meta.env.BASE_URL}${product.image}`;
}

export function formatPrice(value) {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(value);
}
