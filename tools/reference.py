"""Reference definitions frozen with PREREG.md (section 5). Standard library only.

The contract (contracts/retro.py) carries its own copy of the schedule, fit and payout
functions, because a deployed contract is one file. tests/test_core.py checks that the
contract's copy gives the same answers as this file on many inputs, and verify.py uses
this file to recompute every number in data/.
"""

MASK64 = (1 << 64) - 1
SCALE = 10 ** 9          # strength of the virtual reference contribution
FIT_ITERATIONS = 100


class SplitMix64:
    def __init__(self, seed):
        self.state = seed & MASK64

    def next(self):
        self.state = (self.state + 0x9E3779B97F4A7C15) & MASK64
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
        return z ^ (z >> 31)

    def below(self, k):
        return self.next() % k

    def shuffle(self, items):
        items = list(items)
        for i in range(len(items) - 1, 0, -1):
            j = self.below(i + 1)
            items[i], items[j] = items[j], items[i]
        return items


def schedule(n, degree, seed, both_orders):
    """Return the comparison legs [(a, b), ...]; a is shown as contribution A."""
    rng = SplitMix64(seed)
    pairs, seen = [], set()

    def add(i, j):
        key = (min(i, j), max(i, j))
        if i != j and key not in seen:
            seen.add(key)
            pairs.append(key)

    for _ in range(degree // 2):
        perm = rng.shuffle(range(n))
        for i in range(n):
            add(perm[i], perm[(i + 1) % n])
    if degree % 2 == 1:
        perm = rng.shuffle(range(n))
        for i in range(0, n - 1, 2):
            add(perm[i], perm[i + 1])
    legs = []
    for lo, hi in pairs:
        first = (lo, hi) if rng.next() & 1 == 0 else (hi, lo)
        legs.append(first)
        if both_orders:
            legs.append((first[1], first[0]))
    return legs


def fit(n, results):
    """Integer Bradley-Terry fit. results: [(i, j, half_wins_i, half_wins_j)], each comparison
    worth 2 half-wins in total (a win is 2-0, a split is 1-1). Every contribution also plays one
    virtual split against a reference of strength SCALE, so every strength is positive and the
    fit exists even when the comparison graph is disconnected. Returns integer strengths."""
    wins = [1] * n                         # the virtual split: 1 half-win each
    games = [dict() for _ in range(n)]     # opponent -> half-games
    for i, j, wi, wj in results:
        wins[i] += wi
        wins[j] += wj
        games[i][j] = games[i].get(j, 0) + wi + wj
        games[j][i] = games[j].get(i, 0) + wi + wj
    p = [SCALE] * n
    k = SCALE * SCALE
    for _ in range(FIT_ITERATIONS):
        new = []
        for i in range(n):
            t = 2 * k // (p[i] + SCALE)    # the virtual game against the reference
            for j in sorted(games[i]):
                t += games[i][j] * k // (p[i] + p[j])
            new.append(max(1, wins[i] * k // t))
        p = new
    return p


def payouts(pool, strengths):
    total = sum(strengths)
    pay = [pool * s // total for s in strengths]
    top = max(range(len(strengths)), key=lambda i: (strengths[i], -i))
    pay[top] += pool - sum(pay)
    return pay


def ranks(values):
    """Average ranks, 1 = largest."""
    order = sorted(range(len(values)), key=lambda i: -values[i])
    r = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(x, y):
    rx, ry = ranks(x), ranks(y)
    n = len(x)
    mx, my = sum(rx) / n, sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    return cov / (vx * vy) ** 0.5 if vx and vy else 0.0
