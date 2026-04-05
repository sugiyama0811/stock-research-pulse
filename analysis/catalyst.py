"""
Catalyst Analysis Scorer — 30 points total

Breakdown:
  Earnings quality      0–15 pts  (beat magnitude, guidance, acceleration)
  Analyst revisions     0–10 pts  (upgrades vs downgrades, estimate trend)
  News sentiment        0–5  pts  (recent news quality classification)
"""

import re
from datetime import datetime, timedelta
from data.fetcher import safe_get
from config import SCORING


# Keywords that suggest positive/negative catalysts
POSITIVE_KEYWORDS = [
    "beat", "exceeded", "raised guidance", "record revenue", "record earnings",
    "acquisition", "partnership", "contract", "award", "approved", "fda",
    "buyback", "dividend", "upgrade", "outperform", "buy rating",
    "ai", "artificial intelligence", "growth", "expansion", "launch",
]
NEGATIVE_KEYWORDS = [
    "miss", "missed", "lowered guidance", "cut", "layoff", "lawsuit",
    "investigation", "downgrade", "underperform", "sell rating",
    "loss", "decline", "headwinds", "warning", "recall", "fine",
]


def score_catalyst(data: dict) -> dict:
    """
    Returns {
        'total': float (0–30),
        'breakdown': dict,
        'metrics': dict,
        'flags': list,
        'catalysts': list,   ← structured catalyst list for report
    }
    """
    info          = data.get("info", {})
    earnings_hist = data.get("earnings_hist")
    recs          = data.get("recommendations")
    news          = data.get("news", [])

    breakdown  = {}
    metrics    = {}
    flags      = []
    catalysts  = []

    # ── 1. EARNINGS QUALITY (0–15) ────────────────────────────
    earn_score, earn_metrics, earn_flags, earn_cats = _score_earnings(info, earnings_hist)
    breakdown["earnings"] = earn_score
    metrics.update(earn_metrics)
    flags.extend(earn_flags)
    catalysts.extend(earn_cats)

    # ── 2. ANALYST REVISIONS (0–10) ───────────────────────────
    rev_score, rev_metrics, rev_flags, rev_cats = _score_analyst_revisions(info, recs)
    breakdown["analyst_revisions"] = rev_score
    metrics.update(rev_metrics)
    flags.extend(rev_flags)
    catalysts.extend(rev_cats)

    # ── 3. NEWS SENTIMENT (0–5) ───────────────────────────────
    news_score, news_cats = _score_news(news)
    breakdown["news"] = news_score
    catalysts.extend(news_cats)

    total = sum(breakdown.values())

    return {
        "total":     round(total, 2),
        "breakdown": breakdown,
        "metrics":   metrics,
        "flags":     flags,
        "catalysts": catalysts,
    }


# ─────────────────────────────────────────────────────────────
# Sub-scorers
# ─────────────────────────────────────────────────────────────

