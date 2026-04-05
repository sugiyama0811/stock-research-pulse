"""
Fundamental Analysis Scorer — 40 points total

Breakdown:
  Revenue growth    0–10 pts   (YoY TTM vs prior year)
  EPS growth        0–10 pts   (YoY, CAN SLIM ≥25% threshold)
  Profitability     0–10 pts   (gross margin + operating margin + ROE)
  Balance sheet     0–10 pts   (D/E ratio, current ratio, FCF)
"""

import numpy as np
from data.fetcher import safe_get, pct_change_safe
from config import SCORING


def score_fundamentals(data: dict) -> dict:
    """
    Returns {
        'total': float (0–40),
        'breakdown': dict,
        'metrics': dict,   ← raw numbers for the report
        'flags': list,     ← notable positives / warnings
    }
    """
    info    = data.get("info", {})
    income_a = data.get("income_a")
    income_q = data.get("income_q")
    balance  = data.get("balance_sheet")

    breakdown = {}
    metrics   = {}
    flags     = []

    # ── 1. REVENUE GROWTH (0–10) ─────────────────────────────
    rev_score, rev_growth, rev_note = _score_revenue(info, income_a, income_q)
    breakdown["revenue_growth"] = rev_score
    metrics["rev_growth_yoy"]   = rev_growth
    if rev_note:
        flags.append(rev_note)

    # ── 2. EPS GROWTH (0–10) ─────────────────────────────────
    eps_score, eps_growth, eps_note = _score_eps(info, income_a, income_q)
    breakdown["eps_growth"] = eps_score
    metrics["eps_growth_yoy"] = eps_growth
    if eps_note:
        flags.append(eps_note)

    # ── 3. PROFITABILITY (0–10) ───────────────────────────────
    prof_score, gross_m, oper_m, roe, prof_notes = _score_profitability(info, income_a)
    breakdown["profitability"] = prof_score
    metrics["gross_margin"]    = gross_m
    metrics["operating_margin"]= oper_m
    metrics["roe"]             = roe
    flags.extend(prof_notes)

    # ── 4. BALANCE SHEET (0–10) ───────────────────────────────
    bs_score, de_ratio, curr_ratio, fcf, bs_notes = _score_balance_sheet(info, balance, data.get("cashflow"))
    breakdown["balance_sheet"]  = bs_score
    metrics["debt_equity"]      = de_ratio
    metrics["current_ratio"]    = curr_ratio
    metrics["free_cash_flow"]   = fcf
    flags.extend(bs_notes)

    total = sum(breakdown.values())

    return {
        "total":     round(total, 2),
        "breakdown": breakdown,
        "metrics":   metrics,
        "flags":     flags,
    }


# ─────────────────────────────────────────────────────────────
# Sub-scorers
# ─────────────────────────────────────────────────────────────

def _score_revenue(info, income_a, income_q) -> tuple:
    cfg = SCORING["rev_growth"]
    note = None

    # Try yfinance info keys first (TTM data)
    rev_ttm  = safe_get(info, "totalRevenue", "revenue")
    rev_prev = None

    # Try annual income statement for prior year
    if income_a is not None and not income_a.empty:
        try:
            rev_row = None
            for key in ["Total Revenue", "Revenue"]:
                if key in income_a.index:
                    rev_row = income_a.loc[key]
                    break
            if rev_row is not None and len(rev_row) >= 2:
                cols = rev_row.sort_index(ascending=False)
                if rev_ttm is None:
                    rev_ttm  = float(cols.iloc[0])
                rev_prev = float(cols.iloc[1])
        except Exception:
            pass

    growth = pct_change_safe(rev_ttm, rev_prev) if rev_ttm and rev_prev else None

    if growth is None:
        return 5.0, None, None   # No data → neutral 5

    if growth >= cfg["excellent"]:
        score = 10.0
        note  = f"Revenue growing {growth:.0%} YoY — excellent (CAN SLIM threshold met)"
    elif growth >= cfg["good"]:
        score = 7.0
        note  = f"Revenue growing {growth:.0%} YoY — solid"
    elif growth >= cfg["ok"]:
        score = 4.0
    elif growth >= 0:
        score = 2.0
        note  = f"Revenue growth only {growth:.0%} YoY — slow"
    else:
        score = 0.0
        note  = f"Revenue declining {growth:.0%} YoY — red flag"

    return score, growth, note


