"""
AI Financial Decision Lab Engine (Feature #636)
Provides multi-scenario comparison, opportunity cost modeling, long-term
net-worth projections, and Groq-powered AI decision recommendations.
"""

from __future__ import annotations

import json
import logging
import math
import os
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class DecisionOptionInput:
    """Normalized parameters for a single financial choice."""
    name: str
    upfront_cost: float = 0.0          # Down payment, lump sum, or purchase price
    monthly_cost: float = 0.0          # EMI, rent, fuel/maintenance, or SIP
    annual_cost_growth: float = 0.0    # % annual inflation/escalation (e.g., rent hike)
    asset_initial_value: float = 0.0   # Initial asset value (e.g., home/car value)
    asset_appreciation: float = 0.0    # % annual appreciation or depreciation (negative)
    loan_principal: float = 0.0        # Initial debt balance if financed
    loan_rate: float = 0.0             # Annual interest rate %
    loan_tenure_years: int = 0         # Loan duration in years


class OpportunityCostCalculator:
    """Computes loan EMIs, compound investment growth, and foregone opportunity costs."""

    @staticmethod
    def calculate_emi(principal: float, annual_rate_pct: float, tenure_years: int) -> float:
        if principal <= 0 or tenure_years <= 0:
            return 0.0
        months = tenure_years * 12
        monthly_rate = (annual_rate_pct / 100.0) / 12.0
        if monthly_rate == 0:
            return round(principal / months, 2)
        factor = math.pow(1 + monthly_rate, months)
        emi = principal * monthly_rate * factor / (factor - 1)
        return round(emi, 2)

    @staticmethod
    def remaining_loan_balance(
        principal: float, annual_rate_pct: float, tenure_years: int, months_elapsed: int
    ) -> float:
        if principal <= 0 or tenure_years <= 0:
            return 0.0
        total_months = tenure_years * 12
        if months_elapsed >= total_months:
            return 0.0
        monthly_rate = (annual_rate_pct / 100.0) / 12.0
        if monthly_rate == 0:
            return max(0.0, principal * (1 - months_elapsed / total_months))
        factor_n = math.pow(1 + monthly_rate, total_months)
        factor_p = math.pow(1 + monthly_rate, months_elapsed)
        balance = principal * (factor_n - factor_p) / (factor_n - 1)
        return max(0.0, round(balance, 2))

    @staticmethod
    def future_value_lump_sum(amount: float, annual_return_pct: float, years: int) -> float:
        if amount <= 0 or years <= 0:
            return max(0.0, amount)
        rate = annual_return_pct / 100.0
        return round(amount * math.pow(1 + rate, years), 2)

    @staticmethod
    def calculate_opportunity_cost(
        option_a: DecisionOptionInput,
        option_b: DecisionOptionInput,
        horizon_years: int,
        expected_return_pct: float,
    ) -> Dict[str, Any]:
        """
        Measures the foregone wealth from higher upfront capital lock-in and
        monthly cashflow differences invested at `expected_return_pct`.
        """
        upfront_diff = option_a.upfront_cost - option_b.upfront_cost
        a_upfront_opportunity = (
            OpportunityCostCalculator.future_value_lump_sum(upfront_diff, expected_return_pct, horizon_years)
            if upfront_diff > 0
            else 0.0
        )
        b_upfront_opportunity = (
            OpportunityCostCalculator.future_value_lump_sum(-upfront_diff, expected_return_pct, horizon_years)
            if upfront_diff < 0
            else 0.0
        )

        return {
            "upfront_capital_delta": round(upfront_diff, 2),
            "option_a_foregone_upfront_growth": round(a_upfront_opportunity, 2),
            "option_b_foregone_upfront_growth": round(b_upfront_opportunity, 2),
            "benchmark_return_pct": expected_return_pct,
        }