def _score_earnings(info, earnings_hist) -> tuple:
    metrics   = {}
    flags     = []
    catalysts = []
    pts       = 0.0

    cfg = SCORING

    # EPS surprise from info
    eps_actual   = safe_get(info, "epsCurrentYear", "trailingEps")
    eps_estimate = safe_get(info, "epsForwardAnnual")

    # Try earnings history for actual surprise data
    beat_pct  = None
    n_beats   = 0
    n_misses  = 0

    if earnings_hist is not None and not earnings_hist.empty:
        try:
            eh = earnings_hist.copy()
            # yfinance earnings_history columns vary — try common names
            actual_col   = next((c for c in eh.columns if "actual" in c.lower()), None)
            estimate_col = next((c for c in eh.columns if "estimate" in c.lower()), None)

            if actual_col and estimate_col:
                eh = eh.dropna(subset=[actual_col, estimate_col])
                eh = eh[eh[estimate_col] != 0]
                eh["surprise_pct"] = (eh[actual_col] - eh[estimate_col]) / eh[estimate_col].abs()

                recent = eh.tail(4)
                n_beats  = (recent["surprise_pct"] > 0).sum()
                n_misses = (recent["surprise_pct"] <= 0).sum()
                beat_pct = float(recent["surprise_pct"].iloc[-1]) if len(recent) > 0 else None

                metrics["last_eps_beat_pct"] = beat_pct
                metrics["beats_last_4q"]     = int(n_beats)

                # Score for beat consistency
                if n_beats == 4:
                    pts += 5.0
                    flags.append("Beat earnings 4 of last 4 quarters — very consistent")
                    catalysts.append({"type": "Earnings", "description": "Beat EPS 4/4 quarters", "direction": "positive", "horizon": "short-term"})
                elif n_beats == 3:
                    pts += 3.0
                    catalysts.append({"type": "Earnings", "description": "Beat EPS 3/4 quarters", "direction": "positive", "horizon": "short-term"})
                elif n_beats >= 2:
                    pts += 1.5
                elif n_misses >= 3:
                    flags.append("Missed earnings 3+ of last 4 quarters — credibility issue")
                    catalysts.append({"type": "Earnings", "description": "Missing earnings estimates repeatedly", "direction": "negative", "horizon": "short-term"})
        except Exception:
            pass

    # Score most recent beat magnitude
    if beat_pct is not None:
        if beat_pct >= cfg["earnings_beat_strong"]:
            pts += 5.0
            flags.append(f"Massive earnings beat of {beat_pct:.0%} — institutional re-rating likely")
            catalysts.append({"type": "Earnings Beat", "description": f"Beat by {beat_pct:.0%} last quarter", "direction": "positive", "horizon": "short-term"})
        elif beat_pct >= cfg["earnings_beat_min"]:
            pts += 3.0
            catalysts.append({"type": "Earnings Beat", "description": f"Beat by {beat_pct:.0%} last quarter", "direction": "positive", "horizon": "short-term"})
        elif beat_pct < 0:
            pts -= 2.0
            pts = max(pts, 0)
            catalysts.append({"type": "Earnings Miss", "description": f"Missed by {abs(beat_pct):.0%} last quarter", "direction": "negative", "horizon": "short-term"})

    # Forward guidance proxy: forward PE much lower than trailing = raised guidance
    pe_trail = safe_get(info, "trailingPE")
    pe_fwd   = safe_get(info, "forwardPE")
    if pe_trail and pe_fwd and pe_trail > 0 and pe_fwd > 0:
        implied_growth = (pe_trail / pe_fwd) - 1
        metrics["implied_eps_growth_fwd"] = implied_growth
        if implied_growth >= 0.20:
            pts += 5.0
            flags.append(f"Forward earnings expected to grow ~{implied_growth:.0%} — strong guidance signal")
            catalysts.append({"type": "Guidance", "description": f"~{implied_growth:.0%} implied EPS growth forward", "direction": "positive", "horizon": "medium-term"})
        elif implied_growth >= 0.10:
            pts += 3.0
        elif implied_growth < 0:
            pts -= 2.0
            pts = max(pts, 0)
            catalysts.append({"type": "Guidance", "description": "Earnings expected to decline", "direction": "negative", "horizon": "medium-term"})

    return min(pts, 15.0), metrics, flags, catalysts


