// Loading, error and empty states shared by the dashboard panels.

export function Loading() {
  return (
    <p className="state" role="status">
      Loading…
    </p>
  );
}

export function LoadError({ error, onRetry }) {
  return (
    <div className="state state-error" role="alert">
      <p>{error?.message || "Motive couldn't load these numbers."}</p>
      <button type="button" onClick={onRetry}>
        Try again
      </button>
    </div>
  );
}

export function Empty({ children }) {
  return <p className="state">{children}</p>;
}
