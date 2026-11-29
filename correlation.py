"""Correlation Guard (George, 4 Nov 2026): pure-code (no AI).

Before opening a new trade, checks whether the proposed instrument is highly correlated
with existing open positions.  Returns a warning string when correlated, None when clear.

Also provides a summary of the current portfolio's diversification by known groups.
"""

# ------------------------------------------------------------------ correlation groups

# Forex: USD-direction trades
USD_PAIRS = {"EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDCHF", "USDJPY", "USDCAD"}
EUR_PAIRS = {"EURUSD", "EURGBP", "EURCHF", "EURJPY", "EURCAD"}

# Commodities: metals move together; energy moves together
METALS = {"GOLD", "SILVER", "PLATINUM", "Copper"}
ENERGY = {"OIL", "NatGas", "BRENT"}

# Crypto majors
CRYPTO_MAJORS = {"BTC", "ETH", "XRP", "BNB", "SOL"}

# Asia tech: TSMC, Samsung, etc. move together
ASIA_TECH = {"TSM", "2330.TW", "005930.KS"}

# Named lookup: group_name -> set of symbols
GROUPS = {
    "USD pairs":     USD_PAIRS,
    "EUR pairs":     EUR_PAIRS,
    "metals":        METALS,
    "energy":        ENERGY,
    "crypto majors": CRYPTO_MAJORS,
    "Asia tech":     ASIA_TECH,
}

# How many same-direction positions in a group trigger a warning
CORR_THRESHOLD = 2


def _groups_for(symbol):
    """Return list of (group_name, group_set) the symbol belongs to."""
    sym_up = symbol.upper()
    result = []
    for name, members in GROUPS.items():
        if symbol in members or sym_up in {m.upper() for m in members}:
            result.append((name, members))
    return result


def check(new_symbol, new_side, open_positions):
    """Return (correlated_symbols, warning_str | None).

    correlated_symbols : list of open-position symbols that move with new_symbol.
    warning_str        : human-readable warning for the CIO, or None if no significant
                         correlation risk.

    open_positions is the same list/dict the CIO receives: each entry must have
    'symbol' and 'side' keys (and optionally 'asset_class').
    """
    # Normalise open_positions to a list of dicts
    if isinstance(open_positions, dict):
        pos_list = list(open_positions.values())
    else:
        pos_list = list(open_positions)

    warnings = []
    all_correlated = []

    # 1. Group correlation: same group, same direction
    my_groups = _groups_for(new_symbol)
    for group_name, members in my_groups:
        same_dir = [
            p["symbol"] for p in pos_list
            if p.get("symbol") != new_symbol
            and p.get("side") == new_side
            and (p["symbol"] in members or p["symbol"].upper() in {m.upper() for m in members})
        ]
        if len(same_dir) >= CORR_THRESHOLD:
            warnings.append(
                f"{group_name} already has {len(same_dir)} correlated "
                f"{new_side} position{'s' if len(same_dir) != 1 else ''}: "
                + ", ".join(same_dir)
            )
        all_correlated.extend(s for s in same_dir if s not in all_correlated)

    # 2. Asset-class concentration: >50 % of portfolio in same asset class as the new trade
    new_asset_class = None
    for p in pos_list:
        if p.get("symbol") == new_symbol:
            new_asset_class = p.get("asset_class")
            break
    # Fall back: derive asset class from new_symbol if it is already in an open position
    # (the caller may pass the new trade's asset_class inside open_positions or we skip)
    if new_asset_class is None:
        # Try to find from GROUPS which broad class applies
        for group_name, members in my_groups:
            if group_name in ("USD pairs", "EUR pairs"):
                new_asset_class = "forex"
                break
            if group_name in ("metals", "energy"):
                new_asset_class = "commodity"
                break
            if group_name == "crypto majors":
                new_asset_class = "crypto"
                break
            if group_name == "Asia tech":
                new_asset_class = "stock"
                break

    if new_asset_class:
        same_class = [p for p in pos_list if p.get("asset_class") == new_asset_class]
        total_positions = len(pos_list)
        if total_positions > 0 and len(same_class) / total_positions > 0.5:
            warnings.append(
                f"over 50% of open positions are already in {new_asset_class} "
                f"({len(same_class)} of {total_positions}); adding {new_symbol} increases concentration"
            )

    if not warnings:
        return all_correlated, None

    warning_str = "CORRELATION WARNING for " + new_symbol + " (" + new_side + "): " + "; ".join(warnings) + "."
    return all_correlated, warning_str


def summary(open_positions):
    """Return {group_name: {"long": count, "short": count}} for portfolio diversification view.

    Symbols that belong to no known group are omitted.
    """
    if isinstance(open_positions, dict):
        pos_list = list(open_positions.values())
    else:
        pos_list = list(open_positions)

    out = {}
    for p in pos_list:
        sym = p.get("symbol", "")
        side = p.get("side", "long")
        for group_name, members in GROUPS.items():
            if sym in members or sym.upper() in {m.upper() for m in members}:
                g = out.setdefault(group_name, {"long": 0, "short": 0})
                if side in g:
                    g[side] += 1
    return out
