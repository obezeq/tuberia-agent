"""How sure a mean over a small sample is."""

from collections.abc import Hashable, Sequence

import numpy as np

DRAWS = 5000
SEED = 20261213


def bootstrap_interval(values: Sequence[float], groups: Sequence[Hashable]) -> tuple[float, float]:
    """The 95% percentile interval of the mean, resampling whole groups.

    Questions about the same moment are not independent, so a group is drawn or left out as one.
    """
    index = {group: i for i, group in enumerate(dict.fromkeys(groups))}
    member = np.array([index[group] for group in groups])
    sums = np.bincount(member, weights=np.asarray(values, dtype=float))
    sizes = np.bincount(member)
    drawn = np.random.default_rng(SEED).integers(0, len(index), size=(DRAWS, len(index)))
    means = sums[drawn].sum(axis=1) / sizes[drawn].sum(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return float(low), float(high)
