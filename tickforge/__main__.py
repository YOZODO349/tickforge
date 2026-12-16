import argparse
from pathlib import Path

from .engine import Breakout, Engine, Policy
from .replay import audit, demo, export, read_quotes


def main():
    parser = argparse.ArgumentParser(description="TickForge | futures execution replay")
    parser.add_argument("--csv", type=Path, help="single-contract quote snapshots")
    parser.add_argument("--out", type=Path, help="new directory for ledgers and chart")
    parser.add_argument("--window", type=int, default=24)
    parser.add_argument("--wait", type=int, default=3)
    parser.add_argument("--fee", type=int, default=200, help="cents per lot per side")
    parser.add_argument("--tick-value", type=int, default=1000, help="cents per tick per lot")
    parser.add_argument("--stop", type=int, default=200000, help="drawdown limit in cents")
    parser.add_argument("--plot", action="store_true", help="requires matplotlib and --out")
    args = parser.parse_args()
    if args.plot and not args.out:
        parser.error("--plot requires --out")
    if args.wait < 1:
        parser.error("--wait must be positive for comparison")
    runs = {}
    for name, wait in [("queue", args.wait), ("cross", 0)]:
        policy = Policy(args.tick_value, args.fee, max_drawdown=args.stop, wait=wait)
        runs[name] = Engine(Breakout(args.window), policy)
    for quote in read_quotes(args.csv) if args.csv else demo():
        for run in runs.values():
            run.step(quote)
    print("Source:", "CSV" if args.csv else "synthetic / seed 42")
    for name, run in runs.items():
        if not run.marks:
            parser.error("empty quote stream")
        audit(run)
        last = run.marks[-1]
        dd = max(m.drawdown for m in run.marks)
        pending = run.order.remaining if run.order else 0
        print(
            f"{name:5}  snapshots={len(run.marks)}  net={last.pnl / 100:.2f}  "
            f"maxDD={dd / 100:.2f}  fees={last.fees / 100:.2f}  "
            f"position={last.position}  pending={pending}  halted={run.halted}  audit=OK"
        )
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        for name, run in runs.items():
            export(run, args.out / name)
        if args.plot:
            from .plot import render

            render(runs, args.out / "comparison.png", not args.csv, args.window)


if __name__ == "__main__":
    main()
