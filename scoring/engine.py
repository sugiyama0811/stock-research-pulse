"""
PULSE Scoring Engine

Combines all four sub-scores into a final 0–10 score.
Also applies the market regime cap (bear markets = max 6/10).
"""

from config import MARKET_REGIME, REPORT
from analysis.fundamentals import score_fundamentals
from analysis.catalyst import score_catalyst
from analysis.sector import score_sector_and_market
from analysis.technical import score_technical


# Max points per category
MAX_SCORES = {
    "fundamentals": 40.0,
    "catalyst":     30.0,
    "sector":       20.0,
    "technical":    10.0,
}
TOTAL_MAX = sum(MAX_SCORES.values())  # 100


def score_stock(data: dict, market_context: dict = None) -> dict:
    """
    Run all four scorers and return a complete PULSE result.

    Returns {
        'symbol':        str,
        'name':          str,
        'score':         float (0–10),
        'raw_score':     float (0–100),
        'grade':         str  (A/B/C/D/F),
        'fundamentals':  dict,
        'catalyst':      dict,
        'sector':        dict,
        'technical':     dict,
        'market_regime': str,
        'investment_thesis': str,
        'key_risks':         list,
        'entry_zone':        str,
        'horizon':           str,
        'confidence':        str,
    }
    """
    symbol = data.get("symbol", "?")
    info   = data.get("info", {})
    name   = info.get("longName") or info.get("shortName") or symbol

    fund = score_fundamentals(data)
    cat  = score_catalyst(data)
    sec  = score_sector_and_market(data, market_data=market_context)
    tech = score_technical(data)

    raw = fund["total"] + cat["total"] + sec["total"] + tech["total"]
    normalized = (raw / TOTAL_MAX) * 10.0

    # Apply bear market cap
    regime = sec.get("market_regime", "Unknown")
    if "Bear" in regime:
        normalized = min(normalized, MARKET_REGIME["bear_score_cap"])

    grade      = _grade(normalized)
    thesis     = _build_thesis(symbol, name, normalized, fund, cat, sec, tech)
    risks      = _identify_risks(fund, cat, sec, tech, info)
    confidence = _confidence_level(fund, cat, sec, normalized)
    horizon    = _horizon(cat, fund)

    return {
        "symbol":           symbol,
        "name":             name,
        "score":            round(normalized, 2),
        "raw_score":        round(raw, 1),
        "grade":            grade,
        "fundamentals":     fund,
        "catalyst":         cat,
        "sector":           sec,
        "technical":        tech,
        "market_regime":    regime,
        "investment_thesis": thesis,
        "key_risks":        risks,
        "entry_zone":       tech.get("entry_zone", "Unknown"),
        "horizon":          horizon,
        "confidence":       confidence,
    }


def score_watchlist(watchlist: list, all_data: dict, market_context: dict) -> list:
    """
    Score all tickers in watchlist.
    Returns list of result dicts sorted by score descending.
    Filters out stocks below min_score threshold.
    """
    results = []
    for symbol in watchlist:
        data = all_data.get(symbol)
        if data is None:
            print(f"  [SKIP] {symbol} — no data")
            continue
        try:
            result = score_stock(data, market_context)
            results.append(result)
            print(f"  {symbol:6s}  {result['score']:.1f}/10  {result['grade']}  —  {result['market_regime']}")
        except Exception as e:
            print(f"  [ERROR] {symbol}: {e}")
            continue

    results.sort(key=lambda x: x["score"], reverse=True)
    return results


# ─────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────

def _grade(score: float) -> str:
    if score >= 8.0: return "A"
    if score >= 7.0: return "B+"
    if score >= 6.0: return "B"
    if score >= 5.0: return "C+"
    if score >= 4.0: return "C"
    if score >= 3.0: return "D"
    return "F"


