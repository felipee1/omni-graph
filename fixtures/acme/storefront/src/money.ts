export function formatMoney(cents: number, currency: string): string {
  const major = (cents / 100).toFixed(2);
  return `${major} ${currency}`;
}
