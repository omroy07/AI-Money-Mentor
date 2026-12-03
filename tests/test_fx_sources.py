import datetime
import json
import os
import sys
import urllib.error
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app import app
from models import FxRateCache, db
from utils.fx import OFFLINE_RATES, convert_to_base, get_rate


class _MockHTTPResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


SAMPLE_RBI_PAYLOAD = {
    "bank": "rbi",
    "rate_date": "2026-12-02",
    "stale": False,
    "rates": [
        {"base": "USD", "quote": "INR", "type": "reference", "value": 84.1234},
        {"base": "EUR", "quote": "INR", "type": "reference", "value": 91.5678},
        {"base": "GBP", "quote": "INR", "type": "reference", "value": 107.25},
        {"base": "JPY", "quote": "INR", "type": "reference", "value": 0.5612},
        {"base": "AED", "quote": "INR", "type": "reference", "value": 22.905},
        {"base": "IDR", "quote": "INR", "type": "reference", "value": 0.00525},
    ],
}


@pytest.fixture(autouse=True)
def clean_fx_cache():
    with app.app_context():
        FxRateCache.query.delete()
        db.session.commit()
        yield
        FxRateCache.query.delete()
        db.session.commit()


def test_rbi_rate_used_for_supported_inr_pair():
    called_urls = []

    def fake_urlopen(req, timeout=5):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        called_urls.append(url)
        if "central-bank/rbi" in url:
            return _MockHTTPResponse(SAMPLE_RBI_PAYLOAD)
        raise AssertionError(f"Unexpected fallback call: {url}")

    with app.app_context(), patch("urllib.request.urlopen", side_effect=fake_urlopen):
        rate = get_rate("USD", "INR")
        assert rate == pytest.approx(84.1234)
        assert len(called_urls) == 1
        assert "central-bank/rbi" in called_urls[0]

        cached = FxRateCache.query.filter_by(from_currency="USD", to_currency="INR").first()
        assert cached is not None
        assert cached.rate == pytest.approx(84.1234)


def test_rbi_inverse_rate_for_inr_to_foreign():
    def fake_urlopen(req, timeout=5):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "central-bank/rbi" in url:
            return _MockHTTPResponse(SAMPLE_RBI_PAYLOAD)
        raise AssertionError(f"Unexpected call: {url}")

    with app.app_context(), patch("urllib.request.urlopen", side_effect=fake_urlopen):
        rate = get_rate("INR", "USD")
        assert rate == pytest.approx(1.0 / 84.1234)


def test_non_rbi_currency_falls_back_to_er_api():
    called_urls = []

    def fake_urlopen(req, timeout=5):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        called_urls.append(url)
        if "central-bank/rbi" in url:
            return _MockHTTPResponse(SAMPLE_RBI_PAYLOAD)
        if "open.er-api.com/v6/latest/CAD" in url:
            return _MockHTTPResponse({"result": "success", "rates": {"INR": 61.85}})
        raise AssertionError(f"Unexpected URL: {url}")

    with app.app_context(), patch("urllib.request.urlopen", side_effect=fake_urlopen):
        rate = get_rate("CAD", "INR")
        assert rate == pytest.approx(61.85)
        assert len(called_urls) == 2
        assert "central-bank/rbi" in called_urls[0]
        assert "open.er-api.com/v6/latest/CAD" in called_urls[1]


def test_rbi_error_falls_back_to_er_api():
    called_urls = []

    def fake_urlopen(req, timeout=5):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        called_urls.append(url)
        if "central-bank/rbi" in url:
            raise urllib.error.URLError("RBI endpoint down")
        if "open.er-api.com/v6/latest/USD" in url:
            return _MockHTTPResponse({"result": "success", "rates": {"INR": 83.95}})
        raise AssertionError(f"Unexpected URL: {url}")

    with app.app_context(), patch("urllib.request.urlopen", side_effect=fake_urlopen):
        rate = get_rate("USD", "INR")
        assert rate == pytest.approx(83.95)
        assert len(called_urls) == 2


def test_er_api_failure_falls_back_to_ecb_endpoint():
    called_urls = []

    def fake_urlopen(req, timeout=5):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        called_urls.append(url)
        if "central-bank/rbi" in url:
            raise urllib.error.URLError("RBI down")
        if "open.er-api.com" in url:
            raise urllib.error.URLError("er-api down")
        if "allratestoday.com/api/open/latest/SGD" in url:
            return _MockHTTPResponse({"result": "success", "rates": {"INR": 62.45}})
        raise AssertionError(f"Unexpected URL: {url}")

    with app.app_context(), patch("urllib.request.urlopen", side_effect=fake_urlopen):
        rate = get_rate("SGD", "INR")
        assert rate == pytest.approx(62.45)
        assert len(called_urls) == 3
        assert "allratestoday.com/api/open/latest/SGD" in called_urls[2]


def test_non_inr_pair_skips_rbi_and_uses_er_api_then_ecb():
    called_urls = []

    def fake_urlopen(req, timeout=5):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        called_urls.append(url)
        if "open.er-api.com/v6/latest/USD" in url:
            raise urllib.error.URLError("er-api timeout")
        if "allratestoday.com/api/open/latest/USD" in url:
            return _MockHTTPResponse({"result": "success", "rates": {"EUR": 0.92}})
        raise AssertionError(f"Unexpected URL: {url}")

    with app.app_context(), patch("urllib.request.urlopen", side_effect=fake_urlopen):
        rate = get_rate("USD", "EUR")
        assert rate == pytest.approx(0.92)
        assert all("central-bank/rbi" not in u for u in called_urls)
        assert len(called_urls) == 2


def test_fresh_cache_skips_all_http_calls():
    with app.app_context():
        db.session.add(
            FxRateCache(
                from_currency="USD",
                to_currency="INR",
                rate=84.50,
                updated_at=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None),
            )
        )
        db.session.commit()

        with patch("urllib.request.urlopen", side_effect=AssertionError("Should not make HTTP calls")):
            assert get_rate("USD", "INR") == pytest.approx(84.50)


def test_all_live_sources_fail_uses_stale_cache_then_offline():
    def fail_urlopen(req, timeout=5):
        raise urllib.error.URLError("Network unreachable")

    with app.app_context():
        stale_time = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) - datetime.timedelta(hours=24)
        db.session.add(
            FxRateCache(
                from_currency="USD",
                to_currency="INR",
                rate=83.75,
                updated_at=stale_time,
            )
        )
        db.session.commit()

        with patch("urllib.request.urlopen", side_effect=fail_urlopen):
            assert get_rate("USD", "INR") == pytest.approx(83.75)
            assert get_rate("EUR", "INR") == pytest.approx(OFFLINE_RATES["EUR"])
            assert convert_to_base(100, "EUR") == pytest.approx(100 * OFFLINE_RATES["EUR"])
