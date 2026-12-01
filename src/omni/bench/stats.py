import numpy as np


def paired_lower_bound(ours: list[float], theirs: list[float], resamples: int, seed: int) -> tuple[float, float]:
    diffs = np.asarray(ours, dtype=np.float64) - np.asarray(theirs, dtype=np.float64)
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(diffs), size=(resamples, len(diffs)))
    means = diffs[picks].mean(axis=1)
    return float(np.percentile(means, 2.5)), float(diffs.mean())
