import { shoppers } from "../catalog.js";

// Demo sign-in: pick one of the store's shopper accounts. Their ID is a
// Retailrocket visitor ID the recommendation pipeline trains on.
export default function AccountPage({ account, onChange }) {
  return (
    <section className="narrow">
      <h1>Account</h1>
      {account ? (
        <>
          <p>Signed in as <strong>{account.displayName}</strong> (shopper {account.visitorid}).</p>
          <button className="primary" onClick={() => onChange(null)}>Sign out</button>
        </>
      ) : (
        <>
          <p>You're browsing as a guest. Sign in as a demo shopper:</p>
          <ul className="accounts">
            {shoppers.map((s) => (
              <li key={s.visitorid}>
                <button onClick={() => onChange(s)}>
                  {s.displayName}
                  <span className="muted"> shopper {s.visitorid}</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
