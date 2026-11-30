// Day helpers. Dive times are the computer's wall clock with no zone (schema.sql), so days
// are handled as plain YYYY-MM-DD strings; arithmetic runs in UTC to dodge DST.

const DAY_RE = /^(\d{4})-(\d{2})-(\d{2})/;
const DAY_MS = 86_400_000;
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const pad = (n) => String(n).padStart(2, "0");

export function isoDate(date) {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function dayOf(startLocal) {
  const m = typeof startLocal === "string" ? DAY_RE.exec(startLocal) : null;
  return m ? `${m[1]}-${m[2]}-${m[3]}` : null;
}

const toUtc = (day) => {
  const [y, m, d] = day.split("-").map(Number);
  return Date.UTC(y, m - 1, d);
};
const fromUtc = (ms) => {
  const d = new Date(ms);
  return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
};

export function addDays(day, n) {
  return fromUtc(toUtc(day) + n * DAY_MS);
}

export function daysBetween(a, b) {
  return Math.round((toUtc(b) - toUtc(a)) / DAY_MS);
}

export function clampDay(day, min, max) {
  if (day < min) return min;
  if (day > max) return max;
  return day;
}

export function formatDay(day) {
  if (!dayOf(day)) return "—";
  const d = new Date(toUtc(dayOf(day)));
  return `${WEEKDAYS[d.getUTCDay()]} ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
}

export function formatTime(startLocal) {
  const m = /T(\d{2}):(\d{2})/.exec(startLocal ?? "");
  return m ? `${m[1]}:${m[2]}` : "";
}

// [{day, dives}] in input order (the inbox arrives oldest first).
export function groupByDay(dives) {
  const groups = [];
  for (const dive of dives) {
    const day = dayOf(dive.start_local);
    const last = groups[groups.length - 1];
    if (last && last.day === day) last.dives.push(dive);
    else groups.push({ day, dives: [dive] });
  }
  return groups;
}

export function relativeAge(timestamp, nowMs = Date.now()) {
  const t = Date.parse(timestamp);
  if (Number.isNaN(t)) return "";
  const s = Math.max(0, (nowMs - t) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}
