"""
tests/test_risk.py
Unit tests for the RiskGuardian risk gate logic.
Uses the real RiskGuardianAgent interface (AgentState-based).
"""
import pytest
from core.state import AgentState, OptionPosition
from core.config import Config, RiskLimits
from agents.risk_guardian import RiskGuardianAgent


# ---------------------------------------------------------------------------
# Minimal stub order types so the tests run without importing heavy strategy
# modules that require external deps (ib_insync, etc.)
# ---------------------------------------------------------------------------

class _Leg:
    """Stub option leg with just the fields RiskGuardianAgent._estimate_order_delta needs."""
    def __init__(self, side: str, delta_target: float, qty: int = 1):
        self.side = side
        self.delta_target = delta_target
        self.qty = qty


class _StubOrder:
    """Minimal stub order passed to RiskGuardianAgent.evaluate()."""
    def __init__(self, legs):
        self.legs = legs


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def state():
    s = AgentState()
    s.equity = 100_000.0
    s.buying_power = 100_000.0
    s.starting_balance = 100_000.0
    s.daily_pnl = 0.0
    # portfolio_delta is a @property computed from s.positions — leave positions
    # empty so it naturally evaluates to 0.0; do NOT assign directly.
    s.trading_halted = False
    return s


@pytest.fixture
def guardian(state):
    """RiskGuardianAgent takes AgentState, not a config object."""
    return RiskGuardianAgent(state)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _neutral_order():
    """A tiny delta-neutral stub order (net delta ~0)."""
    return _StubOrder(legs=[_Leg("buy", 0.01, 1), _Leg("sell", 0.01, 1)])


def _run(guardian, order, cost):
    """Run the async evaluate() call synchronously."""
    import asyncio
    return asyncio.get_event_loop().run_until_complete(guardian.evaluate(order, cost))


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_daily_loss_limit(guardian, state):
    """Daily P&L breaching 3% limit should halt trading and block the order."""
    state.daily_pnl = -3_500.0  # 3.5% of 100k — above the 3% limit
    decision = _run(guardian, _neutral_order(), estimated_cost=1_000)
    assert not decision.allowed
    assert "Daily" in decision.reason or "loss" in decision.reason.lower()
    assert state.trading_halted


def test_max_position_size(guardian, state):
    """Order costing more than 5% of equity should be blocked."""
    # 5% of 100k = $5,000; try $6,000
    decision = _run(guardian, _neutral_order(), estimated_cost=6_000)
    assert not decision.allowed
    assert "Position size" in decision.reason or "position" in decision.reason.lower()


def test_portfolio_delta_limit(guardian, state):
    """Adding +0.25 delta to a flat book (limit 0.20) should be blocked."""
    # portfolio_delta is computed from positions (empty → 0.0)
    # Push a large-delta directional order to trip the gate
    order = _StubOrder(legs=[_Leg("buy", 0.25, 1)])
    decision = _run(guardian, order, estimated_cost=1_000)
    assert not decision.allowed
    assert "delta" in decision.reason.lower()


def test_successful_order(guardian, state):
    """Small, delta-neutral order well within all limits should pass."""
    decision = _run(guardian, _neutral_order(), estimated_cost=1_000)
    assert decision.allowed


def test_config_aliases():
    """Config and RiskLimits must be importable as aliases from core.config."""
    cfg = Config()
    limits = RiskLimits()
    assert hasattr(cfg, "risk")
    assert hasattr(limits, "max_position_pct")
