# 0/1 knapsack, exact and fast: Lagrangian core fixing + bound-pruned
# Pareto frontier, with SWAR packed DP / meet-in-the-middle fallbacks.
from os import listdir

def frontier(items, W):
    # Nondominated (weight, value) states; exact for any size, used small.
    F = [(0, 0)]
    for w, v in items:
        cand = [(cw + w, cv + v) for cw, cv in F if cw + w <= W]
        if cand:
            merged = sorted(F + cand)
            F = []
            best = -1
            for cw, cv in merged:
                if cv > best:
                    best = cv
                    F.append((cw, cv))
    return F[-1][1]

def frontier_bound(core, resid, fv, lb, p, q):
    # Frontier over the core, pruning states whose Lagrangian upper bound
    # cannot beat lb. Returns core value, or None if work exceeds budget.
    it = sorted(core, key=lambda x: -abs(x[1] * q - p * x[0]))
    n = len(it)
    suffix = [0] * (n + 1)
    for i in range(n - 1, -1, -1):
        rc = it[i][1] * q - p * it[i][0]
        suffix[i] = suffix[i + 1] + (rc if rc > 0 else 0)
    F = [(0, 0)]
    work = 0
    base = q * (lb - fv) - p * resid
    for i in range(n):
        w, v = it[i]
        cand = [(cw + w, cv + v) for cw, cv in F if cw + w <= resid]
        if not cand:
            continue
        merged = sorted(F + cand)
        work += len(merged)
        if work > 25000:
            return None
        thresh = base - suffix[i + 1]
        F = []
        best = -1
        for cw, cv in merged:
            if cv > best:
                best = cv
                if q * cv - p * cw > thresh:
                    F.append((cw, cv))
        if not F:
            return lb - fv
    return F[-1][1]

def swar_cap(items, W, B):
    # DP over capacities packed into one bigint, L bits per lane.
    # Lane max via biased subtraction: values stay below 2**(L-1).
    L = B.bit_length() + 1
    FULL = (1 << ((W + 1) * L)) - 1
    REP = FULL // ((1 << L) - 1)
    H = REP << (L - 1)
    LM1 = (1 << L) - 1
    dp = 0
    masks = {}
    for w, v in items:
        ge = masks.get(w)
        if ge is None:
            ge = FULL ^ ((1 << (w * L)) - 1)
            masks[w] = ge
        cand = ((dp << (w * L)) + v * REP) & ge
        mask = (((dp + H - cand) >> (L - 1)) & REP) * LM1
        dp = cand ^ ((dp ^ cand) & mask)
    return (dp >> (W * L)) & LM1

def swar_val(items, W, V):
    # DP over values (min weight per value), lanes of L bits, INF = W+1.
    INF = W + 1
    L = ((INF + len(items) * 10**12).bit_length() + 8) // 8 * 8
    FULL = (1 << ((V + 1) * L)) - 1
    REP = FULL // ((1 << L) - 1)
    H = REP << (L - 1)
    LM1 = (1 << L) - 1
    INFREP = INF * REP
    dp = INFREP ^ INF
    masks = {}
    for w, v in items:
        ge = masks.get(v)
        if ge is None:
            ge = FULL ^ ((1 << (v * L)) - 1)
            masks[v] = ge
        cand = ((dp << (v * L)) + w * REP) & ge | (INFREP & ~ge)
        mask = (((cand + H - dp) >> (L - 1)) & REP) * LM1
        dp = cand ^ ((dp ^ cand) & mask)
    # Extract lanes (L is a whole number of bytes): largest value fitting.
    lb = L // 8
    raw = dp.to_bytes((V + 1) * lb, 'little')
    for val in range(V, -1, -1):
        if int.from_bytes(raw[val * lb:(val + 1) * lb], 'little') <= W:
            return val
    return 0

def mitm(items, W):
    from bisect import bisect_right
    from operator import add
    from itertools import repeat
    h = len(items) // 2
    def enum(part):
        keys = [0]
        for w, v in part:
            k = (w << 35) | v
            keys += list(map(add, keys, repeat(k)))
        keys.sort()
        ws = []
        vs = []
        wa = ws.append
        va = vs.append
        best = -1
        for x in keys:
            v = x & 0x7FFFFFFFF
            if v > best:
                best = v
                wa(x >> 35)
                va(v)
        return ws, vs
    lw, lv = enum(items[:h])
    rw, rv = enum(items[h:])
    ans = 0
    br = bisect_right
    for w, v in zip(lw, lv):
        i = br(rw, W - w) - 1
        if i >= 0 and v + rv[i] > ans:
            ans = v + rv[i]
    return ans

