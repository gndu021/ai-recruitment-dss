"""Uncertainty for evaluation reports (final report template: "value ± uncertainty").

No external dependency; every interval is reproducible.

- wilson(): 95% Wilson score interval for a proportion k/n. It assumes independent items, so when
  items cluster (several sections of one CV, several answers of one recording) the interval is
  somewhat too narrow; cluster_bootstrap() is used where the per-cluster counts are available.
- cluster_bootstrap(): percentile interval for a pooled ratio sum(num) / sum(den), resampling whole
  clusters (CVs or recordings) with replacement. Fixed seed, so reports regenerate identically.
  With no variation between clusters (e.g. zero errors) it falls back to wilson() on the totals.
- paired_bootstrap_gap(): the same for the difference of two pooled ratios measured on the same
  clusters (e.g. original vs swapped voices of the same 12 interviews).
"""
import math
import random
from collections.abc import Sequence

Z95 = 1.959963984540054
REPS = 2000
SEED = 20261210


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float] | None:
    """95% Wilson score interval for k successes out of n; None when n == 0."""
    if n <= 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)


def _percentile(sorted_values: Sequence[float], q: float) -> float:
    i = q * (len(sorted_values) - 1)
    lo, hi = math.floor(i), math.ceil(i)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (i - lo)


def cluster_bootstrap(clusters: Sequence[tuple[float, float]], reps: int = REPS,
                      seed: int = SEED) -> tuple[float, float] | None:
    """95% percentile interval of sum(num) / sum(den) over clusters given as (num, den).

    When every cluster has the same ratio (e.g. no error at all), resampling cannot vary the
    result and would report a zero-width interval; the Wilson interval of the pooled counts is
    returned instead, so 40 error-free CVs read as "at least ~99%", not as a proven 100%."""
    clusters = [c for c in clusters if c[1] > 0]
    if not clusters:
        return None
    if len({c[0] / c[1] for c in clusters}) == 1:
        return wilson(round(sum(c[0] for c in clusters)), round(sum(c[1] for c in clusters)))
    rng = random.Random(seed)
    stats = []
    for _ in range(reps):
        sample = [clusters[rng.randrange(len(clusters))] for _ in clusters]
        stats.append(sum(c[0] for c in sample) / sum(c[1] for c in sample))
    stats.sort()
    return round(_percentile(stats, 0.025), 4), round(_percentile(stats, 0.975), 4)


def paired_bootstrap_gap(base: Sequence[tuple[float, float]], other: Sequence[tuple[float, float]],
                         reps: int = REPS, seed: int = SEED) -> tuple[float, float] | None:
    """95% percentile interval of ratio(other) - ratio(base), resampling the paired clusters."""
    pairs = [(b, o) for b, o in zip(base, other) if b[1] > 0 and o[1] > 0]
    if not pairs:
        return None
    rng = random.Random(seed)
    gaps = []
    for _ in range(reps):
        sample = [pairs[rng.randrange(len(pairs))] for _ in pairs]
        rb = sum(p[0][0] for p in sample) / sum(p[0][1] for p in sample)
        ro = sum(p[1][0] for p in sample) / sum(p[1][1] for p in sample)
        gaps.append(ro - rb)
    gaps.sort()
    return round(_percentile(gaps, 0.025), 4), round(_percentile(gaps, 0.975), 4)


def fmt_ci(ci: tuple[float, float] | None, pct: bool = True) -> str:
    """'84.9–98.1%' (or '0.012–0.031'); '–' when there is no interval."""
    if ci is None:
        return "–"
    if pct:
        return f"{ci[0] * 100:.1f}–{ci[1] * 100:.1f}%"
    return f"{ci[0]:.3f}–{ci[1]:.3f}"


def fmt_pp(ci: tuple[float, float] | None) -> str:
    """Interval of a difference in percentage points: '−9.1 to +0.4 pp'."""
    if ci is None:
        return "–"
    return f"{ci[0] * 100:+.1f} to {ci[1] * 100:+.1f} pp"
