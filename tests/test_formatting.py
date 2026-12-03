import json
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app import app
from utils.formatting import format_inr

RS = "\u20b9"


@pytest.mark.parametrize(
    "value,compact,expected",
    [
        # Zero & None / invalid
        (0, False, f"{RS}0.00"),
        (0.0, False, f"{RS}0.00"),
        (-0.0, False, f"{RS}0.00"),
        (0, True, f"{RS}0.00"),
        (None, False, f"{RS}0.00"),
        (None, True, f"{RS}0.00"),
        ("", False, f"{RS}0.00"),
        ("invalid", False, f"{RS}0.00"),
        (float("nan"), False, f"{RS}0.00"),
        (float("inf"), False, f"{RS}0.00"),
        # Standard Indian grouping
        (5, False, f"{RS}5.00"),
        (999, False, f"{RS}999.00"),
        (1000, False, f"{RS}1,000.00"),
        (12345, False, f"{RS}12,345.00"),
        (123456, False, f"{RS}1,23,456.00"),
        (1234567.5, False, f"{RS}12,34,567.50"),
        (12345678.9, False, f"{RS}1,23,45,678.90"),
        (1000000000, False, f"{RS}1,00,00,00,000.00"),
        # Negatives
        (-450.5, False, f"-{RS}450.50"),
        (-1234567.5, False, f"-{RS}12,34,567.50"),
        (-1230000, True, f"-{RS}12.3 L"),
        (-12000000, True, f"-{RS}1.2 Cr"),
        # Rounding (half-up)
        (1234.564, False, f"{RS}1,234.56"),
        (1234.565, False, f"{RS}1,234.57"),
        (999.999, False, f"{RS}1,000.00"),
        (-0.001, False, f"{RS}0.00"),
        # Compact Lakh and Crore forms
        (45000, True, f"{RS}45,000.00"),
        (100000, True, f"{RS}1.0 L"),
        (1230000, True, f"{RS}12.3 L"),
        (1234567.5, True, f"{RS}12.3 L"),
        (9995000, True, f"{RS}1.0 Cr"),
        (12000000, True, f"{RS}1.2 Cr"),
        (25750000, True, f"{RS}2.6 Cr"),
    ],
)
def test_format_inr_cases(value, compact, expected):
    assert format_inr(value, compact=compact) == expected


def test_jinja_filter_registration():
    assert "format_inr" in app.jinja_env.filters
    with app.app_context():
        tmpl = app.jinja_env.from_string("{{ amount | format_inr }} / {{ amount | format_inr(true) }}")
        rendered = tmpl.render(amount=1234567.5)
        assert rendered == f"{RS}12,34,567.50 / {RS}12.3 L"


def test_python_and_javascript_outputs_match():
    node_bin = shutil.which("node")
    if not node_bin:
        pytest.skip("Node.js not installed in PATH")

    cases = [
        (0, False),
        (0, True),
        (None, False),
        (None, True),
        (-1234567.5, False),
        (-1234567.5, True),
        (1234567.5, False),
        (1230000, True),
        (12000000, True),
        (1234.565, False),
        (9995000, True),
        (45000, True),
    ]

    js_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "static", "scripts", "formatting.js"))
    script = f"""
    const {{ formatINR }} = require({json.dumps(js_path)});
    const cases = {json.dumps(cases)};
    const out = cases.map(([amt, compact]) => formatINR(amt, compact));
    process.stdout.write(JSON.stringify(out));
    """
    res = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
    js_outputs = json.loads(res.stdout)
    py_outputs = [format_inr(amt, compact=compact) for amt, compact in cases]
    assert js_outputs == py_outputs
