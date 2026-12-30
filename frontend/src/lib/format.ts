const ZONE = "Asia/Kolkata";
const LOCALE = "en-IN";

const rupee = new Intl.NumberFormat(LOCALE, { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const rupeeExact = new Intl.NumberFormat(LOCALE, { style: "currency", currency: "INR", minimumFractionDigits: 2 });
const number = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 2 });

/** Paise to rupees, grouped the Indian way. Paise are shown only when there are some. */
export function money(paise: number | null | undefined): string {
  if (paise === null || paise === undefined) return "–";
  return (paise % 100 === 0 ? rupee : rupeeExact).format(paise / 100);
}

/** Short form for tiles and axes: ₹4.2 L, ₹1.1 Cr. */
export function moneyShort(paise: number): string {
  const value = Math.abs(paise) / 100;
  const sign = paise < 0 ? "-" : "";
  if (value >= 1e7) return `${sign}₹${trim(value / 1e7)} Cr`;
  if (value >= 1e5) return `${sign}₹${trim(value / 1e5)} L`;
  if (value >= 1e4) return `${sign}₹${trim(value / 1e3)}K`;
  return `${sign}${rupee.format(value)}`;
}

const trim = (value: number) => value.toFixed(value >= 100 ? 0 : value >= 10 ? 1 : 2).replace(/\.?0+$/, "");

/** "1,250.50" typed by a person to 125050 paise. Null when it isn't an amount. */
export function toPaise(text: string): number | null {
  const clean = text.replace(/[₹,\s]/g, "");
  if (!/^\d+(\.\d{0,2})?$/.test(clean)) return null;
  const [whole, part = ""] = clean.split(".");
  return Number(whole) * 100 + Number(part.padEnd(2, "0"));
}

export const count = (value: number | null | undefined) => (value === null || value === undefined ? "–" : number.format(value));
export const percent = (value: number | null | undefined) => (value === null || value === undefined ? "–" : `${number.format(value)}%`);

/** A plain date has no time zone, so it is read as noon to stop it slipping a day. */
function parse(value: string | Date): Date {
  if (value instanceof Date) return value;
  return new Date(value.length === 10 ? `${value}T12:00:00+05:30` : value);
}

const formatter = (options: Intl.DateTimeFormatOptions) => {
  const format = new Intl.DateTimeFormat(LOCALE, { timeZone: ZONE, ...options });
  return (value: string | Date | null | undefined) => (value ? format.format(parse(value)) : "–");
};

export const date = formatter({ day: "numeric", month: "short", year: "numeric" });
export const dayMonth = formatter({ day: "numeric", month: "short" });
export const longDate = formatter({ weekday: "long", day: "numeric", month: "long" });
export const weekday = formatter({ weekday: "short" });
export const monthYear = formatter({ month: "long", year: "numeric" });
export const clock = formatter({ hour: "numeric", minute: "2-digit" });
export const dateTime = formatter({ day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

/** "09:00:00" to "9:00 am". */
export function time(value: string | null | undefined): string {
  if (!value) return "–";
  const [hours, minutes] = value.split(":").map(Number);
  return `${hours % 12 || 12}:${String(minutes).padStart(2, "0")} ${hours < 12 ? "am" : "pm"}`;
}

/** Today in India as YYYY-MM-DD, whatever the device's own time zone. */
export const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: ZONE }).format(new Date());

export function addDays(value: string, days: number): string {
  const day = new Date(`${value}T12:00:00Z`);
  day.setUTCDate(day.getUTCDate() + days);
  return day.toISOString().slice(0, 10);
}

/** For <input type="datetime-local">, which has no time zone of its own. */
export function toLocalInput(value: string | null | undefined): string {
  if (!value) return "";
  return new Intl.DateTimeFormat("sv-SE", { timeZone: ZONE, dateStyle: "short", timeStyle: "short" }).format(new Date(value)).replace(" ", "T");
}
export const fromLocalInput = (value: string) => (value ? new Date(`${value}:00+05:30`).toISOString() : null);

export function ago(value: string): string {
  const minutes = Math.round((Date.now() - new Date(value).getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 60 * 24) return `${Math.round(minutes / 60)} h ago`;
  if (minutes < 60 * 24 * 7) return `${Math.round(minutes / 1440)} d ago`;
  return date(value);
}

export const words = (value: string | null | undefined) => {
  const text = (value ?? "").replaceAll("_", " ");
  return text ? text[0].toUpperCase() + text.slice(1) : "";
};

/** How something was paid, as people say it. */
export const payMode = (value: string) => ({ upi: "UPI", demand_draft: "Demand draft", bank_transfer: "Bank transfer" })[value] ?? words(value);

export const initials = (name: string) => {
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
};

export function size(bytes: number): string {
  if (bytes >= 1024 ** 3) return `${trim(bytes / 1024 ** 3)} GB`;
  if (bytes >= 1024 ** 2) return `${trim(bytes / 1024 ** 2)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

export const plural = (n: number, one: string, many = `${one}s`) => `${count(n)} ${n === 1 ? one : many}`;

/** Black or white, whichever reads better on a school's brand colour. */
export function onColor(hex: string): string {
  const channel = (start: number) => {
    const value = Number.parseInt(hex.slice(start, start + 2), 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  };
  const light = 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
  return 1.05 / (light + 0.05) >= (light + 0.05) / 0.0525 ? "#ffffff" : "#17211c";
}
