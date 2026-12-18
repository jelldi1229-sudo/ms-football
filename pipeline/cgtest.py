"""점수 시나리오 '언오버 기준선별'·'승무패 × 언오버 묶음' 표가 지난 경기에서 맞았는지 (12-18). 사이트 scoreBox/ouLines/comboGrid와 같은 계산.
비교: 화면 방식(언오버 배당 반영 + 결과 줄 맞춤) / 결과 줄 맞춤 없음 / 모델 그대로 / 따로 곱(최종 승무패 × 배당 언오버)."""
import os, sys, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
cut = "2026-11-05"


def dec(am):
    if am in (None, 0):
        return None
    am = float(am)
    return 1 + (am / 100 if am > 0 else 100 / -am)


def P(m, k):
    return math.exp(-m) * m ** k / math.factorial(k)


def ov(m, L):
    if abs(L * 2 - round(L * 2)) > 1e-9:
        return (ov(m, L - 0.25) + ov(m, L + 0.25)) / 2
    d = [P(m, k) for k in range(15)]
    if abs(L - round(L)) < 1e-9:
        n = round(L); o = sum(v for k, v in enumerate(d) if k > n); u = sum(v for k, v in enumerate(d) if k < n)
        return o / (o + u)
    return sum(v for k, v in enumerate(d) if k > L)


def ouMu(line, po):
    lo, hi = 0.3, 7
    for _ in range(50):
        mid = (lo + hi) / 2
        if ov(mid, line) < po:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def matrix(lh, la):
    ph = [P(lh, i) for i in range(10)]; pa = [P(la, j) for j in range(10)]
    return [(i, j, ph[i] * pa[j]) for i in range(10) for j in range(10)]


RES = [lambda i, j: i > j, lambda i, j: i == j, lambda i, j: i < j]
LINES = {"2.5 언더": lambda i, j: i + j <= 2, "2.5 오버": lambda i, j: i + j >= 3, "3.5 언더": lambda i, j: i + j <= 3, "3.5 오버": lambda i, j: i + j >= 4}
ROWS = {"홈 승": (0,), "무": (1,), "원정 승": (2,), "홈 안 짐": (0, 1), "원정 안 짐": (1, 2)}

G = []
for r in rows:
    lam = r.get("lam"); o = r.get("odds") or {}
    if not lam or lam.get("h") is None or o.get("ou") is None:
        continue
    do, du = dec(o.get("over")), dec(o.get("under"))
    if not do or not du:
        continue
    po = (1 / do) / (1 / do + 1 / du); line = float(o["ou"])
    x = {a["sel"]: a for a in r.get("alts") or [] if a["mkt"] == "승무패"}
    if not all(k in x and x[k].get("imp") is not None for k in ("h", "d", "a")):
        continue
    q = [(x[k]["p"] + x[k]["imp"]) / 2 for k in ("h", "d", "a")]; t = sum(q); fin = [v / t for v in q]
    mimp = [x[k]["imp"] for k in ("h", "d", "a")]; t2 = sum(mimp); mimp = [v / t2 for v in mimp]
    lh, la = float(lam["h"]), float(lam["a"]); mm = lh + la
    k = (0.2 * mm + 0.8 * ouMu(line, po)) / mm
    Madj = matrix(lh * k, la * k); Mraw = matrix(lh, la)
    hs, as_ = r["hs"], r["as"]
    G.append(dict(Madj=Madj, Mraw=Mraw, fin=fin, mimp=mimp, po=po, line=line, hs=hs, as_=as_, late=r["date"] >= cut))
print(f"경기 {len(G)}")


def cells(g, mode):
    """6칸(승·무·패 × 2.5/3.5 언더·오버) + 안 짐 줄 확률. mode: show / noadj / raw / indep"""
    M = g["Mraw"] if mode == "raw" else g["Madj"]
    pr = lambda f: sum(v for i, j, v in M if f(i, j))
    base = [pr(f) for f in RES]
    kf = [g["fin"][k] / base[k] if mode == "show" and base[k] > 0 else 1 for k in range(3)]
    out = {}
    for rn, ks in ROWS.items():
        for ln, lf in LINES.items():
            if mode == "indep":
                pres = sum(g["fin"][k] for k in ks)
                pl = pr(lf) / 1.0   # 골 쪽은 화면 행렬의 합친 확률(배당 반영)
                out[(rn, ln)] = pres * pl
            else:
                out[(rn, ln)] = sum(kf[k] * pr(lambda i, j, k=k: RES[k](i, j) and lf(i, j)) for k in ks)
    return out


def actual(g, rn, ln):
    i, j = g["hs"], g["as_"]
    return any(RES[k](i, j) for k in ROWS[rn]) and LINES[ln](i, j)


