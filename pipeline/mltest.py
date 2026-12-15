"""기계학습 시험 (사이트에는 쓰지 않음, 결과만 출력). 먼저 python3 pipeline/backtest.py 를 돌릴 것.

1) 그림 비중 학습: 그림 다섯 개(라인업·흐름·일정·홈원정·상성)가 기대 득점을 바꾼 양에 곱할 세기를
   지난 경기의 실제 골로 학습한다 (포아송 회귀, 1에서 너무 멀어지지 않게 당김).
2) 확률 보정: 픽 종류(승무패·핸디·언오버)별로 '최종 확률 → 실제 적중률'을 학습해서 고친 뒤 픽을 다시 고른다.
둘 다 날짜 순서대로: 그 주 경기를 맞힐 때는 그 전 경기로만 학습한다 (미래 자료 안 씀).
"""
import os, sys, math, json, datetime as dt
from collections import defaultdict
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load, parse_utc
import model as MD
import build

G = list(MD.GROUPS)
CUT = "2026-11-05"
START = "2026-10-15"     # 이 날부터 맞히기 시작 (그 전은 학습만)


def dec(am):
    if am in (None, 0):
        return None
    am = float(am)
    return 1 + (am / 100 if am > 0 else 100 / -am)


def profit(res, od):
    return {1: od - 1, 0.5: (od - 1) / 2, 0: 0, -0.5: -0.5, -1: -1}[res]


def alt_odds(o, c):
    if c["mkt"] == "승무패":
        return dec(o.get(c["sel"]))
    if c["mkt"] == "핸디":
        return dec(o.get("hs" if c["sel"] == "h" else "as"))
    return dec(o.get("over" if c["sel"] == "over" else "under"))


def lams(r, beta):
    bh, ba = r["bl"]
    sh = sum(beta[i] * r["mg"][g][0] for i, g in enumerate(G))
    sa = sum(beta[i] * r["mg"][g][1] for i, g in enumerate(G))
    return bh * math.exp(sh), ba * math.exp(sa)


def fit_beta(rows, ridge=20.0):
    """포아송 회귀(기준 기대 득점은 고정, 그림 세기만 학습). 1에서 멀어질수록 벌점."""
    X, y, off = [], [], []
    for r in rows:
        for k, gs in ((0, r["hs"]), (1, r["as"])):
            X.append([r["mg"][g][k] for g in G]); y.append(gs); off.append(math.log(max(r["bl"][k], 1e-6)))
    X, y, off = np.array(X), np.array(y, float), np.array(off)
    b = np.ones(len(G))
    for _ in range(30):
        mu = np.exp(off + X @ b)
        grad = X.T @ (y - mu) - ridge * (b - 1)
        H = X.T @ (X * mu[:, None]) + ridge * np.eye(len(G))
        b = b + np.linalg.solve(H, grad)
    return b


def repick(r, beta):
    lh, la = lams(r, beta)
    M = MD.score_matrix(lh, la, draw_boost=r.get("db") or 0)
    mk = MD.markets(M, lh, la, r["odds"])
    p = MD.choose_pick(mk, [], "홈", "원정")
    return p, mk


def x12_ll(mk, r):
    res = 0 if r["hs"] > r["as"] else (1 if r["hs"] == r["as"] else 2)
    p = mk["x12"]["p"][res]; imp = (mk["x12"].get("imp") or [None] * 3)[res]
    out = [-math.log(max(p, 1e-9))]
    if imp:
        out.append(-math.log(max(0.5 * p + 0.5 * imp, 1e-9)))
    return out


def logit(p):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def fit_cal(pairs, ridge=5.0):
    """(최종 확률, 적중 0~1) → a + b*logit(p). 보정 안 한 상태(a=0,b=1) 쪽으로 당김."""
    if len(pairs) < 40:
        return (0.0, 1.0)
    X = np.array([[1.0, logit(p)] for p, _ in pairs]); y = np.array([h for _, h in pairs], float)
    w = np.array([0.0, 1.0])
    for _ in range(30):
        q = 1 / (1 + np.exp(-(X @ w)))
        grad = X.T @ (y - q) - ridge * (w - np.array([0.0, 1.0]))
        H = X.T @ (X * (q * (1 - q))[:, None]) + ridge * np.eye(2)
        w = w + np.linalg.solve(H, grad)
    return tuple(w)


def cal(p, ab):
    return 1 / (1 + math.exp(-(ab[0] + ab[1] * logit(p))))


def cands(r, alts):
    out = []
    for c in alts or []:
        if c.get("sel") == "d" or c.get("fin") is None:
            continue
        od = alt_odds(r["odds"], c)
        if od is None or (c["mkt"] == "승무패" and od < 1.2):
            continue
        out.append((c, od))
    return out


