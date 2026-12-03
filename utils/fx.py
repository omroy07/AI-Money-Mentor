import datetime
import json
import urllib.request
from typing import Optional

from models import FxRateCache, db

RBI_API_URL = "https://allratestoday.com/api/open/central-bank/rbi"
ER_API_URL = "https://open.er-api.com/v6/latest/{base}"
ECB_API_URL = "https://allratestoday.com/api/open/latest/{base}"

OFFLINE_RATES = {
    "INR": 1.0,
    "USD": 83.5,
    "EUR": 90.5,
    "GBP": 106.0,
    "JPY": 0.53,
    "CAD": 61.5,
    "AUD": 55.0,
    "AED": 22.7,
    "SGD": 62.0,
}


def _fetch_json(url: str, timeout: int = 5) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _fetch_rbi_rate(from_currency: str, to_currency: str) -> Optional[float]:
    """Fetch official RBI reference rate for INR currency pairs."""
    if from_currency != "INR" and to_currency != "INR":
        return None

    target_ccy = from_currency if to_currency == "INR" else to_currency
    try:
        data = _fetch_json(RBI_API_URL)
        rates = data.get("rates")
        if not isinstance(rates, list):
            return None

        for entry in rates:
            if not isinstance(entry, dict):
                continue
            base = str(entry.get("base", "")).upper()
            quote = str(entry.get("quote", "")).upper()
            value = entry.get("value")
            if base == target_ccy and quote == "INR" and value is not None:
                rate_val = float(value)
                if rate_val <= 0:
                    return None
                return rate_val if to_currency == "INR" else (1.0 / rate_val)
    except Exception as err:
        print(f"[FX RBI Fetch Error] {err}")
    return None


def _fetch_er_api_rate(from_currency: str, to_currency: str) -> Optional[float]:
    """Fetch exchange rate from open.er-api.com."""
    try:
        data = _fetch_json(ER_API_URL.format(base=from_currency))
        if data.get("result") == "success" and isinstance(data.get("rates"), dict):
            rate = data["rates"].get(to_currency)
            if rate is not None and float(rate) > 0:
                return float(rate)
    except Exception as err:
        print(f"[FX open.er-api Fetch Error] {err}")
    return None


def _fetch_ecb_rate(from_currency: str, to_currency: str) -> Optional[float]:
    """Fetch backup exchange rate from AllRatesToday ECB reference endpoint."""
    try:
        data = _fetch_json(ECB_API_URL.format(base=from_currency))
        if data.get("result") == "success":
            rates_map = data.get("rates") or data.get("conversion_rates")
            if isinstance(rates_map, dict):
                rate = rates_map.get(to_currency)
                if rate is not None and float(rate) > 0:
                    return float(rate)
    except Exception as err:
        print(f"[FX ECB Backup Fetch Error] {err}")
    return None


def _save_cached_rate(from_currency: str, to_currency: str, rate: float, now: datetime.datetime) -> None:
    try:
        existing = FxRateCache.query.filter_by(
            from_currency=from_currency,
            to_currency=to_currency,
        ).first()
        if existing:
            existing.rate = rate
            existing.updated_at = now
        else:
            db.session.add(
                FxRateCache(
                    from_currency=from_currency,
                    to_currency=to_currency,
                    rate=rate,
                    updated_at=now,
                )
            )
        db.session.commit()
    except Exception as db_err:
        db.session.rollback()
        print(f"[FX Cache Save Error] {db_err}")


def get_rate(from_currency: str, to_currency: str = "INR") -> float:
    """Fetch the exchange rate from from_currency to to_currency.

    Resolution order:
    1. Fresh DB cache (< 12 hours old)
    2. RBI reference rate (for INR pairs published by RBI)
    3. open.er-api.com live rate
    4. ECB reference rate backup (AllRatesToday)
    5. Stale DB cache (>= 12 hours old)
    6. Hard-coded OFFLINE_RATES
    """
    from_currency = from_currency.upper()
    to_currency = to_currency.upper()

    if from_currency == to_currency:
        return 1.0

    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    cutoff = now - datetime.timedelta(hours=12)

    try:
        cached = FxRateCache.query.filter(
            FxRateCache.from_currency == from_currency,
            FxRateCache.to_currency == to_currency,
            FxRateCache.updated_at >= cutoff,
        ).first()
        if cached:
            return cached.rate
    except Exception as e:
        print(f"[FX Cache Check Error] {e}")

    # 1. RBI reference rate for INR pairs
    rate = _fetch_rbi_rate(from_currency, to_currency)

    # 2. Primary market aggregate (open.er-api.com)
    if rate is None:
        rate = _fetch_er_api_rate(from_currency, to_currency)

    # 3. Backup ECB reference rates (AllRatesToday)
    if rate is None:
        rate = _fetch_ecb_rate(from_currency, to_currency)

    if rate is not None:
        _save_cached_rate(from_currency, to_currency, rate, now)
        return float(rate)

    # 4. Stale cache fallback
    try:
        any_cached = FxRateCache.query.filter_by(
            from_currency=from_currency,
            to_currency=to_currency,
        ).first()
        if any_cached:
            return any_cached.rate
    except Exception:
        pass

    # 5. Offline fallback logic
    if from_currency in OFFLINE_RATES and to_currency in OFFLINE_RATES:
        inr_per_from = OFFLINE_RATES[from_currency]
        inr_per_to = OFFLINE_RATES[to_currency]
        return inr_per_from / inr_per_to

    return 1.0


def convert_to_base(amount: float, from_currency: str) -> float:
    """Convert amount in from_currency to INR (base currency)."""
    if not amount:
        return 0.0
    rate = get_rate(from_currency, "INR")
    return amount * rate
