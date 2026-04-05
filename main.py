"""
PULSE — AI-Powered Stock Investment Research System
CAN SLIM + Earnings Revision Hybrid Model

Usage:
  python main.py                    # Score full watchlist
  python main.py AAPL NVDA TSLA     # Score specific tickers only
  python main.py --top 5            # Show only top 5 results
"""

import sys
import time
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn

from config import WATCHLIST, REPORT
from data.fetcher import get_ticker_data
from analysis.sector import fetch_market_context
from scoring.engine import score_watchlist
from reports.weekly_report import print_weekly_report

console = Console()


def main():
    # ── Parse CLI args ────────────────────────────────────────
    args     = sys.argv[1:]
    top_n    = REPORT["top_n"]
    watchlist = WATCHLIST[:]

    if "--top" in args:
        idx = args.index("--top")
        try:
            top_n = int(args[idx + 1])
            args.pop(idx + 1)
            args.pop(idx)
        except (IndexError, ValueError):
            pass

    # If specific tickers passed as args, use those
    ticker_args = [a for a in args if not a.startswith("--")]
    if ticker_args:
        watchlist = [t.upper() for t in ticker_args]

    console.print()
    console.print("[bold blue]PULSE Investment Research System[/bold blue]")
    console.print("[dim]CAN SLIM + Earnings Revision Hybrid[/dim]")
    console.print()

    # ── Step 1: Fetch market context (SPY + sector ETFs) ──────
    console.print("[bold]Step 1/3[/bold]  Fetching market context...")
    t0 = time.time()
    market_context = fetch_market_context()
    console.print(f"  [green]Done[/green] ({time.time()-t0:.1f}s)  —  {len(market_context)} symbols loaded")
    console.print()

    # ── Step 2: Fetch ticker data ──────────────────────────────
    console.print(f"[bold]Step 2/3[/bold]  Fetching data for {len(watchlist)} stocks...")
    all_data = {}

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        console=console,
    ) as progress:
        task = progress.add_task("Fetching...", total=len(watchlist))
        for symbol in watchlist:
            progress.update(task, description=f"  {symbol}")
            data = get_ticker_data(symbol)
            if data:
                all_data[symbol] = data
            progress.advance(task)

    console.print(f"  [green]Done[/green]  —  {len(all_data)}/{len(watchlist)} fetched successfully")
    console.print()

    # ── Step 3: Score all stocks ───────────────────────────────
    console.print("[bold]Step 3/3[/bold]  Scoring stocks with PULSE model...")
    console.print()
    results = score_watchlist(watchlist, all_data, market_context)
    console.print()

    # ── Output report ─────────────────────────────────────────
    regime = results[0]["market_regime"] if results else "Unknown"
    REPORT["top_n"] = top_n
    print_weekly_report(results, regime)


if __name__ == "__main__":
    main()