def agg(lst):
    n = len(lst)
    if not n:
        return "0경기"
    hit = sum(1 for x in lst if x[0] > 0); miss = sum(1 for x in lst if x[0] < 0)
    return f"{n}경기 적중률 {hit/max(hit+miss,1)*100:.1f}% 수익률 {sum(x[1] for x in lst)/n*100:+.1f}%"


def main():
    rows = [r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("mg") and r.get("bl") and r.get("odds")]
    rows.sort(key=lambda r: r["date"])
    print(f"시험 자료 {len(rows)}경기 (맞히기 시작 {START}, 앞/뒤 나누는 날 {CUT})")
    # 주 단위로 맞히기
    weeks = sorted({(parse_utc(r["date"]) - dt.timedelta(days=parse_utc(r["date"]).weekday())).strftime("%Y-%m-%d")
                    for r in rows if r["date"][:10] >= START})
    res = defaultdict(list)    # 이름 → [(결과, 수익, 날짜)]
    ll = defaultdict(lambda: [0.0, 0])
    betas = []
    for wk in weeks:
        w0 = dt.datetime.fromisoformat(wk).replace(tzinfo=dt.timezone.utc); w1 = w0 + dt.timedelta(days=7)
        train = [r for r in rows if parse_utc(r["date"]) < w0]
        test = [r for r in rows if w0 <= parse_utc(r["date"]) < w1]
        if len(train) < 200 or not test:
            continue
        beta = fit_beta(train); betas.append((wk, beta))
        # 보정: 학습 기간 픽(지금 방식)의 최종 확률 vs 적중
        pairs = defaultdict(list)
        for r in train:
            h = {1: 1, 0.5: 0.75, 0: None, -0.5: 0.25, -1: 0}[r["res"]]
            if h is not None:
                pairs[r["mkt"]].append((r["fin"], h))
        cab = {k: fit_cal(v) for k, v in pairs.items()}
        for r in test:
            d = r["date"]
            res["지금 (실제 시험 픽)"].append((r["res"], r["profit"], d))
            for nm, b in (("지금 방식 다시 계산", np.ones(len(G))), ("그림 비중 학습", beta)):
                p, mk = repick(r, b)
                od = alt_odds(r["odds"], p)
                if od:
                    rr = build.settle(p, r["hs"], r["as"])
                    res[nm].append((rr, profit(rr, od), d))
                a = x12_ll(mk, r)
                ll[nm + " · 모델만"][0] += a[0]; ll[nm + " · 모델만"][1] += 1
                if len(a) > 1:
                    ll[nm + " · 시장과 반반"][0] += a[1]; ll[nm + " · 시장과 반반"][1] += 1
            # 보정 뒤 다시 고르기
            cs = cands(r, r.get("alts"))
            if cs:
                c, od = max(cs, key=lambda x: cal(x[0]["fin"], cab.get(x[0]["mkt"], (0, 1))))
                rr = build.settle(c, r["hs"], r["as"])
                res["확률 보정 뒤 다시 고름"].append((rr, profit(rr, od), d))
                fp = cal(c["fin"], cab.get(c["mkt"], (0, 1)))
                res["확률 보정 + 보정 확률 60% 이상만"].extend([(rr, profit(rr, od), d)] if fp >= 0.6 else [])
                if r["fin"] >= 0.6:
                    res["지금 + 최종 확률 60% 이상만"].append((r["res"], r["profit"], d))
    print("\n[학습된 그림 세기] (1 = 지금 그대로, 0 = 안 씀, 2 = 두 배)")
    for wk, b in betas[:: max(1, len(betas) // 4)] + betas[-1:]:
        print("  ", wk, " ".join(f"{g} {v:.2f}" for g, v in zip(G, b)))
    print("\n[승무패 틀린 정도] (낮을수록 좋음)")
    for k, (s, n) in sorted(ll.items()):
        print(f"  {k}: {s/n:.4f} ({n}경기)")
    print("\n[픽 성적]  전체 | 앞 기간 | 뒤 기간")
    for k, lst in res.items():
        a = [x for x in lst if x[2] < CUT]; b = [x for x in lst if x[2] >= CUT]
        print(f"  {k}: {agg(lst)} | {agg(a)} | {agg(b)}")
    # 보정 곡선 (마지막 학습 기준) 보여 주기
    pairs = defaultdict(list)
    for r in rows:
        h = {1: 1, 0.5: 0.75, 0: None, -0.5: 0.25, -1: 0}[r["res"]]
        if h is not None:
            pairs[r["mkt"]].append((r["fin"], h))
    print("\n[전체 자료로 본 보정] 최종 확률 → 실제로 맞는 확률")
    for k, v in pairs.items():
        ab = fit_cal(v)
        print(f"  {k}: " + ", ".join(f"{int(p*100)}%→{cal(p, ab)*100:.0f}%" for p in (0.55, 0.6, 0.65, 0.7, 0.75)))


if __name__ == "__main__":
    main()
