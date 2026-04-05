"""
Weekly Investment Report Generator

Outputs a rich terminal report + saves a markdown file to output/.
"""

import os
from datetime import datetime
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich import box
from config import REPORT

console = Console()


def print_weekly_report(results: list, market_regime: str = "Unknown") -> str:
    """
    Print report to terminal (rich) and return markdown string.
    results: sorted list of score dicts from scoring/engine.py
    """
    top = [r for r in results if r["score"] >= REPORT["min_score"]][:REPORT["top_n"]]
    skipped = len(results) - len(top)

    now_str = datetime.now().strftime("%A, %B %d, %Y")

    console.print()
    console.rule("[bold blue]PULSE Weekly Investment Report[/bold blue]")
    console.print(f"[dim]Generated: {now_str}   |   Market Regime: [bold]{market_regime}[/bold][/dim]")
    console.print()

    if not top:
        console.print("[yellow]No stocks met the minimum score threshold. Consider widening the watchlist or reviewing thresholds.[/yellow]")
        return ""

    # ── Summary ranking table ─────────────────────────────────
    tbl = Table(
        title="Ranked Watchlist",
        box=box.ROUNDED,
        show_header=True,
        header_style="bold white on blue",
        border_style="blue",
    )
    tbl.add_column("Rank", style="dim", width=5, justify="center")
    tbl.add_column("Ticker", style="bold cyan", width=7)
    tbl.add_column("Company",               width=22)
    tbl.add_column("Score", justify="center", width=8)
    tbl.add_column("Grade", justify="center", width=6)
    tbl.add_column("Fund", justify="center", width=6)
    tbl.add_column("Cat",  justify="center", width=6)
    tbl.add_column("Sec",  justify="center", width=6)
    tbl.add_column("Tech", justify="center", width=6)
    tbl.add_column("Horizon",               width=20)
    tbl.add_column("Confidence", justify="center", width=14)

    for i, r in enumerate(top, 1):
        score = r["score"]
        color = "bright_green" if score >= 7 else "yellow" if score >= 5 else "red"
        tbl.add_row(
            str(i),
            r["symbol"],
            r["name"][:22],
            f"[{color}]{score:.1f}[/{color}]",
            f"[{color}]{r['grade']}[/{color}]",
            f"{r['fundamentals']['total']:.0f}/40",
            f"{r['catalyst']['total']:.0f}/30",
            f"{r['sector']['total']:.0f}/20",
            f"{r['technical']['total']:.0f}/10",
            r["horizon"],
            r["confidence"],
        )

    console.print(tbl)
    console.print()

    if skipped:
        console.print(f"[dim]{skipped} stocks scored below {REPORT['min_score']}/10 and were filtered out.[/dim]")
        console.print()

    # ── Detailed cards for top 5 ──────────────────────────────
    console.print()
    console.rule("[bold]Detailed Analysis — Top 5[/bold]")

    for r in top[:5]:
        _print_stock_card(r)

    # Build and save markdown
    md = _build_markdown(top, market_regime, now_str)
    _save_markdown(md)

    return md


def _print_stock_card(r: dict):
    score  = r["score"]
    color  = "bright_green" if score >= 7 else "yellow" if score >= 5 else "red"
    header = f"[bold {color}]{r['symbol']}[/bold {color}]  {r['name']}  —  [{color}]{score:.1f}/10  {r['grade']}[/{color}]"

    lines = []
    lines.append(f"[bold]Investment Thesis:[/bold]  {r['investment_thesis']}")
    lines.append("")

    # Score breakdown
    f  = r["fundamentals"]
    c  = r["catalyst"]
    s  = r["sector"]
    t  = r["technical"]
    fm = f.get("metrics", {})
    cm = c.get("metrics", {})
    sm = s.get("metrics", {})
    tm = t.get("metrics", {})

    lines.append(f"[bold]Fundamentals[/bold]  {f['total']:.0f}/40")
    if fm.get("rev_growth_yoy")   is not None: lines.append(f"  Revenue growth:   {fm['rev_growth_yoy']:+.0%}")
    if fm.get("eps_growth_yoy")   is not None: lines.append(f"  EPS growth:       {fm['eps_growth_yoy']:+.0%}")
    if fm.get("gross_margin")     is not None: lines.append(f"  Gross margin:     {fm['gross_margin']:.0%}")
    if fm.get("roe")              is not None: lines.append(f"  ROE:              {fm['roe']:.0%}")
    if fm.get("debt_equity")      is not None: lines.append(f"  Debt/Equity:      {fm['debt_equity']:.1f}")
    lines.append("")

    lines.append(f"[bold]Catalyst[/bold]  {c['total']:.0f}/30")
    if cm.get("analyst_consensus"): lines.append(f"  Analyst consensus: {cm['analyst_consensus']} ({cm.get('n_analysts', '?')} analysts)")
    if cm.get("analyst_upside_pct") is not None: lines.append(f"  Price target upside: {cm['analyst_upside_pct']:+.0%}")
    if cm.get("last_eps_beat_pct")  is not None: lines.append(f"  Last EPS beat: {cm['last_eps_beat_pct']:+.0%}")
    if cm.get("beats_last_4q")      is not None: lines.append(f"  Beats last 4 quarters: {cm['beats_last_4q']}/4")
    lines.append("")

    lines.append(f"[bold]Sector/Market[/bold]  {s['total']:.0f}/20")
    lines.append(f"  Sector: {sm.get('sector', 'N/A')}")
    if sm.get("sector_rs_3m") is not None: lines.append(f"  Sector RS (3m): {sm['sector_rs_3m']:+.0%} vs SPY")
    lines.append(f"  Market regime: {r['market_regime']}")
    lines.append("")

    lines.append(f"[bold]Technical Entry[/bold]  {t['total']:.0f}/10")
    lines.append(f"  Entry zone: {r['entry_zone']}")
    if tm.get("52w_range_position") is not None: lines.append(f"  52-week range position: {tm['52w_range_position']:.0%}")
    if tm.get("price_3m_change")    is not None: lines.append(f"  Price change 3mo: {tm['price_3m_change']:+.0%}")
    lines.append("")

    # Key catalysts
    cats = c.get("catalysts", [])
    if cats:
        lines.append("[bold]Active Catalysts:[/bold]")
        for cat in cats[:4]:
            icon = "✓" if cat["direction"] == "positive" else "✗"
            lines.append(f"  {icon} [{cat['type']}] {cat['description']} ({cat.get('horizon', '?')})")
        lines.append("")

    # Risks
    if r.get("key_risks"):
        lines.append("[bold]Key Risks:[/bold]")
        for risk in r["key_risks"]:
            lines.append(f"  ⚠ {risk}")
        lines.append("")

    lines.append(f"[bold]Horizon:[/bold] {r['horizon']}   [bold]Confidence:[/bold] {r['confidence']}")

    panel = Panel(
        "\n".join(lines),
        title=header,
        border_style=color,
        padding=(0, 1),
    )
    console.print(panel)
    console.print()