class FinancialProjectionEngine:
    """Projects year-by-year net worth, cumulative outflow, and invested surplus."""

    def __init__(self, calculator: Optional[OpportunityCostCalculator] = None):
        self.calc = calculator or OpportunityCostCalculator()

    def project_pair(
        self,
        option_a: DecisionOptionInput,
        option_b: DecisionOptionInput,
        horizon_years: int,
        expected_return_pct: float,
    ) -> List[Dict[str, Any]]:
        """
        Simulates both options concurrently over `horizon_years`.
        Any upfront or monthly cash saved by choosing the cheaper option in a given
        month is automatically invested into an opportunity fund compounding at
        `expected_return_pct`.
        """
        horizon_years = max(1, min(int(horizon_years), 40))
        monthly_inv_rate = (expected_return_pct / 100.0) / 12.0

        # Auto-compute EMI if loan details are supplied without explicit monthly_cost
        emi_a = self.calc.calculate_emi(
            option_a.loan_principal, option_a.loan_rate, option_a.loan_tenure_years
        )
        emi_b = self.calc.calculate_emi(
            option_b.loan_principal, option_b.loan_rate, option_b.loan_tenure_years
        )

        # Upfront cash difference invested by whichever option requires less upfront cash
        upfront_diff = option_a.upfront_cost - option_b.upfront_cost
        invested_surplus_a = max(0.0, -upfront_diff)
        invested_surplus_b = max(0.0, upfront_diff)

        cum_outflow_a = option_a.upfront_cost
        cum_outflow_b = option_b.upfront_cost

        yearly_timeline: List[Dict[str, Any]] = []

        for year in range(1, horizon_years + 1):
            escalation_a = math.pow(1 + option_a.annual_cost_growth / 100.0, year - 1)
            escalation_b = math.pow(1 + option_b.annual_cost_growth / 100.0, year - 1)

            for m in range(1, 13):
                months_elapsed = (year - 1) * 12 + m

                # Active EMI applies only during loan tenure
                active_emi_a = (
                    emi_a if months_elapsed <= option_a.loan_tenure_years * 12 else 0.0
                )
                active_emi_b = (
                    emi_b if months_elapsed <= option_b.loan_tenure_years * 12 else 0.0
                )

                outflow_month_a = active_emi_a + (option_a.monthly_cost * escalation_a)
                outflow_month_b = active_emi_b + (option_b.monthly_cost * escalation_b)

                cum_outflow_a += outflow_month_a
                cum_outflow_b += outflow_month_b

                # Compound existing surplus pools
                invested_surplus_a *= 1 + monthly_inv_rate
                invested_surplus_b *= 1 + monthly_inv_rate

                # Reinvest monthly cashflow savings into the cheaper option's portfolio
                monthly_diff = outflow_month_a - outflow_month_b
                if monthly_diff > 0:
                    invested_surplus_b += monthly_diff
                elif monthly_diff < 0:
                    invested_surplus_a += -monthly_diff

            months_total = year * 12
            asset_val_a = option_a.asset_initial_value * math.pow(
                1 + option_a.asset_appreciation / 100.0, year
            )
            asset_val_b = option_b.asset_initial_value * math.pow(
                1 + option_b.asset_appreciation / 100.0, year
            )

            debt_a = self.calc.remaining_loan_balance(
                option_a.loan_principal,
                option_a.loan_rate,
                option_a.loan_tenure_years,
                months_total,
            )
            debt_b = self.calc.remaining_loan_balance(
                option_b.loan_principal,
                option_b.loan_rate,
                option_b.loan_tenure_years,
                months_total,
            )

            net_worth_a = round(asset_val_a + invested_surplus_a - debt_a, 2)
            net_worth_b = round(asset_val_b + invested_surplus_b - debt_b, 2)

            yearly_timeline.append(
                {
                    "year": year,
                    "option_a_net_worth": net_worth_a,
                    "option_b_net_worth": net_worth_b,
                    "option_a_outflow": round(cum_outflow_a, 2),
                    "option_b_outflow": round(cum_outflow_b, 2),
                    "option_a_invested_surplus": round(invested_surplus_a, 2),
                    "option_b_invested_surplus": round(invested_surplus_b, 2),
                    "net_worth_delta": round(net_worth_a - net_worth_b, 2),
                }
            )

        return yearly_timeline