def solve(items, W):
    # items: usable (w <= W, v > 0), not all fitting (caller checked total
    # of all items; usable may still all fit, handled by lam is None).
    if len(items) <= 14:
        return frontier(items, W)
    order = sorted(items, key=lambda x: -x[1] / x[0])
    cap = W
    lb = 0
    lam = None
    taken = []
    left = []
    for w, v in order:
        if w <= cap:
            cap -= w
            lb += v
            taken.append((w, v))
        else:
            left.append((w, v))
            if lam is None:
                lam = (v, w)
    if lam is None:
        return lb
    p, q = lam
    for attempt in range(2):
        ub = p * W
        rcs = []
        for w, v in items:
            rc = v * q - p * w
            rcs.append(rc)
            if rc > 0:
                ub += rc
        gap = ub - lb * q
        if gap < q:
            return lb
        core = []
        fv = 0
        fw = 0
        for (w, v), rc in zip(items, rcs):
            if rc > gap:
                fv += v
                fw += w
            elif rc >= -gap:
                core.append((w, v))
        if len(core) <= 28 or attempt:
            break
        # Hard core: raise lb (alt greedies + 1-1 swaps) and retune lambda
        # over ratios near the break item, then re-extract once.
        for key in (lambda x: -x[1], lambda x: x[0]):
            c2 = W
            val = 0
            for w, v in sorted(items, key=key):
                if w <= c2:
                    c2 -= w
                    val += v
            if val > lb:
                lb = val
        S = list(taken)
        out = list(left)
        resid = cap
        cur = sum(v for w, v in S)
        for _ in range(30):
            best = None
            Ss = sorted(S, key=lambda x: x[1])
            for ow, ov in out:
                need = ow - resid
                for iw, iv in Ss:
                    if iw >= need:
                        if ov > iv and (best is None or ov - iv > best[0]):
                            best = (ov - iv, (iw, iv), (ow, ov))
                        break
            if not best:
                break
            gain, inn, outt = best
            S.remove(inn)
            S.append(outt)
            out.remove(outt)
            out.append(inn)
            resid += inn[0] - outt[0]
            cur += gain
        if cur > lb:
            lb = cur
        idx = order.index((q, p))
        best_ub = None
        for cw, cv in order[max(0, idx - 6):idx + 7]:
            u2 = cv * W + sum(max(0, v * cw - cv * w) for w, v in items)
            if best_ub is None or u2 * q < best_ub * cw:
                best_ub = u2
                p, q = cv, cw
    resid = W - fw
    core = [(w, v) for w, v in core if w <= resid]
    if not core:
        return max(lb, fv)
    Vc = sum(v for w, v in core)
    if len(core) >= 24 and resid > 10**7 and Vc > 10**7 and Vc < 1 << 35:
        # Fixing failed on a large correlated core: frontier would explode.
        return max(lb, fv + mitm(core, resid))
    r = frontier_bound(core, resid, fv, lb, p, q)
    if r is None:
        if len(core) <= 30 and Vc < 1 << 35:
            r = mitm(core, resid)
        elif resid * (Vc.bit_length() + 1) <= Vc * 64:
            r = swar_cap(core, resid, Vc)
        else:
            r = swar_val(core, resid, Vc)
    return max(lb, fv + r)

def main():
    name = listdir('/input')[0]
    with open('/input/' + name, 'rb') as f:
        nums = list(map(int, f.read().split()))
    out = []
    pos = 1
    for _ in range(nums[0]):
        N = nums[pos]
        W = nums[pos + 1]
        pos += 2
        ws = nums[pos:pos + 2 * N:2]
        vs = nums[pos + 1:pos + 2 * N:2]
        pos += 2 * N
        if sum(ws) <= W:
            out.append(str(sum(vs)))
            continue
        items = [(w, v) for w, v in zip(ws, vs) if w <= W and v]
        if not items:
            out.append('0')
            continue
        if len(items) > 600 and W <= 10000:
            # Keep only the best W//w values per weight; more can never fit.
            items.sort(key=lambda x: -x[1])
            quota = [W // w if w else 0 for w in range(W + 1)]
            counts = [0] * (W + 1)
            kept = []
            total_quota = sum(quota[1:])
            for w, v in items:
                if counts[w] < quota[w]:
                    counts[w] += 1
                    kept.append((w, v))
                    if len(kept) >= total_quota:
                        break
            items = kept
        out.append(str(solve(items, W)))
    with open('/output/' + name[:-3] + '.out', 'w') as f:
        f.write('\n'.join(out) + '\n')

main()
