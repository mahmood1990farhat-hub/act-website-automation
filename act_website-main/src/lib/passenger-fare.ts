// Display only. All amounts are supplied by the booking API in GBP.
export function pence(value: unknown): number | null {
  if (typeof value !== "number" && typeof value !== "string") return null;
  const parts = /^(\d+)(?:\.(\d{1,2}))?$/.exec(String(value));
  if (!parts) return null;
  const n = Number(parts[1]) * 100 + Number((parts[2] ?? "").padEnd(2, "0"));
  return Number.isSafeInteger(n) && n > 0 ? n : null;
}

export function fareText(amount: number, locale: string) {
  return new Intl.NumberFormat(locale, {style: "currency", currency: "GBP"}).format(amount / 100);
}

export function fareSummary(value: unknown, airport: unknown, passengers: number) {
  const total = pence(value);
  if (!total) return null;
  const fee = pence(airport);
  const includedAirport = fee && fee <= total ? fee : null;
  const share = Number.isSafeInteger(passengers) && passengers > 1 && passengers <= total
    ? Math.round(total / passengers) : null;
  return {total, includedAirport, share};
}

export function matchesQuote(quote: unknown, payment: unknown) {
  const amount = pence(quote);
  return amount !== null && amount === pence(payment);
}
