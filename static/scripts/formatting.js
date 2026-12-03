/**
 * Indian-style currency formatter matching utils/formatting.py (format_inr).
 * Produces standard (\u20b912,34,567.50) and compact (\u20b912.3 L, \u20b91.2 Cr) formats.
 */
(function (root) {
  function roundHalfUp(value, decimals) {
    const factor = Math.pow(10, decimals);
    return Math.round((value + Number.EPSILON) * factor) / factor;
  }

  function formatINR(amount, compact = false) {
    if (amount === null || amount === undefined || typeof amount === 'boolean') {
      return '\u20b90.00';
    }
    const num = typeof amount === 'string' ? Number(amount.trim()) : Number(amount);
    if (!Number.isFinite(num) || num === 0) {
      return '\u20b90.00';
    }

    const sign = num < 0 ? '-' : '';
    const absVal = Math.abs(num);

    if (compact) {
      const CRORE = 10000000;
      const LAKH = 100000;
      if (absVal >= CRORE) {
        const scaled = roundHalfUp(absVal / CRORE, 1).toFixed(1);
        return `${sign}\u20b9${scaled} Cr`;
      }
      if (absVal >= LAKH) {
        const scaledNum = roundHalfUp(absVal / LAKH, 1);
        if (scaledNum >= 100.0) {
          const croreScaled = roundHalfUp(absVal / CRORE, 1).toFixed(1);
          return `${sign}\u20b9${croreScaled} Cr`;
        }
        return `${sign}\u20b9${scaledNum.toFixed(1)} L`;
      }
    }

    const rounded = roundHalfUp(absVal, 2);
    if (rounded === 0) {
      return '\u20b90.00';
    }

    const formatted = new Intl.NumberFormat('en-IN', {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(rounded);

    return `${sign}\u20b9${formatted}`;
  }

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { formatINR };
  }
  root.formatINR = formatINR;
})(typeof window !== 'undefined' ? window : globalThis);
