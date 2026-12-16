"""Paired synthetic stress test with identical noise across regimes."""

from statistics import median

from .engine import Breakout, Engine, Policy
from .replay import audit, demo


def study(samples=100):
    print("regime   wait   median_net   median_vs_cross   halts")
    for trending in (True, False):
        results = {}
        for wait in (0, 1, 3, 6):
            net = []
            halts = 0
            for seed in range(samples):
                run = Engine(Breakout(), Policy(wait=wait))
                for q in demo(seed, trending=trending):
                    run.step(q)
                audit(run)
                net.append(run.marks[-1].pnl)
                halts += run.halted
            results[wait] = net
            paired = [a - b for a, b in zip(net, results[0])]
            regime = "trend" if trending else "noise"
            print(
                f"{regime:7} {wait:5} {median(net) / 100:12.2f} "
                f"{median(paired) / 100:17.2f} {halts:7}"
            )


if __name__ == "__main__":
    study()
