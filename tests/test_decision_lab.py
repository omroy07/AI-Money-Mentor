"""Unit and integration tests for Feature #636: AI Financial Decision Lab."""

import pytest
from app import app, db
from utils.decision_lab import (
    DecisionOptionInput,
    OpportunityCostCalculator,
    FinancialProjectionEngine,
    ComparisonEngine,
    DecisionLabService,
)


@pytest.fixture
def test_client():
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    with app.app_context():
        db.create_all()
    with app.test_client() as client:
        yield client


def test_emi_and_future_value_calculations():
    emi = OpportunityCostCalculator.calculate_emi(
        principal=1_000_000, annual_rate_pct=12.0, tenure_years=10
    )
    assert pytest.approx(emi, rel=1e-2) == 14347.09

    fv = OpportunityCostCalculator.future_value_lump_sum(
        amount=100_000, annual_return_pct=10.0, years=5
    )
    assert pytest.approx(fv, rel=1e-2) == 161051.0


def test_projection_engine_length_and_monotone_outflow():
    opt_a = DecisionOptionInput(
        name="Buy",
        upfront_cost=500_000,
        monthly_cost=2_000,
        asset_initial_value=2_500_000,
        asset_appreciation=6.0,
        loan_principal=2_000_000,
        loan_rate=8.5,
        loan_tenure_years=15,
    )
    opt_b = DecisionOptionInput(
        name="Rent",
        upfront_cost=50_000,
        monthly_cost=12_000,
        annual_cost_growth=5.0,
    )
    engine = FinancialProjectionEngine()
    timeline = engine.project_pair(opt_a, opt_b, horizon_years=10, expected_return_pct=10.0)

    assert len(timeline) == 10
    assert timeline[0]["year"] == 1
    assert timeline[-1]["year"] == 10
    assert timeline[-1]["option_a_outflow"] > timeline[0]["option_a_outflow"]
    assert timeline[-1]["option_b_outflow"] > timeline[0]["option_b_outflow"]


def test_comparison_engine_identifies_winner():
    opt_a = DecisionOptionInput(name="Low Cost", upfront_cost=10_000, monthly_cost=1_000)
    opt_b = DecisionOptionInput(name="High Cost", upfront_cost=100_000, monthly_cost=5_000)
    result = ComparisonEngine().compare(opt_a, opt_b, horizon_years=5, expected_return_pct=10.0)

    assert result["winner_key"] == "option_a"
    assert result["winner_name"] == "Low Cost"
    assert result["net_wealth_advantage"] > 0


def test_offline_ai_recommendation_fallback():
    service = DecisionLabService(groq_client=None)
    analysis = service.run_analysis(
        {
            "decision_type": "buy_vs_rent",
            "horizon_years": 10,
            "expected_return_pct": 10.0,
            "risk_profile": "moderate",
            "option_a": DecisionLabService.PRESETS["buy_vs_rent"]["option_a"],
            "option_b": DecisionLabService.PRESETS["buy_vs_rent"]["option_b"],
        }
    )
    rec = analysis["recommendation"]
    assert rec["source"] == "deterministic_engine"
    assert len(rec["pros"]) == 3
    assert len(rec["risks"]) == 3
    assert len(rec["action_steps"]) == 3


def test_decision_lab_routes_and_persistence(test_client):
    # 1. Workspace page loads cleanly
    page_res = test_client.get("/decision-lab")
    assert page_res.status_code == 200
    assert b"AI Financial Decision Lab" in page_res.data

    # 2. Run analysis and persist session to SQLite
    payload = {
        "title": "Buy vs Rent Integration Test",
        "decision_type": "buy_vs_rent",
        "horizon_years": 10,
        "expected_return_pct": 11.0,
        "risk_profile": "moderate",
        "save_session": True,
        "option_a": DecisionLabService.PRESETS["buy_vs_rent"]["option_a"],
        "option_b": DecisionLabService.PRESETS["buy_vs_rent"]["option_b"],
    }
    analyze_res = test_client.post("/api/decision-lab/analyze", json=payload)
    assert analyze_res.status_code == 200
    body = analyze_res.get_json()
    assert body["success"] is True
    saved_id = body["data"]["saved_id"]
    assert saved_id is not None

    # 3. Verify saved session appears in history
    hist_res = test_client.get("/api/decision-lab/history")
    assert hist_res.status_code == 200
    sessions = hist_res.get_json()["sessions"]
    assert any(s["id"] == saved_id and s["title"] == "Buy vs Rent Integration Test" for s in sessions)

    # 4. Delete saved session
    del_res = test_client.delete(f"/api/decision-lab/history/{saved_id}")
    assert del_res.status_code == 200
    assert del_res.get_json()["success"] is True
