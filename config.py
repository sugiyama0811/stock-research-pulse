"""
PULSE System Configuration
Modify the watchlist and thresholds to match your investing style.
"""

# ─────────────────────────────────────────────────────────────
# WATCHLIST
# Add or remove tickers. The system scores all of them and ranks.
# ─────────────────────────────────────────────────────────────
WATCHLIST = [
    # Mega-cap tech / AI
    "NVDA", "MSFT", "AAPL", "META", "GOOGL", "AMZN",
    # High-growth
    "TSLA", "PLTR", "SNOW", "CRWD", "NET", "DDOG",
    # Semis
    "AMD", "AVGO", "AMAT", "ASML",
    # Other sectors
    "LLY", "UNH", "JPM", "GS",
]

# ─────────────────────────────────────────────────────────────
# SECTOR ETFs — used to measure sector strength vs SPY
# ─────────────────────────────────────────────────────────────
SECTOR_ETFS = {
    "Technology":       "XLK",
    "Healthcare":       "XLV",
    "Financials":       "XLF",
    "Energy":           "XLE",
    "Industrials":      "XLI",
    "Consumer Disc":    "XLY",
    "Consumer Staples": "XLP",
    "Materials":        "XLB",
    "Utilities":        "XLU",
    "Real Estate":      "XLRE",
    "Communication":    "XLC",
}

BENCHMARK = "SPY"

# ─────────────────────────────────────────────────────────────
# SCORING THRESHOLDS
# These mirror CAN SLIM criteria adapted for modern markets.
# ─────────────────────────────────────────────────────────────
SCORING = {
    # Fundamentals (40 pts total)
    "rev_growth": {
        "excellent": 0.30,   # >30% YoY = full score
        "good":      0.15,   # 15-30%
        "ok":        0.05,   # 5-15%
    },
    "eps_growth": {
        "excellent": 0.25,   # >25% YoY = full score (CAN SLIM threshold)
        "good":      0.10,
        "ok":        0.00,
    },
    "gross_margin_min": 0.40,       # Below this is a yellow flag
    "roe_thresholds": {
        "excellent": 0.20,   # >20% ROE
        "good":      0.10,
    },
    "debt_equity_max": 1.5,         # D/E above this reduces score

    # Catalyst (30 pts total)
    "earnings_beat_min": 0.03,      # Beat by >3% = meaningful
    "earnings_beat_strong": 0.10,   # Beat by >10% = strong
    "upgrade_weight": 2.0,          # Upgrades count more than downgrades
    "news_lookback_days": 14,       # Days to look back for news

    # Technical (10 pts total)
    "ma_short": 50,
    "ma_long":  200,
    "rs_lookback_days": 63,         # ~3 months relative strength
}

# ─────────────────────────────────────────────────────────────
# REPORT SETTINGS
# ─────────────────────────────────────────────────────────────
REPORT = {
    "top_n": 10,                    # How many stocks in the weekly report
    "min_score": 4.0,               # Don't show stocks below this score
    "output_dir": "output",
}

# ─────────────────────────────────────────────────────────────
# MARKET REGIME
# Used to scale the entire scoring — don't fight the tape.
# ─────────────────────────────────────────────────────────────
MARKET_REGIME = {
    "bull_threshold":  0.05,        # SPY >5% above 200MA = bull
    "bear_threshold": -0.05,        # SPY >5% below 200MA = bear
    # In bear regime, max score is capped at 6/10 as a risk filter
    "bear_score_cap": 6.0,
}
