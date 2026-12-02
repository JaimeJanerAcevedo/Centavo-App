/**
 * Display formatting helpers for currency values.
 */

const CURRENCY_SYMBOLS = {
  USD: "$",
  EUR: "€",
  MXN: "$",
  COP: "$",
  ARS: "$",
  CLP: "$",
  PEN: "S/",
  BRL: "R$",
};

export function formatMoney(amount, currency = "USD") {
  const symbol = CURRENCY_SYMBOLS[currency] || "$";
  const num = Number(amount || 0);
  const sign = num < 0 ? "-" : "";
  return `${sign}${symbol}${Math.abs(num).toLocaleString("es-ES", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}
