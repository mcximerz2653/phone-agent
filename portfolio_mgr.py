"""Portfolio Manager (George, 4 Nov 2026): every cycle it looks at the whole portfolio
and sets a one-sentence directive for the CIO: where to deploy capital, what is
overweight, what is underweight.  The CIO reads this before each decision.
"""
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone

from .agents import COMMON, S, STR, NUM, LUNA

# ------------------------------------------------------------------ schema & prompt

PM_SCHEMA = S({
    "priority_markets": {"type": "array", "items": STR},
    "underweight":      {"type": "array", "items": STR},
    "overweight":       {"type": "array", "items": STR},
    "directive":        STR,
    "reasons":          STR,
})

P_PM_PORT = COMMON + (
    " You are the PORTFOLIO MANAGER. Your job is to ensure the trading portfolio is fully deployed and diversified "
    "at all times. The owner has mandated 100% capital utilisation — idle cash is a failure. "
    "Look at the current allocation across markets. Identify where capital is underdeployed (too much cash sitting "
    "idle) and where there is dangerous concentration (too much in one market or direction). "
    "Set priority_markets (best opportunities by winning history and current momentum, best first), "
    "underweight (markets needing more capital), and overweight (markets to reduce). "
    "Write a one-sentence directive the CIO will read before every decision this cycle. "
    "Be aggressive about deployment — a moderate trade in a good market beats idle cash.")


# ------------------------------------------------------------------ input builder

def pm_input(ledger, settings, market_context, testlab_results):
    """Build the payload dict the Portfolio Manager LLM receives."""
    positions = ledger.positions()
    total_value = ledger.total_value()
    account = ledger.account()
    available_cash = account["cash"]
    available_pct = round(available_cash / total_value, 4) if total_value else 0.0

    open_positions = []
    allocation = {}
    for sym, p in positions.items():
        value_usd = p["units"] * p["last_price"]
        pnl_usd = p["units"] * (p["last_price"] - p["avg_price"])
        pnl_pct = round(pnl_usd / (abs(p["units"]) * p["avg_price"]), 4) if p["avg_price"] else 0.0
        ac = p.get("asset_class") or "other"
        grp = p.get("grp") or ""
        side = "long" if p["units"] > 0 else "short"
        open_positions.append({
            "symbol": sym, "asset_class": ac, "group": grp, "side": side,
            "value_usd": round(value_usd, 2), "pnl_usd": round(pnl_usd, 2), "pnl_pct": pnl_pct,
        })
        a = allocation.setdefault(ac, {"invested_usd": 0.0, "pct_of_portfolio": 0.0, "positions": 0})
        a["invested_usd"] = round(a["invested_usd"] + abs(value_usd), 2)
        a["positions"] += 1

    for ac, a in allocation.items():
        a["pct_of_portfolio"] = round(a["invested_usd"] / total_value, 4) if total_value else 0.0

    # Winning / losing markets from closed P&L over the last 14 days
    since = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()
    pnl_by_market = {}
    for r in ledger.db.execute(
            "SELECT c.pnl, o.asset_class FROM closed_trades c "
            "LEFT JOIN (SELECT symbol, MAX(asset_class) asset_class FROM orders GROUP BY symbol) o "
            "USING(symbol) WHERE c.closed_at >= ?", (since,)):
        ac = r["asset_class"] or "other"
        pnl_by_market[ac] = round(pnl_by_market.get(ac, 0.0) + r["pnl"], 2)

    winning_markets = [ac for ac, pnl in pnl_by_market.items() if pnl > 0]
    losing_markets  = [ac for ac, pnl in pnl_by_market.items() if pnl < 0]

    # history_test keyed "market side" -> {win_rate, avg_r, ...}
    history_test = {}
    if testlab_results:
        history_test = {k: {"win_rate": v.get("win_rate"), "avg_r": v.get("avg_r")}
                        for k, v in testlab_results.items()}

    return {
        "total_value":          round(total_value, 2),
        "available_cash":       round(available_cash, 2),
        "available_pct":        available_pct,
        "open_positions":       open_positions,
        "allocation_by_market": allocation,
        "winning_markets":      winning_markets,
        "losing_markets":       losing_markets,
        "history_test":         history_test,
        "mandate":              "Deploy 100% of allocated funds across diverse positions at all times.",
    }


# ------------------------------------------------------------------ state helpers

DIRECTIVE_PATH = "/opt/hf/state/portfolio_directive.json"


def save_directive(result, path=DIRECTIVE_PATH):
    """Persist the Portfolio Manager's output with a timestamp."""
    payload = dict(result, saved_at=datetime.now(timezone.utc).isoformat())
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d)
    with os.fdopen(fd, "w") as f:
        json.dump(payload, f, indent=2)
    os.replace(tmp, path)
    return payload


def directive_text(path=DIRECTIVE_PATH):
    """Return the directive string saved by the last Portfolio Manager run, or empty string.

    Returned format:  "<directive> [PM <timestamp>, priority: <markets>]"
    The CIO appends this to its context so it can read the latest portfolio mandate.
    """
    try:
        with open(path) as f:
            d = json.load(f)
        directive = str(d.get("directive", "")).strip()
        if not directive:
            return ""
        priority = ", ".join(d.get("priority_markets") or [])
        saved = str(d.get("saved_at", ""))[:16]
        suffix = f" [PM {saved}, priority: {priority}]" if priority else f" [PM {saved}]"
        return directive + suffix
    except (OSError, ValueError, KeyError):
        return ""


# ------------------------------------------------------------------ robot class

class PortfolioManager:
    """Wraps the Portfolio Manager LLM call.  Instantiated once by the orchestrator."""

    def __init__(self, committee, ledger, runtime, logger):
        self.committee = committee   # hf.agents.Committee (owns .llm)
        self.l = ledger
        self.rt = runtime
        self.logger = logger         # any object with .audit(actor, event, detail)

    def run(self, settings, market_context, testlab_results, run_id=None):
        """Call the LLM, save the directive, and return the full result dict."""
        import uuid
        run_id = run_id or f"portfolio-mgr-{uuid.uuid4().hex[:8]}"
        payload = pm_input(self.l, settings, market_context, testlab_results)
        result = self.committee.llm.call(
            "portfolio_manager", LUNA, P_PM_PORT, payload, PM_SCHEMA, "low", 3000, run_id)
        saved = save_directive(result)
        self.logger.audit("portfolio_manager", "directive_set", {
            "directive":        str(result.get("directive", ""))[:300],
            "priority_markets": result.get("priority_markets"),
            "underweight":      result.get("underweight"),
            "overweight":       result.get("overweight"),
        })
        return saved