class ComparisonEngine:
    """Aggregates metrics, identifies break-even points, and ranks outcomes."""

    def __init__(self):
        self.calc = OpportunityCostCalculator()
        self.projector = FinancialProjectionEngine(self.calc)

    def compare(
        self,
        option_a: DecisionOptionInput,
        option_b: DecisionOptionInput,
        horizon_years: int = 10,
        expected_return_pct: float = 10.0,
    ) -> Dict[str, Any]:
        projections = self.projector.project_pair(
            option_a, option_b, horizon_years, expected_return_pct
        )
        opp_cost = self.calc.calculate_opportunity_cost(
            option_a, option_b, horizon_years, expected_return_pct
        )

        final = projections[-1]
        emi_a = self.calc.calculate_emi(
            option_a.loan_principal, option_a.loan_rate, option_a.loan_tenure_years
        )
        emi_b = self.calc.calculate_emi(
            option_b.loan_principal, option_b.loan_rate, option_b.loan_tenure_years
        )

        # Detect break-even year where Option A overtakes Option B (or vice versa)
        break_even_year: Optional[int] = None
        initial_sign = 1 if projections[0]["net_worth_delta"] >= 0 else -1
        for point in projections[1:]:
            current_sign = 1 if point["net_worth_delta"] >= 0 else -1
            if current_sign != initial_sign:
                break_even_year = point["year"]
                break

        winner_key = (
            "option_a"
            if final["option_a_net_worth"] >= final["option_b_net_worth"]
            else "option_b"
        )
        winner_name = option_a.name if winner_key == "option_a" else option_b.name
        net_advantage = abs(final["net_worth_delta"])

        return {
            "winner_key": winner_key,
            "winner_name": winner_name,
            "net_wealth_advantage": round(net_advantage, 2),
            "break_even_year": break_even_year,
            "horizon_years": horizon_years,
            "expected_return_pct": expected_return_pct,
            "option_a_summary": {
                "name": option_a.name,
                "monthly_emi": emi_a,
                "initial_monthly_total": round(emi_a + option_a.monthly_cost, 2),
                "total_outflow": final["option_a_outflow"],
                "final_net_worth": final["option_a_net_worth"],
                "invested_surplus": final["option_a_invested_surplus"],
            },
            "option_b_summary": {
                "name": option_b.name,
                "monthly_emi": emi_b,
                "initial_monthly_total": round(emi_b + option_b.monthly_cost, 2),
                "total_outflow": final["option_b_outflow"],
                "final_net_worth": final["option_b_net_worth"],
                "invested_surplus": final["option_b_invested_surplus"],
            },
            "opportunity_cost": opp_cost,
            "projections": projections,
        }


