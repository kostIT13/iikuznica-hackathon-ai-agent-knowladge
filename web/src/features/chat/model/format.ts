export function formatRubles(amount: string): string {
  const [whole, fraction] = amount.split(".");
  const decimal = fraction && fraction !== "00" ? "," + fraction.padEnd(2, "0") : "";
  return new Intl.NumberFormat("ru-RU").format(BigInt(whole)) + decimal + " ₽";
}
