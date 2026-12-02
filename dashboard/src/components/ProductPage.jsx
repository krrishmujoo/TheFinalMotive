import { useEffect, useState } from "react";

import { formatCount, formatRate } from "../lib/format.js";
import {
  EMPTY,
  formatAverage,
  funnelSteps,
  funnelUrl,
  isFunnel,
  isRatings,
  isTrend,
  notFoundMessage,
  ratingTrendUrl,
  ratingsUrl,
  trendIsEmpty,
  trendRows,
} from "../lib/productApi.js";
import { OVERVIEW_HREF } from "../lib/route.js";
import { Empty, LoadError, Loading } from "./LoadState.jsx";
import useAnalytics from "./useAnalytics.js";

function BackLink() {
  return (
    <a className="back-link" href={OVERVIEW_HREF}>
      ← Back to all products
    </a>
  );
}

// A 404 means the product isn't in this store: the section tells the page,
// which shows one "not found" message instead of the sections. Other errors
// can be retried.
function SectionError({ error, onRetry, onNotFound }) {
  const notFound = error?.status === 404;
  useEffect(() => {
    if (notFound) onNotFound();
  }, [notFound, onNotFound]);
  if (notFound) return null;
  return <LoadError error={error} onRetry={onRetry} />;
}

function FunnelSection({ itemid, storeKey, onNotFound }) {
  const { status, data, error, retry } = useAnalytics(funnelUrl(itemid), storeKey, isFunnel);
  return (
    <section className="panel" aria-labelledby="funnel-title">
      <h2 id="funnel-title">Funnel</h2>
      {status === "loading" && <Loading />}
      {status === "error" && <SectionError error={error} onRetry={retry} onNotFound={onNotFound} />}
      {status === "ready" && data.views === 0 && <Empty>{EMPTY.funnel}</Empty>}
      {status === "ready" && data.views > 0 && (
        <div className="funnel">
          {funnelSteps(data).map((step, index) => (
            <div key={step.key}>
              {index === 1 && <p className="funnel-rate">View → cart {formatRate(data.view_to_cart_rate)}</p>}
              {index === 2 && <p className="funnel-rate">Cart → purchase {formatRate(data.cart_to_purchase_rate)}</p>}
              <div className="funnel-step">
                <span className="funnel-label">{step.label}</span>
                <span className="funnel-bar">
                  <span className="funnel-fill" style={{ width: `${(step.share * 100).toFixed(1)}%` }} />
                </span>
                <span className="num">{formatCount(step.count)}</span>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

function RatingsSection({ itemid, storeKey, onNotFound }) {
  const { status, data, error, retry } = useAnalytics(ratingsUrl(itemid), storeKey, isRatings);
  return (
    <section className="panel" aria-labelledby="ratings-title">
      <h2 id="ratings-title">Ratings</h2>
      {status === "loading" && <Loading />}
      {status === "error" && <SectionError error={error} onRetry={retry} onNotFound={onNotFound} />}
      {status === "ready" && data.rating_count === 0 && <Empty>{EMPTY.ratings}</Empty>}
      {status === "ready" && data.rating_count > 0 && (
        <dl className="stats">
          <div>
            <dt>Average rating</dt>
            <dd>{formatAverage(data.average_rating)}</dd>
          </div>
          <div>
            <dt>Ratings</dt>
            <dd>{formatCount(data.rating_count)}</dd>
          </div>
          <div>
            <dt>Reviews</dt>
            <dd>{formatCount(data.review_count)}</dd>
          </div>
        </dl>
      )}
    </section>
  );
}

function TrendSection({ itemid, storeKey, onNotFound }) {
  const { status, data, error, retry } = useAnalytics(ratingTrendUrl(itemid), storeKey, isTrend);
  return (
    <section className="panel" aria-labelledby="trend-title">
      <h2 id="trend-title">Rating trend</h2>
      <p className="muted">Ratings per week over the last 12 weeks.</p>
      {status === "loading" && <Loading />}
      {status === "error" && <SectionError error={error} onRetry={retry} onNotFound={onNotFound} />}
      {status === "ready" && trendIsEmpty(data.periods) && <Empty>{EMPTY.trend}</Empty>}
      {status === "ready" && !trendIsEmpty(data.periods) && (
        <table>
          <thead>
            <tr>
              <th scope="col">Week starting</th>
              <th scope="col" className="num">Ratings</th>
              <th scope="col" className="num">Average</th>
            </tr>
          </thead>
          <tbody>
            {trendRows(data.periods).map((row) => (
              <tr key={row.week}>
                <th scope="row">{row.week}</th>
                <td className="num">{formatCount(row.count)}</td>
                <td className="num">{row.average}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

// One product's page (S4-01): funnel, ratings and rating trend.
export default function ProductPage({ itemid, storeKey }) {
  const [notFound, setNotFound] = useState(false);
  const [markNotFound] = useState(() => () => setNotFound(true));

  if (notFound) {
    return (
      <div className="page-head">
        <h1>Item {itemid}</h1>
        <div className="state state-error" role="alert">
          <p>{notFoundMessage(itemid)}</p>
          <BackLink />
        </div>
      </div>
    );
  }

  return (
    <>
      <div className="page-head">
        <BackLink />
        <h1>Item {itemid}</h1>
      </div>
      <div className="product-grid">
        <FunnelSection itemid={itemid} storeKey={storeKey} onNotFound={markNotFound} />
        <RatingsSection itemid={itemid} storeKey={storeKey} onNotFound={markNotFound} />
      </div>
      <TrendSection itemid={itemid} storeKey={storeKey} onNotFound={markNotFound} />
    </>
  );
}
