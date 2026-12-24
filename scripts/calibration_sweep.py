"""Monte Carlo calibration check for the evidence score ("surplus").

Claim under test: a match reported with surplus S is a coincidence with a
probability of roughly 10**-S or less. This runs the real recognize() pipeline
on random literals, which are not derived from any constant, with the evidence
gate disabled, and counts how often it finds "something" anyway and at what
surplus. Every hit is a coincidence, since the input is noise.

Usage: python scripts/calibration_sweep.py [--quick]

See docs/confidence-calibration.md for the write-up of a full run. --quick runs
a fortieth of it, as a sanity check rather than a publishable result.
"""

from __future__ import annotations

import os
import random
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

from exact_linter.recognize import recognize

SEED = 20261223
FULL_TRIALS = 20_000  # per digit count
DIGITS = range(6, 18)
THRESHOLDS = [0, 1, 2, 3, 4, 5, 6, 8, 10]
CHUNK = 500


def rand_literal(rng: random.Random, digits: int) -> str:
    mantissa = rng.randint(10 ** (digits - 1), 10**digits - 1)
    # vary the decimal point position - real code's magic-float candidates
    # span a wide range of magnitudes, not just "0.xxxxx"
    shift = rng.randint(-2, 3)
    if shift <= 0:
        return f"0.{'0' * -shift}{mantissa}"
    text = str(mantissa)
    return f"{text[:shift]}.{text[shift:]}"


def run_chunk(job: tuple[int, int, int]) -> list[tuple[int, str, str, str, str, float]]:
    digits, chunk, trials = job
    rng = random.Random(f"{SEED}/{digits}/{chunk}")  # the same whatever the core count
    hits = []
    for _ in range(trials):
        text = rand_literal(rng, digits)
        match = recognize(text, min_surplus=-100.0)
        if match is not None:
            hits.append((digits, text, match.tier, match.code, match.form, match.surplus))
    return hits


def main() -> None:
    trials = FULL_TRIALS // 40 if "--quick" in sys.argv else FULL_TRIALS
    jobs = [(d, c, CHUNK) for d in DIGITS for c in range(trials // CHUNK)]
    total = sum(job[2] for job in jobs)
    started = time.perf_counter()
    with ProcessPoolExecutor() as pool:
        hits = [hit for found in pool.map(run_chunk, jobs) for hit in found]
    elapsed = time.perf_counter() - started
    print(f"{total} random literals in {elapsed:.0f}s on {os.cpu_count()} cores\n")

    print("| surplus >= | predicted (10^-S) | observed | count |")
    print("|---|---|---|---|")
    for s in THRESHOLDS:
        count = sum(hit[5] >= s for hit in hits)
        verdict = "" if count / total <= 10**-s else "  <- MORE THAN PREDICTED"
        print(f"| {s} | {10.0**-s:.0e} | {count / total:.1e} | {count} |{verdict}")

    reported = [hit for hit in hits if hit[5] >= 2]
    print("\nReported at the default threshold, by number of digits:")
    by_digits = Counter(hit[0] for hit in reported)
    print("| digits | false matches | of |\n|---|---|---|")
    for d in DIGITS:
        print(f"| {d} | {by_digits[d]} | {trials} |")
    print("\nby tier and code:", dict(Counter((hit[2], hit[3]) for hit in reported)))
    for hit in sorted(reported, key=lambda hit: -hit[5]):
        print(f"  surplus={hit[5]:.2f}  {hit[2]:9s} {hit[3]:10s} {hit[1]:>20s} = {hit[4]}")


if __name__ == "__main__":
    main()
