import { useEffect, useState } from "react";

import { categories } from "./catalog.js";
import { useCart } from "./cart.js";
import { applyShopperId, loadAccount, saveAccount } from "./shopper.js";
import AccountPage from "./pages/AccountPage.jsx";
import CartPage from "./pages/CartPage.jsx";
import CategoryPage from "./pages/CategoryPage.jsx";
import CheckoutPage from "./pages/CheckoutPage.jsx";
import HomePage from "./pages/HomePage.jsx";
import NotFound from "./pages/NotFound.jsx";
import ProductPage from "./pages/ProductPage.jsx";

// Hash routes: #/  #/c/<category>  #/p/<itemid>  #/cart  #/checkout  #/account
function useRoute() {
  const read = () => window.location.hash.replace(/^#/, "") || "/";
  const [path, setPath] = useState(read);
  useEffect(() => {
    const onChange = () => {
      setPath(read());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return path.split("/").filter(Boolean);
}

export default function App() {
  const route = useRoute();
  const cart = useCart();
  const [account, setAccount] = useState(loadAccount);

  useEffect(() => {
    saveAccount(account);
    applyShopperId(account);
  }, [account]);

  let page;
  const [section, id] = route;
  if (!section) page = <HomePage />;
  else if (section === "c") page = <CategoryPage slug={id} />;
  else if (section === "p") page = <ProductPage itemid={Number(id)} cart={cart} />;
  else if (section === "cart") page = <CartPage cart={cart} />;
  else if (section === "checkout") page = <CheckoutPage cart={cart} account={account} />;
  else if (section === "account") page = <AccountPage account={account} onChange={setAccount} />;
  else page = <NotFound />;

  return (
    <div className="shell">
      <header className="header">
        <div className="header-inner">
          <a className="brand" href="#/">Hearth &amp; Field</a>
          <nav className="actions">
            <a href="#/account">{account ? account.displayName : "Sign in"}</a>
            <a href="#/cart" className="cart-link">
              Cart{cart.count > 0 && <span className="badge">{cart.count}</span>}
            </a>
          </nav>
        </div>
        <nav className="categories" aria-label="Categories">
          {categories.map((c) => (
            <a key={c.slug} href={`#/c/${c.slug}`}
               className={route[0] === "c" && route[1] === c.slug ? "active" : ""}>
              {c.name}
            </a>
          ))}
        </nav>
      </header>
      <main className="main">{page}</main>
      <footer className="footer">
        A mock store for the Motive demo. Products, prices and stock are made up.
      </footer>
    </div>
  );
}
