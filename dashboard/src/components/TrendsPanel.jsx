import { useState } from "react";

import { formatChange, formatCount } from "../lib/format.js";
import { trendsUrl } from "../lib/query.js";
import { productHref } from "../lib/route.js";
import useAnalytics from "./useAnalytics.js";
import { Empty, LoadError, Loading } from "./LoadState.jsx";

const METRIC_LABELS = { views: "Views", addtocarts: "Add-to-carts", purchases: "Purchases" };

export function emptyTrends(direction) {
  return `No products are ${direction} this week.`;
}

export default function TrendsPanel({ storeKey = null }) {
  const [direction, setDirection] = useState("rising");
  const [metric, setMetric] = useState("views");
  const { status, data, error, retry } = useAnalytics(trendsUrl({ direction, metric, n: 10 }), storeKey);
  const products = data?.products ?? [];

  return (
    <section className="panel" aria-labelledby="trends-title">
      <div className="panel-head">
        <h2 id="trends-title">Rising and falling</h2>
        <p className="muted">
          This week compared with the week before{data?.as_of ? `, up to ${data.as_of.slice(0, 10)}` : ""}.
        </p>
      </div>

      <div className="controls">
        <div className="toggle" role="group" aria-label="Direction">
          {["rising", "falling"].map((d) => (
            <button key={d} type="button" aria-pressed={direction === d} onClick={() => setDirection(d)}>
              {d === "rising" ? "Rising" : "Falling"}
            </button>
          ))}
        </div>
        <label>
          Metric
          <select value={metric} onChange={(e) => setMetric(e.target.value)}>
            {Object.entries(METRIC_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>

      {status === "loading" && <Loading />}
      {status === "error" && <LoadError error={error} onRetry={retry} />}
      {status === "ready" && products.length === 0 && <Empty>{emptyTrends(direction)}</Empty>}

      {status !== "error" && products.length > 0 && (
        <table>
          <thead>
            <tr>
              <th scope="col">Product</th>
              <th scope="col" className="num">This week</th>
              <th scope="col" className="num">Previous week</th>
              <th scope="col" className="num">Change</th>
            </tr>
          </thead>
          <tbody>
            {products.map((p) => (
              <tr key={p.itemid}>
                <th scope="row">
                  <a href={productHref(p.itemid)}>Item {p.itemid}</a>
                </th>
                <td className="num">{formatCount(p.current)}</td>
                <td className="num">{formatCount(p.previous)}</td>
                <td className={`num ${p.change < 0 ? "down" : "up"}`}>{formatChange(p.change, p.pct_change)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
