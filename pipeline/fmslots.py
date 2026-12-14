"""FotMob 라인업의 선수 좌표 → 우리 경기장 자리표(forms.json)의 자리 번호.

FotMob은 선수마다 경기장 위의 위치(0~1 사이 좌표)를 준다. 이 좌표를 29개 포메이션 자리표 중
가장 잘 맞는 것에 짝지어서 자리 번호(fp)를 구한다.
- 어느 축이 앞뒤인지는 골키퍼 위치로 알아낸다.
- 좌우가 뒤집혔는지는 선수들의 직전 경기 자리(왼쪽/오른쪽)와 비교해서 투표로 정한다.
"""
import os, json, math

_F = None


def forms():
    global _F
    if _F is None:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "forms.json"), encoding="utf-8") as f:
            _F = json.load(f)
    return _F


def _num(v):
    try:
        return float(v)
    except Exception:
        return None


def to_pitch(pl):
    """pl: [{n,j,x,y,u,pid}] → [(X,Y)] (앞뒤 12~108, 좌우 0~80) 또는 None"""
    pts = [(_num(p.get("x")), _num(p.get("y"))) for p in pl]
    if len(pts) < 10 or any(a is None or b is None for a, b in pts):
        return None
    gk = next((i for i, p in enumerate(pl) if p.get("u") == 0), None)
    if gk is None:
        gk = next((i for i, p in enumerate(pl) if p.get("pid") == 11), None)
    if gk is None:
        gk = 0
    best, ax = -1, 0
    for a in (0, 1):
        vs = [p[a] for p in pts]
        mu = sum(vs) / len(vs)
        sd = math.sqrt(sum((v - mu) ** 2 for v in vs) / len(vs)) or 1e-9
        others = [p[a] for i, p in enumerate(pts) if i != gk]
        dev = abs(pts[gk][a] - sum(others) / len(others)) / sd
        if dev > best:
            best, ax = dev, a
    wx = 1 - ax
    d = [abs(p[ax] - pts[gk][ax]) for p in pts]
    dmax = max(d[i] for i in range(len(d)) if i != gk) or 1e-9
    ws = [p[wx] for p in pts]
    sc = 100.0 if max(ws) > 1.5 else 1.0
    out = []
    for i, p in enumerate(pts):
        X = 12 + min(1.0, d[i] / dmax) * 96
        Y = 40 + (p[wx] / sc - 0.5) * 68
        out.append((X, max(2.0, min(78.0, Y))))
    return out


def _assign(pts, T):
    """11명을 11자리에 짝짓기 (비용 최소). 반환 (총비용, [자리번호])"""
    n = len(pts)
    if len(T) != n:
        return None
    INF = 1e18
    cost = [[math.hypot(pts[i][0] - s[1], pts[i][1] - s[2]) for s in T] for i in range(n)]
    dp = [INF] * (1 << n)
    pr = [None] * (1 << n)
    dp[0] = 0
    for m in range(1 << n):
        if dp[m] >= INF:
            continue
        i = bin(m).count("1")
        if i >= n:
            continue
        for j in range(n):
            if m >> j & 1:
                continue
            m2 = m | (1 << j)
            c = dp[m] + cost[i][j]
            if c < dp[m2]:
                dp[m2] = c
                pr[m2] = (m, j)
    full = (1 << n) - 1
    res, m = [None] * n, full
    while m:
        pm, j = pr[m]
        res[bin(pm).count("1")] = T[j][0]
        m = pm
    return dp[full], res


def assign(pl, form, hint=None):
    """pl: FotMob 선발 목록, form: '4-2-3-1', hint: {이름: 직전 경기 좌우 y}.
    반환 {"fp": [자리번호...(pl 순서)], "key": 자리표 이름, "flip": bool, "votes": (같음, 뒤집힘)} 또는 None"""
    pts = to_pitch(pl)
    if not pts or len(pts) != 11:
        return None
    F = forms()
    dg = "".join(ch for ch in str(form or "") if ch.isdigit())
    keys = [k for k in F if k.startswith(dg)] if dg else []
    if not keys:
        keys = list(F)
    hint = hint or {}
    runs = []
    for flip in (False, True):
        P2 = [(x, 80 - y if flip else y) for x, y in pts]
        for k in keys:
            r = _assign(P2, F[k])
            if r:
                runs.append((r[0], flip, k, r[1]))
    if not runs:
        return None
    # 좌우 방향: 직전 경기 자리와 같은 쪽에 서는 선수가 더 많은 쪽
    def votes(run):
        _, flip, k, fps = run
        slot = {s[0]: s for s in F[k]}
        v = 0
        for p, fp in zip(pl, fps):
            h = hint.get(p.get("n"))
            if h is None or abs(h - 40) < 8:
                continue
            y = slot[fp][2]
            if abs(y - 40) < 8:
                continue
            v += 1 if (h - 40) * (y - 40) > 0 else -1
        return v
    best = {}
    for fl in (False, True):
        rs = [r for r in runs if r[1] == fl]
        if rs:
            best[fl] = min(rs, key=lambda r: r[0])
    v0 = votes(best[False]) if False in best else -99
    v1 = votes(best[True]) if True in best else -99
    if v0 != v1:
        pick = best[False] if v0 > v1 else best[True]
    else:
        # 투표가 같으면: 실제 자료에서 FotMob 좌우는 늘 뒤집어야 맞았으므로 뒤집은 쪽을 먼저 쓴다
        pick = best.get(True) or best[False]
    return {"fp": pick[3], "key": pick[2], "flip": pick[1], "votes": (v0, v1), "cost": round(pick[0], 1)}