class AIRecommendationEngine:
    """Generates plain-English strategic recommendations via Groq or offline heuristics."""

    def __init__(self, groq_client: Any = None):
        self.client = groq_client
        if self.client is None:
            api_key = os.getenv("GROQ_API_KEY", "").strip()
            if api_key and api_key != "your_groq_api_key_here":
                try:
                    from groq import Groq
                    self.client = Groq(api_key=api_key)
                except Exception as exc:
                    logger.warning("Groq client unavailable for Decision Lab: %s", exc)

    def generate_recommendation(
        self,
        decision_type: str,
        comparison: Dict[str, Any],
        risk_profile: str = "moderate",
        user_goal: str = "",
        currency: str = "â‚¹",
    ) -> Dict[str, Any]:
        if self.client is not None:
            try:
                return self._call_groq(
                    decision_type, comparison, risk_profile, user_goal, currency
                )
            except Exception as exc:
                logger.warning("Groq API call failed, falling back to offline engine: %s", exc)

        return self._offline_recommendation(
            decision_type, comparison, risk_profile, user_goal, currency
        )

    def _call_groq(
        self,
        decision_type: str,
        comparison: Dict[str, Any],
        risk_profile: str,
        user_goal: str,
        currency: str,
    ) -> Dict[str, Any]:
        opt_a = comparison["option_a_summary"]
        opt_b = comparison["option_b_summary"]

        prompt = f"""You are a senior fiduciary financial planner. Analyze this decision comparison and return ONLY valid JSON with keys:
"headline", "verdict", "rationale", "pros" (list of 3 strings), "risks" (list of 3 strings), "action_steps" (list of 3 strings).

Decision Category: {decision_type}
Horizon: {comparison['horizon_years']} years | Benchmark Return: {comparison['expected_return_pct']}% | Risk Profile: {risk_profile}
User Goal: {user_goal or 'Maximize long-term wealth & cashflow stability'}
Currency Symbol: {currency}

Option A ({opt_a['name']}):
- Initial Monthly Outflow: {currency}{opt_a['initial_monthly_total']:,.2f}
- Cumulative Outflow: {currency}{opt_a['total_outflow']:,.2f}
- Projected Net Worth: {currency}{opt_a['final_net_worth']:,.2f}

Option B ({opt_b['name']}):
- Initial Monthly Outflow: {currency}{opt_b['initial_monthly_total']:,.2f}
- Cumulative Outflow: {currency}{opt_b['total_outflow']:,.2f}
- Projected Net Worth: {currency}{opt_b['final_net_worth']:,.2f}

Quantitative Winner: {comparison['winner_name']} by {currency}{comparison['net_wealth_advantage']:,.2f}
Break-even Year: {comparison['break_even_year'] or 'No crossover within horizon'}
"""

        response = self.client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            max_tokens=700,
            response_format={"type": "json_object"},
        )
        raw = response.choices[0].message.content
        parsed = json.loads(raw)
        parsed["source"] = "groq_ai"
        return parsed

    def _offline_recommendation(
        self,
        decision_type: str,
        comparison: Dict[str, Any],
        risk_profile: str,
        user_goal: str,
        currency: str,
    ) -> Dict[str, Any]:
        winner = comparison["winner_name"]
        advantage = comparison["net_wealth_advantage"]
        horizon = comparison["horizon_years"]
        break_even = comparison["break_even_year"]
        opt_a = comparison["option_a_summary"]
        opt_b = comparison["option_b_summary"]

        lower_monthly = (
            opt_a["name"]
            if opt_a["initial_monthly_total"] <= opt_b["initial_monthly_total"]
            else opt_b["name"]
        )
        break_even_text = (
            f"Wealth trajectories cross in Year {break_even}."
            if break_even
            else f"{winner} maintains a net-worth lead across the entire {horizon}-year window."
        )

        return {
            "source": "deterministic_engine",
            "headline": f"{winner} leads by {currency}{advantage:,.0f} over {horizon} years",
            "verdict": (
                f"Based on a {horizon}-year projection assuming {comparison['expected_return_pct']}% "
                f"opportunity return and a {risk_profile} risk profile, {winner} delivers the stronger "
                f"net wealth outcome. {break_even_text}"
            ),
            "rationale": (
                f"Comparing total cumulative outflows ({currency}{opt_a['total_outflow']:,.0f} vs. "
                f"{currency}{opt_b['total_outflow']:,.0f}) alongside asset equity and reinvested "
                f"cashflow surpluses shows {winner} builds {currency}{advantage:,.0f} more net wealth."
            ),
            "pros": [
                f"{winner} generates {currency}{advantage:,.0f} higher projected net worth at Year {horizon}.",
                f"{lower_monthly} keeps initial monthly cashflow commitments lower for near-term liquidity.",
                "Explicitly accounts for reinvested surplus compounding rather than headline price alone.",
            ],
            "risks": [
                f"Actual investment returns deviating from {comparison['expected_return_pct']}% can shift the crossover point.",
                "Unexpected maintenance, tax changes, or cost escalation above assumptions reduce net surplus.",
                "Illiquid assets may take time to exit if emergency cash is needed early.",
            ],
            "action_steps": [
                "Maintain a 6-month liquid emergency fund before committing upfront capital.",
                "Automate monthly investment of any cashflow savings into diversified index/debt funds.",
                f"Re-run this simulation annually or if interest rates shift by more than 1% ({user_goal or 'review goal progress'}).",
            ],
        }


