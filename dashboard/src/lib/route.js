// Dashboard pages by URL hash (S4-01): the overview at #/ and one page per
// product at #/products/<itemid>. No router dependency.

const PRODUCT = /^#\/products\/([1-9]\d*)\/?$/;

export function parseRoute(hash) {
  const match = PRODUCT.exec(typeof hash === "string" ? hash : "");
  if (match) {
    const itemid = Number(match[1]);
    if (Number.isSafeInteger(itemid)) return { page: "product", itemid };
  }
  return { page: "overview" };
}

export function productHref(itemid) {
  return `#/products/${itemid}`;
}

export const OVERVIEW_HREF = "#/";
