export function formatNumber(value: number | null | undefined, digits = 3): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  // Lock-in voltages (~1e-5 V) would round to 0; overflow markers (~1e21) are unreadable.
  const size = Math.abs(value)
  if (value !== 0 && (size < 10 ** -digits || size >= 1e9)) return value.toExponential(Math.max(digits - 1, 1))
  return value.toLocaleString(undefined, {
    maximumFractionDigits: digits,
    minimumFractionDigits: 0,
  })
}

export function formatRange(range: [number, number] | null | undefined, digits = 3): string {
  if (!range) return '—'
  return `${formatNumber(range[0], digits)} – ${formatNumber(range[1], digits)}`
}
