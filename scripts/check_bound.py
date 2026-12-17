"""Independent finite-tree synthesis. This module imports neither model nor policies."""
from dataclasses import dataclass
from functools import lru_cache
from itertools import product


@dataclass(frozen=True)
class Leaf:
    healthy: bool
    completion: int                # first locally visible completion
    observations: tuple            # (time, name), sorted; silence is implicit

    def prefix(self, time):
        return tuple(event for event in self.observations if event[0] <= time)


def make_leaf(completion, healthy, report=None):
    events = [(completion, "complete")]
    if report is not None:
        events.append((report, "report"))
    return Leaf(healthy, completion, tuple(sorted(events)))


@lru_cache(maxsize=None)
def works(q, b, w, deadline, delay, initial_usable=True):
    """Try all integer evaluation/receipt pairs. Check earliest possible use of each decision."""
    if initial_usable and b <= deadline and b <= w:
        return True
    if q is None:
        return False
    for a in range(q, q + delay + 1):
        for e in range(q, a + 1):
            d = max(b, a)
            if d > deadline or d - e > w:
                return False
    return True


def synthesize(leaves, w, deadline, delay):
    """Try asking now and waiting one tick in every observed history, allowing one request.

    Return the minimum number of healthy leaves on which a request is sent, or None
    if no strategy is robust. The objective sums over the specified healthy leaves.
    No predicted send interval, stopping threshold, or supplied policy is used.
    """
    impossible = len(leaves) + 1

    def children(indices, t):
        groups = {}
        for i in indices:
            groups.setdefault(leaves[i].prefix(t), []).append(i)
        return [tuple(group) for group in groups.values()]

    def visit(indices, t):
        if all(works(None, leaves[i].completion, w, deadline, delay) for i in indices):
            return 0
        ask = impossible
        if all(works(t, leaves[i].completion, w, deadline, delay) for i in indices):
            ask = sum(leaves[i].healthy for i in indices)
        if t == deadline:
            return ask
        wait = sum(visit(group, t + 1) for group in children(indices, t + 1))
        return min(ask, wait)

    result = sum(visit(group, 0) for group in children(range(len(leaves)), 0))
    return result if result < impossible else None


def class_prediction(leaves, w, deadline, delay):
    if any(leaf.completion > deadline for leaf in leaves):
        return None
    marked = [leaf for leaf in leaves if leaf.completion > w]
    if not marked:
        return 0
    if delay > w or delay > deadline:
        return None
    forced = {leaf.prefix(deadline - delay) for leaf in marked}
    return sum(leaf.healthy and leaf.prefix(deadline - delay) in forced for leaf in leaves)


def check_synthesis():
    total = feasible = zero = 0
    # Two allowed healthy budgets (the first segment may take one additional tick),
    # two heterogeneous segments, one detected failure, and delayed reports/completion.
    for s2, f1, f2, lag, visibility in product((1, 2), (1, 3), (2, 3), (0, 2), (0, 1)):
        leaves = []
        for s1 in (1, 2):
            base = s1 + s2
            leaves += [make_leaf(base + visibility, True),
                       make_leaf(base + f1 + visibility, False, f1 + lag),
                       make_leaf(base + f2 + visibility, False, s1 + f2 + lag)]
        for w, deadline, delay in product(range(2, 8), range(4, 9), range(0, 9)):
            brute = synthesize(leaves, w, deadline, delay)
            prediction = class_prediction(leaves, w, deadline, delay)
            assert brute == prediction, (leaves, w, deadline, delay, brute, prediction)
            total += 1
            feasible += brute is not None
            zero += brute == 0

    # Separately compare the single-request interval with enumerated (a,e),
    # including D<C, L>W and negative lower endpoints on the send interval.
    intervals = 0
    stale_at_start = 0
    for b, w, deadline, delay in product(range(1, 10), range(1, 8), range(1, 10), range(9)):
        for q in range(deadline + 1):
            predicted = (b <= deadline and delay <= w and max(0, b-w) <= q <= deadline-delay)
            assert works(q, b, w, deadline, delay, initial_usable=False) == predicted
            stale_at_start += 1
            if b > w:   # an initial decision issued at time zero expires by this completion
                assert works(q, b, w, deadline, delay) == predicted
                intervals += 1

    def reference(healthy_lag):
        return [make_leaf(30 + healthy_lag, True)] + [make_leaf(41, False, r) for r in (11, 21, 31)]

    witnesses = {}
    for lag in (0, 2):
        for delay in (10, 11, 12, 13, 35, 36):
            leaves = reference(lag)
            optimal = synthesize(leaves, 35, 42, delay)
            assert optimal == class_prediction(leaves, 35, 42, delay)
            witnesses[f"healthy_visibility_lag_{lag}_L_{delay}"] = optimal
    assert [witnesses[f"healthy_visibility_lag_2_L_{latency}"] for latency in (10, 11, 12)] == [0, 0, 1]
    return dict(tree_games=total, feasible_games=feasible, games_with_zero_healthy_requests=zero,
                mismatches=0, single_trace_send_choices=intervals,
                stale_at_start_send_choices=stale_at_start, reference_minimum_healthy_requests=witnesses)


if __name__ == "__main__":
    import json
    print(json.dumps(check_synthesis(), indent=2))
