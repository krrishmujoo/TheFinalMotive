import { useEffect, useState } from "react";

import LoginPage from "./components/LoginPage.jsx";
import ProductPage from "./components/ProductPage.jsx";
import ProductTable from "./components/ProductTable.jsx";
import TrendsPanel from "./components/TrendsPanel.jsx";
import { MESSAGES } from "./lib/api.js";
import { parseRoute } from "./lib/route.js";
import { checkKey, clearSession, loadSession, onKeyRejected, saveSession } from "./lib/session.js";

function currentRoute() {
  return parseRoute(typeof window === "undefined" ? "" : window.location.hash);
}

// The store owner's dashboard: a separate site from the store and the
// shopper page. Nothing loads until the owner has signed in with their
// store key (S3-03). #/ is the overview; #/products/<id> is one product's
// page (S4-01).
export default function App() {
  const [session, setSession] = useState(() => loadSession());
  const [checking, setChecking] = useState(() => loadSession() !== null);
  const [notice, setNotice] = useState(null);
  const [route, setRoute] = useState(currentRoute);

  useEffect(() => {
    const update = () => {
      setRoute(currentRoute());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);

  // A key that stops being accepted signs the owner out (S4-01).
  useEffect(
    () =>
      onKeyRejected(() => {
        clearSession();
        setSession(null);
        setNotice(MESSAGES.keyRejected);
      }),
    [],
  );

  // A saved session is checked again when the page loads.
  useEffect(() => {
    const saved = loadSession();
    if (!saved) return undefined;
    const controller = new AbortController();
    checkKey(saved.key, { signal: controller.signal })
      .then((store) => {
        saveSession(saved.key, store);
        setSession({ key: saved.key, store });
        setChecking(false);
      })
      .catch((err) => {
        if (err?.name === "AbortError") return;
        if (err?.status === 401) {
          clearSession();
          setSession(null);
          setNotice(MESSAGES.keyRejected);
        }
        setChecking(false);
      });
    return () => controller.abort();
  }, []);

  function signIn(key, store) {
    saveSession(key, store);
    setSession({ key, store });
    setNotice(null);
  }

  function signOut() {
    clearSession();
    setSession(null);
    setNotice(null);
  }

  return (
    <>
      <header className="header">
        <div className="header-inner">
          <span className="logo">Motive</span>
          <span className="muted">Store dashboard</span>
          {session && !checking && (
            <span className="session">
              <span>Store: {session.store}</span>
              <button type="button" onClick={signOut}>
                Sign out
              </button>
            </span>
          )}
        </div>
      </header>
      <main className="main">
        {checking && (
          <p className="state" role="status">
            Checking your store key…
          </p>
        )}
        {!checking && !session && <LoginPage onSignedIn={signIn} notice={notice} />}
        {!checking && session && route.page === "overview" && (
          <>
            <ProductTable storeKey={session.key} />
            <TrendsPanel storeKey={session.key} />
          </>
        )}
        {!checking && session && route.page === "product" && (
          <ProductPage key={route.itemid} itemid={route.itemid} storeKey={session.key} />
        )}
      </main>
    </>
  );
}