def _score_analyst_revisions(info, recs) -> tuple:
    metrics   = {}
    flags     = []
    catalysts = []
    pts       = 0.0

    # Analyst recommendation from info
    mean_rec = safe_get(info, "recommendationMean")  # 1=Strong Buy, 5=Strong Sell
    rec_key  = safe_get(info, "recommendationKey", default="")
    n_analysts = safe_get(info, "numberOfAnalystOpinions", default=0)

    metrics["analyst_consensus"] = rec_key
    metrics["analyst_mean_score"] = mean_rec
    metrics["n_analysts"] = n_analysts

    if mean_rec is not None:
        # 1=Strong Buy, 2=Buy, 3=Hold, 4=Underperform, 5=Sell
        if mean_rec <= 1.5:
            pts += 8.0
            flags.append(f"Strong Buy consensus from {n_analysts} analysts")
            catalysts.append({"type": "Analyst", "description": f"Strong Buy — {n_analysts} analysts", "direction": "positive", "horizon": "medium-term"})
        elif mean_rec <= 2.0:
            pts += 6.0
            catalysts.append({"type": "Analyst", "description": f"Buy consensus — {n_analysts} analysts", "direction": "positive", "horizon": "medium-term"})
        elif mean_rec <= 2.5:
            pts += 4.0
        elif mean_rec <= 3.0:
            pts += 2.0
        else:
            flags.append(f"Weak analyst consensus (mean {mean_rec:.1f}/5) — analysts cautious")
            catalysts.append({"type": "Analyst", "description": f"Sell/Underperform consensus", "direction": "negative", "horizon": "medium-term"})

    # Recent upgrades vs downgrades from recommendations history
    if recs is not None and not recs.empty:
        try:
            cutoff = datetime.now() - timedelta(days=90)
            if hasattr(recs.index, 'tz_localize'):
                pass
            recent_recs = recs.copy()
            # Filter recent 90 days if index is date
            if hasattr(recent_recs.index, 'to_pydatetime'):
                try:
                    recent_recs = recent_recs[recent_recs.index.tz_localize(None) >= cutoff]
                except Exception:
                    recent_recs = recent_recs.tail(10)

            if "To Grade" in recent_recs.columns or "toGrade" in recent_recs.columns:
                grade_col = "To Grade" if "To Grade" in recent_recs.columns else "toGrade"
                grade_str = " ".join(recent_recs[grade_col].fillna("").str.lower().tolist())
                upgrades   = sum(1 for w in ["buy", "outperform", "overweight", "strong buy"] if w in grade_str)
                downgrades = sum(1 for w in ["sell", "underperform", "underweight", "reduce"] if w in grade_str)

                metrics["upgrades_90d"]   = upgrades
                metrics["downgrades_90d"] = downgrades

                if upgrades > downgrades + 1:
                    pts += 2.0
                    flags.append(f"{upgrades} analyst upgrades in last 90 days vs {downgrades} downgrades")
                    catalysts.append({"type": "Analyst Upgrade", "description": f"{upgrades} upgrades in 90 days", "direction": "positive", "horizon": "short-term"})
                elif downgrades > upgrades + 1:
                    pts -= 1.0
                    pts = max(pts, 0)
                    catalysts.append({"type": "Analyst Downgrade", "description": f"{downgrades} downgrades in 90 days", "direction": "negative", "horizon": "short-term"})
        except Exception:
            pass

    # Price target upside
    price_target = safe_get(info, "targetMeanPrice")
    current_price = safe_get(info, "currentPrice", "regularMarketPrice")
    if price_target and current_price and current_price > 0:
        upside = (price_target - current_price) / current_price
        metrics["analyst_upside_pct"] = upside
        if upside >= 0.20:
            pts += 0.0  # Already baked into mean rec score — just note it
            flags.append(f"Analyst mean price target implies {upside:.0%} upside")
        elif upside < -0.10:
            flags.append(f"Current price is {abs(upside):.0%} ABOVE analyst mean target — overbought vs estimates")

    return min(pts, 10.0), metrics, flags, catalysts


def _score_news(news: list) -> tuple:
    if not news:
        return 2.5, []  # neutral if no news

    catalysts  = []
    pos_score  = 0
    neg_score  = 0
    cutoff_14d = datetime.now() - timedelta(days=SCORING["news_lookback_days"])

    for item in news:
        title  = item.get("title", "").lower()
        pub_str = item.get("published", "")
        try:
            pub_dt = datetime.strptime(pub_str, "%Y-%m-%d")
            is_recent = pub_dt >= cutoff_14d
        except Exception:
            is_recent = True

        weight = 1.5 if is_recent else 1.0

        pos_hits = sum(1 for kw in POSITIVE_KEYWORDS if kw in title)
        neg_hits = sum(1 for kw in NEGATIVE_KEYWORDS if kw in title)

        pos_score += pos_hits * weight
        neg_score += neg_hits * weight

        if pos_hits > neg_hits and is_recent:
            catalysts.append({
                "type":        "News",
                "description": item["title"][:80],
                "direction":   "positive",
                "horizon":     "short-term",
                "date":        pub_str,
            })
        elif neg_hits > pos_hits and is_recent:
            catalysts.append({
                "type":        "News",
                "description": item["title"][:80],
                "direction":   "negative",
                "horizon":     "short-term",
                "date":        pub_str,
            })

    net = pos_score - neg_score
    if net >= 5:
        score = 5.0
    elif net >= 2:
        score = 3.5
    elif net >= 0:
        score = 2.5
    elif net >= -2:
        score = 1.5
    else:
        score = 0.5

    return score, catalysts[:5]  # cap at 5 news items