def _score_eps(info, income_a, income_q) -> tuple:
    cfg  = SCORING["eps_growth"]
    note = None

    eps_ttm  = safe_get(info, "trailingEps", "epsTrailingTwelveMonths")
    eps_fwd  = safe_get(info, "forwardEps",  "epsForwardAnnual")
    pe_trail = safe_get(info, "trailingPE")
    pe_fwd   = safe_get(info, "forwardPE")

    # YoY EPS growth from income statement
    growth = None
    if income_a is not None and not income_a.empty:
        try:
            for key in ["Basic EPS", "Diluted EPS", "EPS"]:
                if key in income_a.index:
                    row  = income_a.loc[key].sort_index(ascending=False)
                    if len(row) >= 2:
                        growth = pct_change_safe(float(row.iloc[0]), float(row.iloc[1]))
                    break
        except Exception:
            pass

    # Fall back to PE-implied growth
    if growth is None and pe_trail and pe_fwd and pe_trail > 0 and pe_fwd > 0:
        # Implied growth = trailing/forward P/E - 1
        growth = (pe_trail / pe_fwd) - 1

    if growth is None:
        return 5.0, None, None

    if growth >= cfg["excellent"]:
        score = 10.0
        note  = f"EPS growing {growth:.0%} YoY — exceeds CAN SLIM 25% threshold"
    elif growth >= cfg["good"]:
        score = 7.0
        note  = f"EPS growing {growth:.0%} YoY — good"
    elif growth >= cfg["ok"]:
        score = 4.0
    elif growth >= 0:
        score = 2.0
        note  = f"EPS growth weak at {growth:.0%}"
    else:
        score = 0.0
        note  = f"EPS declining {growth:.0%} — negative earnings trend"

    return score, growth, note


def _score_profitability(info, income_a) -> tuple:
    notes = []
    pts   = 0.0

    # Gross margin (0–4 pts)
    gross_m = safe_get(info, "grossMargins", "grossProfitMargins")
    if gross_m is not None:
        if gross_m >= 0.60:
            pts += 4.0
            notes.append(f"Exceptional gross margin {gross_m:.0%} — high moat business")
        elif gross_m >= SCORING["gross_margin_min"]:
            pts += 2.5
        elif gross_m >= 0.20:
            pts += 1.0
            notes.append(f"Thin gross margin {gross_m:.0%} — watch for compression")
        else:
            notes.append(f"Very low gross margin {gross_m:.0%} — commodity-like business")
    else:
        pts += 2.0  # neutral if unknown

    # Operating margin (0–3 pts)
    oper_m = safe_get(info, "operatingMargins", "ebitdaMargins")
    if oper_m is not None:
        if oper_m >= 0.25:
            pts += 3.0
        elif oper_m >= 0.10:
            pts += 2.0
        elif oper_m >= 0.0:
            pts += 1.0
        else:
            notes.append(f"Operating at a loss — operating margin {oper_m:.0%}")
    else:
        pts += 1.5

    # ROE (0–3 pts)
    roe = safe_get(info, "returnOnEquity")
    if roe is not None:
        if roe >= SCORING["roe_thresholds"]["excellent"]:
            pts += 3.0
            notes.append(f"High ROE {roe:.0%} — efficient capital use")
        elif roe >= SCORING["roe_thresholds"]["good"]:
            pts += 2.0
        elif roe >= 0:
            pts += 1.0
        else:
            notes.append(f"Negative ROE {roe:.0%}")
    else:
        pts += 1.5

    return min(pts, 10.0), gross_m, oper_m, roe, notes


def _score_balance_sheet(info, balance, cashflow) -> tuple:
    notes  = []
    pts    = 0.0

    # Debt-to-equity (0–4 pts)
    de = safe_get(info, "debtToEquity")
    if de is not None:
        de = de / 100 if de > 10 else de  # yfinance sometimes returns as percentage
        if de <= 0.3:
            pts += 4.0
            notes.append(f"Very low debt (D/E {de:.1f}) — strong balance sheet")
        elif de <= 0.8:
            pts += 3.0
        elif de <= SCORING["debt_equity_max"]:
            pts += 2.0
        else:
            pts += 0.5
            notes.append(f"High debt (D/E {de:.1f}) — monitor if rates rise")
    else:
        pts += 2.0

    # Current ratio (0–3 pts)
    curr = safe_get(info, "currentRatio")
    if curr is not None:
        if curr >= 2.0:
            pts += 3.0
        elif curr >= 1.2:
            pts += 2.0
        elif curr >= 1.0:
            pts += 1.0
        else:
            notes.append(f"Current ratio {curr:.1f} below 1 — liquidity risk")
    else:
        pts += 1.5

    # Free cash flow yield (0–3 pts)
    fcf = safe_get(info, "freeCashflow")
    mkt_cap = safe_get(info, "marketCap")
    fcf_yield = None
    if fcf and mkt_cap and mkt_cap > 0:
        fcf_yield = fcf / mkt_cap
        if fcf_yield >= 0.05:
            pts += 3.0
            notes.append(f"Strong FCF yield {fcf_yield:.1%}")
        elif fcf_yield >= 0.02:
            pts += 2.0
        elif fcf_yield >= 0.0:
            pts += 1.0
        else:
            notes.append(f"Negative free cash flow — burning cash")
    else:
        pts += 1.5

    return min(pts, 10.0), de, curr, fcf, notes