print("\n[칸 확률 구간별 실제 (화면 방식, 20칸 모두)]")
B = ((0, .05), (.05, .1), (.1, .2), (.2, .3), (.3, .4), (.4, .5), (.5, .6), (.6, .7), (.7, 1.01))
allc = []
for g in G:
    c = cells(g, "show")
    for key, p in c.items():
        allc.append((p, actual(g, *key), g["late"]))
for a, b in B:
    xs = [x for x in allc if a <= x[0] < b]
    if xs:
        e = [x for x in xs if not x[2]]; l = [x for x in xs if x[2]]
        f = lambda L: f"{sum(x[1] for x in L) / len(L) * 100:5.1f}%" if L else "  -  "
        print(f"  {a * 100:3.0f}~{b * 100:3.0f}%: {len(xs):5d}칸 예상 {sum(x[0] for x in xs) / len(xs) * 100:5.1f}% 실제 {f(xs)} (앞 {f(e)} / 뒤 {f(l)})")

print("\n[틀린 정도 비교: 6칸(승·무·패 × 언더·오버) 기준선마다, 낮을수록 좋음]")
for ln in ("2.5", "3.5"):
    for mode, nm in (("show", "화면 방식"), ("noadj", "결과 줄 맞춤 없음"), ("raw", "모델 그대로"), ("indep", "따로 곱")):
        ll = []; br = []
        for g in G:
            c = cells(g, mode)
            ps = [c[(rn, f"{ln} {s}")] for rn in ("홈 승", "무", "원정 승") for s in ("언더", "오버")]
            t = sum(ps); ps = [p / t for p in ps]
            acts = [actual(g, rn, f"{ln} {s}") for rn in ("홈 승", "무", "원정 승") for s in ("언더", "오버")]
            ll.append(-math.log(max(1e-6, sum(p for p, a in zip(ps, acts) if a))))
            br.append(sum((p - a) ** 2 for p, a in zip(ps, acts)))
        e = [v for v, g in zip(ll, G) if not g["late"]]; l = [v for v, g in zip(ll, G) if g["late"]]
        print(f"  {ln} {nm:12s} 틀린 정도 {sum(ll) / len(ll):.4f} (앞 {sum(e) / len(e):.4f} / 뒤 {sum(l) / len(l):.4f}) 제곱 {sum(br) / len(br):.4f}")

print("\n[가장 높은 칸(테두리) 고르기 — 기준선마다 6칸 중 1등]")
for ln in ("2.5", "3.5"):
    hit = []; pp = []
    for g in G:
        c = cells(g, "show")
        best = max(((rn, f"{ln} {s}") for rn in ("홈 승", "무", "원정 승") for s in ("언더", "오버")), key=lambda k: c[k])
        hit.append(actual(g, *best)); pp.append(c[best])
    print(f"  {ln}: {len(hit)}경기 예상 {sum(pp) / len(pp) * 100:.1f}% 실제 {sum(hit) / len(hit) * 100:.1f}%")
    for a, b in ((0, .3), (.3, .4), (.4, .5), (.5, 1)):
        xs = [(h, p) for h, p in zip(hit, pp) if a <= p < b]
        if xs:
            print(f"     1등 칸 {a * 100:.0f}~{b * 100:.0f}%: {len(xs)}경기 예상 {sum(p for h, p in xs) / len(xs) * 100:.1f}% 실제 {sum(h for h, p in xs) / len(xs) * 100:.1f}%")

print("\n[언오버 기준선별 (화면 방식 vs 모델 그대로) — 오버 확률 예상 vs 실제]")
for L in (1.5, 2.5, 3.5, 4.5):
    pa = []; pr_ = []; act = []
    for g in G:
        pa.append(sum(v for i, j, v in g["Madj"] if i + j > L)); pr_.append(sum(v for i, j, v in g["Mraw"] if i + j > L)); act.append(g["hs"] + g["as_"] > L)
    bs = lambda P_: sum((p - a) ** 2 for p, a in zip(P_, act)) / len(act)
    print(f"  {L}: 실제 오버 {sum(act) / len(act) * 100:.1f}% | 화면 예상 {sum(pa) / len(pa) * 100:.1f}% (제곱 {bs(pa):.4f}) | 모델 그대로 {sum(pr_) / len(pr_) * 100:.1f}% (제곱 {bs(pr_):.4f})")
mk = [g for g in G if g["line"] in (2.5, 3.5)]
act = [g["hs"] + g["as_"] > g["line"] for g in mk]
for nm, P_ in (("배당", [g["po"] for g in mk]), ("화면", [sum(v for i, j, v in g["Madj"] if i + j > g["line"]) for g in mk]), ("모델", [sum(v for i, j, v in g["Mraw"] if i + j > g["line"]) for g in mk])):
    print(f"  배당 라인(2.5·3.5) {len(mk)}경기 {nm}: 예상 {sum(P_) / len(P_) * 100:.1f}% 실제 {sum(act) / len(act) * 100:.1f}% 제곱 {sum((p - a) ** 2 for p, a in zip(P_, act)) / len(act):.4f}")
