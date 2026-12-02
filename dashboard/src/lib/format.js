// How the dashboard shows numbers (S3-03b). Missing data is "—", never 0.

const counts = new Intl.NumberFormat("en-US");

export const MISSING = "—";

export function formatCount(value) {
  return value === null || value === undefined ? MISSING : counts.format(value);
}

export function formatRate(value) {
  if (value === null || value === undefined || Number.isNaN(value)) return MISSING;
  return `${(value * 100).toFixed(1)}%`;
}

function signed(text, value) {
  return value > 0 ? `+${text}` : value < 0 ? `−${text.replace("-", "")}` : text;
}

// Week-over-week change: "+12 (+40.0%)", "−5 (−20.0%)", or "+3 (new)" when
// the product had nothing the previous week.
export function formatChange(change, pctChange) {
  const count = signed(counts.format(Math.abs(change)), change);
  if (pctChange === null || pctChange === undefined) return `${count} (new)`;
  const pct = signed(`${Math.abs(pctChange * 100).toFixed(1)}%`, pctChange);
  return `${count} (${pct})`;
}