def _build_thesis(symbol, name, score, fund, cat, sec, tech) -> str:
    """Generate a 2–3 sentence investment thesis from the scores."""
    parts = []

    # Fundamental strength
    f_total = fund["total"]
    f_metrics = fund.get("metrics", {})
    rev_g = f_metrics.get("rev_growth_yoy")
    eps_g = f_metrics.get("eps_growth_yoy")

    if f_total >= 32:
        parts.append(
            f"{name} demonstrates exceptional fundamentals"
            + (f" with {rev_g:.0%} revenue growth" if rev_g else "")
            + (f" and {eps_g:.0%} EPS growth" if eps_g else "") + "."
        )
    elif f_total >= 24:
        parts.append(f"{name} has solid fundamentals" + (f" — revenue +{rev_g:.0%} YoY" if rev_g else "") + ".")
    elif f_total >= 16:
        parts.append(f"{name} shows mixed fundamentals — adequate but not exceptional.")
    else:
        parts.append(f"{name}'s fundamentals are currently weak — high-risk investment.")

    # Catalyst
    c_total = cat["total"]
    cats    = cat.get("catalysts", [])
    pos_cats = [c for c in cats if c.get("direction") == "positive"]
    if c_total >= 20 and pos_cats:
        parts.append(f"Key catalyst: {pos_cats[0]['description']}.")
    elif c_total >= 12 and pos_cats:
        parts.append(f"Catalyst support: {pos_cats[0]['description']}.")
    elif c_total < 10:
        parts.append("Weak catalyst picture — no clear near-term driver.")

    # Sector/Market
    regime  = sec.get("market_regime", "")
    sector  = sec.get("metrics", {}).get("sector", "")
    rs_3m   = sec.get("metrics", {}).get("sector_rs_3m")
    if rs_3m and rs_3m >= 0.03:
        parts.append(f"{sector} sector is leading the market (+{rs_3m:.0%} vs SPY, 3mo).")
    elif rs_3m and rs_3m <= -0.03:
        parts.append(f"Headwind: {sector} sector lagging market ({rs_3m:+.0%} vs SPY, 3mo).")

    return " ".join(parts) if parts else f"Score: {score:.1f}/10 — review sub-scores for details."


def _identify_risks(fund, cat, sec, tech, info) -> list:
    risks = []
    f_m = fund.get("metrics", {})
    t_m = tech.get("metrics", {})

    # Valuation risk
    pe = info.get("trailingPE")
    if pe and pe > 60:
        risks.append(f"Valuation risk: P/E of {pe:.0f}x leaves little room for error — any miss could trigger a sharp drawdown")

    # Debt risk
    de = f_m.get("debt_equity")
    if de and de > 1.5:
        risks.append(f"High leverage (D/E {de:.1f}) — rate-sensitive; rising rates increase refinancing risk")

    # Margin risk
    gross_m = f_m.get("gross_margin")
    if gross_m and gross_m < 0.30:
        risks.append("Thin gross margins make earnings very sensitive to input cost inflation")

    # Concentration / sector risk
    sector = sec.get("metrics", {}).get("sector", "")
    if sector in ["Technology", "Communication Services"]:
        risks.append("Tech sector concentration — regulatory risk and multiple compression during rate rises")

    # Market regime risk
    regime = sec.get("market_regime", "")
    if "Bear" in regime or "Correction" in regime:
        risks.append(f"Adverse market regime ({regime}) — even quality stocks can be dragged down in a bear market")

    # Technical risk
    range_pos = t_m.get("52w_range_position")
    if range_pos and range_pos < 0.30:
        risks.append("Price near 52-week low — may indicate fundamental deterioration not yet reflected in estimates")

    if not risks:
        risks.append("No major structural risks identified — but no stock is risk-free; always size positions appropriately")

    return risks[:4]  # cap at 4 most important


def _confidence_level(fund, cat, sec, score) -> str:
    """
    Confidence is separate from score — it reflects data quality and conviction.
    High score + lots of data = High confidence.
    High score + sparse data = Medium confidence.
    """
    data_points = 0
    if fund.get("metrics", {}).get("rev_growth_yoy") is not None: data_points += 1
    if fund.get("metrics", {}).get("eps_growth_yoy") is not None: data_points += 1
    if fund.get("metrics", {}).get("roe")            is not None: data_points += 1
    if cat.get("metrics",  {}).get("last_eps_beat_pct") is not None: data_points += 1
    if cat.get("metrics",  {}).get("n_analysts", 0) >= 5: data_points += 1
    if sec.get("metrics",  {}).get("sector_rs_3m")  is not None: data_points += 1

    if score >= 7.0 and data_points >= 5: return "High"
    if score >= 6.0 and data_points >= 3: return "Medium-High"
    if score >= 5.0 and data_points >= 2: return "Medium"
    if data_points < 2:                   return "Low (sparse data)"
    return "Medium-Low"


def _horizon(cat, fund) -> str:
    """Suggest holding horizon based on catalyst and fundamental profile."""
    c_metrics = cat.get("metrics", {})
    implied_g = c_metrics.get("implied_eps_growth_fwd", 0) or 0

    cats = cat.get("catalysts", [])
    has_lt_cat = any(c.get("horizon") == "medium-term" for c in cats)
    has_st_cat = any(c.get("horizon") == "short-term"  for c in cats)

    if implied_g >= 0.25 and has_lt_cat:
        return "Medium-term (2–6 months)"
    if has_st_cat and not has_lt_cat:
        return "Short-term (2–6 weeks)"
    return "Medium-term (4–12 weeks)"
