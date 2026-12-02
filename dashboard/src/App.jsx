import { useEffect, useState } from "react";

import LoginPage from "./components/LoginPage.jsx";
import ProductTable from "./components/ProductTable.jsx";
import TrendsPanel from "./components/TrendsPanel.jsx";
import { checkKey, clearSession, loadSession, saveSession } from "./lib/session.js";

// The store owner's dashboard: a separate site from the store and the
// shopper page. Nothing loads until the owner has signed in with their
// store key (S3-03).
export default function App() {
  const [session, setSession] = useState(() => loadSession());
  const [checking, setChecking] = useState(() => loadSession() !== null);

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
        }
        setChecking(false);
      });
    return () => controller.abort();
  }, []);

  function signIn(key, store) {
    saveSession(key, store);
    setSession({ key, store });
  }

  function signOut() {
    clearSession();
    setSession(null);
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
        {!checking && !session && <LoginPage onSignedIn={signIn} />}
        {!checking && session && (
          <>
            <ProductTable storeKey={session.key} />
            <TrendsPanel storeKey={session.key} />
          </>
        )}
      </main>
    </>
  );
}