class DecisionLabService:
    """High-level service orchestrating Decision Lab simulations and presets."""

    PRESETS: Dict[str, Dict[str, Any]] = {
        "buy_vs_rent": {
            "title": "Buy a Home vs. Rent & Invest",
            "horizon_years": 15,
            "expected_return_pct": 11.0,
            "option_a": {
                "name": "Buy Home (Loan)",
                "upfront_cost": 1500000,
                "monthly_cost": 4000,
                "annual_cost_growth": 5.0,
                "asset_initial_value": 7500000,
                "asset_appreciation": 6.5,
                "loan_principal": 6000000,
                "loan_rate": 8.5,
                "loan_tenure_years": 20,
            },
            "option_b": {
                "name": "Rent & Invest Surplus",
                "upfront_cost": 150000,
                "monthly_cost": 25000,
                "annual_cost_growth": 7.0,
                "asset_initial_value": 0,
                "asset_appreciation": 0.0,
                "loan_principal": 0,
                "loan_rate": 0.0,
                "loan_tenure_years": 0,
            },
        },
        "prepay_vs_invest": {
            "title": "Prepay Home Loan vs. Invest in SIP",
            "horizon_years": 10,
            "expected_return_pct": 12.0,
            "option_a": {
                "name": "Prepay Loan Aggressively",
                "upfront_cost": 500000,
                "monthly_cost": 15000,
                "annual_cost_growth": 0.0,
                "asset_initial_value": 5000000,
                "asset_appreciation": 6.0,
                "loan_principal": 3500000,
                "loan_rate": 8.75,
                "loan_tenure_years": 10,
            },
            "option_b": {
                "name": "Keep Loan & Invest in SIP",
                "upfront_cost": 0,
                "monthly_cost": 0,
                "annual_cost_growth": 0.0,
                "asset_initial_value": 5000000,
                "asset_appreciation": 6.0,
                "loan_principal": 4000000,
                "loan_rate": 8.75,
                "loan_tenure_years": 15,
            },
        },
        "ev_vs_petrol": {
            "title": "Electric Vehicle (EV) vs. Petrol Car",
            "horizon_years": 8,
            "expected_return_pct": 10.0,
            "option_a": {
                "name": "Buy Electric Vehicle",
                "upfront_cost": 400000,
                "monthly_cost": 2200,
                "annual_cost_growth": 4.0,
                "asset_initial_value": 1600000,
                "asset_appreciation": -14.0,
                "loan_principal": 1200000,
                "loan_rate": 9.0,
                "loan_tenure_years": 5,
            },
            "option_b": {
                "name": "Buy Petrol Car",
                "upfront_cost": 250000,
                "monthly_cost": 9500,
                "annual_cost_growth": 6.0,
                "asset_initial_value": 1150000,
                "asset_appreciation": -13.0,
                "loan_principal": 900000,
                "loan_rate": 9.0,
                "loan_tenure_years": 5,
            },
        },
    }

    def __init__(self, groq_client: Any = None):
        self.comparison_engine = ComparisonEngine()
        self.ai_engine = AIRecommendationEngine(groq_client=groq_client)

    @staticmethod
    def _parse_option(raw: Dict[str, Any], default_name: str) -> DecisionOptionInput:
        return DecisionOptionInput(
            name=str(raw.get("name") or default_name).strip()[:80],
            upfront_cost=float(raw.get("upfront_cost", 0) or 0),
            monthly_cost=float(raw.get("monthly_cost", 0) or 0),
            annual_cost_growth=float(raw.get("annual_cost_growth", 0) or 0),
            asset_initial_value=float(raw.get("asset_initial_value", 0) or 0),
            asset_appreciation=float(raw.get("asset_appreciation", 0) or 0),
            loan_principal=float(raw.get("loan_principal", 0) or 0),
            loan_rate=float(raw.get("loan_rate", 0) or 0),
            loan_tenure_years=int(raw.get("loan_tenure_years", 0) or 0),
        )

    def run_analysis(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        decision_type = str(payload.get("decision_type") or "custom").strip()
        horizon_years = max(1, min(int(payload.get("horizon_years", 10) or 10), 40))
        expected_return_pct = float(payload.get("expected_return_pct", 10.0) or 10.0)
        risk_profile = str(payload.get("risk_profile") or "moderate").strip().lower()
        user_goal = str(payload.get("user_goal") or "").strip()[:200]
        currency = str(payload.get("currency") or "â‚¹").strip()[:5]

        option_a = self._parse_option(payload.get("option_a", {}), "Option A")
        option_b = self._parse_option(payload.get("option_b", {}), "Option B")

        comparison = self.comparison_engine.compare(
            option_a=option_a,
            option_b=option_b,
            horizon_years=horizon_years,
            expected_return_pct=expected_return_pct,
        )
        recommendation = self.ai_engine.generate_recommendation(
            decision_type=decision_type,
            comparison=comparison,
            risk_profile=risk_profile,
            user_goal=user_goal,
            currency=currency,
        )

        return {
            "decision_type": decision_type,
            "inputs": {
                "horizon_years": horizon_years,
                "expected_return_pct": expected_return_pct,
                "risk_profile": risk_profile,
                "user_goal": user_goal,
                "option_a": asdict(option_a),
                "option_b": asdict(option_b),
            },
            "comparison": comparison,
            "recommendation": recommendation,
        }