# ─────────────────────────────────────────────────────────────
# Markdown output
# ─────────────────────────────────────────────────────────────

def _build_markdown(top: list, regime: str, date_str: str) -> str:
    lines = []
    lines.append(f"# PULSE Weekly Investment Report")
    lines.append(f"**Generated:** {date_str}  |  **Market Regime:** {regime}")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## Ranked Watchlist")
    lines.append("")
    lines.append("| Rank | Ticker | Score | Grade | Fund | Cat | Sec | Tech | Horizon | Confidence |")
    lines.append("|------|--------|-------|-------|------|-----|-----|------|---------|------------|")
    for i, r in enumerate(top, 1):
        f = r["fundamentals"]["total"]
        c = r["catalyst"]["total"]
        s = r["sector"]["total"]
        t = r["technical"]["total"]
        lines.append(
            f"| {i} | **{r['symbol']}** | {r['score']:.1f}/10 | {r['grade']} "
            f"| {f:.0f}/40 | {c:.0f}/30 | {s:.0f}/20 | {t:.0f}/10 "
            f"| {r['horizon']} | {r['confidence']} |"
        )

    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("## Detailed Analysis")
    lines.append("")

    for r in top[:5]:
        fm = r["fundamentals"].get("metrics", {})
        cm = r["catalyst"].get("metrics", {})
        sm = r["sector"].get("metrics", {})
        tm = r["technical"].get("metrics", {})

        lines.append(f"### {r['symbol']} — {r['name']}  `{r['score']:.1f}/10 {r['grade']}`")
        lines.append("")
        lines.append(f"**Investment Thesis:** {r['investment_thesis']}")
        lines.append("")

        lines.append("**Fundamentals**")
        if fm.get("rev_growth_yoy")   is not None: lines.append(f"- Revenue growth: {fm['rev_growth_yoy']:+.0%}")
        if fm.get("eps_growth_yoy")   is not None: lines.append(f"- EPS growth: {fm['eps_growth_yoy']:+.0%}")
        if fm.get("gross_margin")     is not None: lines.append(f"- Gross margin: {fm['gross_margin']:.0%}")
        if fm.get("operating_margin") is not None: lines.append(f"- Operating margin: {fm['operating_margin']:.0%}")
        if fm.get("roe")              is not None: lines.append(f"- ROE: {fm['roe']:.0%}")
        if fm.get("debt_equity")      is not None: lines.append(f"- Debt/Equity: {fm['debt_equity']:.1f}")
        lines.append("")

        lines.append("**Catalysts**")
        for cat in r["catalyst"].get("catalysts", [])[:4]:
            icon = "+" if cat["direction"] == "positive" else "-"
            lines.append(f"- [{icon}] **{cat['type']}**: {cat['description']} _{cat.get('horizon', '')}_")
        lines.append("")

        lines.append("**Sector & Market**")
        lines.append(f"- Sector: {sm.get('sector', 'N/A')} (ETF: {sm.get('sector_etf', 'N/A')})")
        if sm.get("sector_rs_3m") is not None: lines.append(f"- Sector RS vs SPY (3mo): {sm['sector_rs_3m']:+.0%}")
        lines.append(f"- Market regime: {r['market_regime']}")
        lines.append("")

        lines.append("**Technical Entry**")
        lines.append(f"- Entry zone: {r['entry_zone']}")
        if tm.get("52w_range_position") is not None: lines.append(f"- 52-week range position: {tm['52w_range_position']:.0%}")
        lines.append("")

        lines.append("**Key Risks**")
        for risk in r.get("key_risks", []):
            lines.append(f"- ⚠ {risk}")
        lines.append("")

        lines.append(f"**Horizon:** {r['horizon']}  |  **Confidence:** {r['confidence']}")
        lines.append("")
        lines.append("---")
        lines.append("")

    lines.append("> *This report is generated by the PULSE system for research purposes only.*")
    lines.append("> *It is not financial advice. Always do your own due diligence.*")

    return "\n".join(lines)


def _save_markdown(md: str):
    os.makedirs(REPORT["output_dir"], exist_ok=True)
    fname = os.path.join(REPORT["output_dir"], f"report_{datetime.now().strftime('%Y%m%d')}.md")
    with open(fname, "w") as f:
        f.write(md)
    console.print(f"[dim]Report saved to {fname}[/dim]")
