"""12-19 복기용: 실제 기록에서 보인 약점·강점 후보를 지난 경기 시험(cache/backtest_rows.json)으로 같이 확인.
추천을 더 적고 단단하게 만드는 거르기·회차당 상위 n개 고르기를 비교한다. (run-test 에 rvtest)"""
import os, sys, datetime as dt
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import build

rows = load(os.path.join(CACHE, "backtest_rows.json"), []) or []
ms = {m["id"]: m for m in (load(os.path.join(CACHE, "matches.json"), []) or [])}
CUT = "2026-11-05"


def rnd(r):  # 회차: 한국 시간 오전 10시로 나눔
    t = dt.datetime.fromisoformat(ms[r["id"]]["date"].replace("Z", "+00:00")) + dt.timedelta(hours=9) - dt.timedelta(hours=10)
    return t.date().isoformat()


def side(r):
    if r["mkt"] == "언오버":
        return "언더" if r.get("dir") == -2 else "오버"
    if r["mkt"] == "승무패":
        return "승무패"
    ln = r["line"] if r.get("sel") == "h" else -r["line"]
    return "플핸" if ln > 0 else "마핸"


rec = []
for r in rows:
    f = {"mkt": r["mkt"], "sel": r.get("sel"), "fin": r.get("fin"), "p": r.get("p"), "pro": r.get("pro") or [], "od": r.get("od"), "line": r.get("line")}
    p = dict(f, first=f, cl=r.get("cl"), g4=r.get("g4"), lineup=True)
    if build.rec_ok(p, r.get("comp")):
        rec.append(r)


def agg(lst, rounds=True):
    n = len(lst)
    if not n:
        return "0경기"
    hit = sum(1 for r in lst if r["res"] > 0); miss = sum(1 for r in lst if r["res"] < 0)
    pr = sum(r["profit"] for r in lst)
    a = [r for r in lst if ms[r["id"]]["date"] < CUT]; b = [r for r in lst if ms[r["id"]]["date"] >= CUT]
    f = lambda L: f"{sum(r['profit'] for r in L)/len(L)*100:+.1f}" if L else "–"
    rs = defaultdict(int)
    for r in lst:
        rs[rnd(r)] += 1
    od = sum(r["od"] for r in lst) / n
    return (f"{n}경기 {hit/max(hit+miss,1)*100:.1f}% 수익 {pr/n*100:+.1f}% (앞 {f(a)} / 뒤 {f(b)}) 이익 {pr:+.1f}배 · 평균 배당 {od:.2f}"
            + (f" · 회차 {len(rs)}개 평균 {n/len(rs):.1f}개" if rounds else ""))


print("시험 전체 첫 픽:", agg(rows, False))
print("지금 추천 기준(원래 추천만):", agg(rec))
print("\n[추천 안 종류]")
for k in ("승무패", "플핸", "마핸", "오버", "언더"):
    print(f"  {k}: {agg([r for r in rec if side(r)==k], False)}")
print("\n[첫 픽 전체 종류]")
for k in ("승무패", "플핸", "마핸", "오버", "언더"):
    print(f"  {k}: {agg([r for r in rows if side(r)==k], False)}")

F = {
    "최종 60%+": lambda r: (r.get("fin") or 0) >= 0.60,
    "최종 62%+": lambda r: (r.get("fin") or 0) >= 0.62,
    "승무패 배당 1.40 미만 뺌": lambda r: not (r["mkt"] == "승무패" and r["od"] < 1.40),
    "흐름 같은 쪽 필수": lambda r: "흐름" in (r.get("pro") or []),
    "라인업 같은 쪽 필수": lambda r: "라인업" in (r.get("pro") or []),
    "라인업+흐름 필수": lambda r: {"라인업", "흐름"} <= set(r.get("pro") or []),
    "그림 4/5 뺌": lambda r: r.get("aligned") != 4,
    "그림 5/5만": lambda r: r.get("aligned") == 5,
    "모델−배당 +3%p 이상": lambda r: (r.get("p") or 0) - (r.get("imp") or 0) >= 0.03,
    "모델−배당 0 이상": lambda r: (r.get("p") or 0) - (r.get("imp") or 0) >= 0,
    "승무패만": lambda r: r["mkt"] == "승무패",
    "핸디만": lambda r: r["mkt"] == "핸디",
    "배당 1.40~1.55만": lambda r: 1.40 <= r["od"] < 1.55,
    "배당 1.40 이상": lambda r: r["od"] >= 1.40,
}
print("\n[추천에 거르기 하나씩 더]")
for k, fn in F.items():
    print(f"  {k}: {agg([r for r in rec if fn(r)])}")
print("\n[거르기 둘]")
ks = list(F)
for i in range(len(ks)):
    for j in range(i + 1, len(ks)):
        L = [r for r in rec if F[ks[i]](r) and F[ks[j]](r)]
        if len(L) >= 60:
            a = [r for r in L if ms[r["id"]]["date"] < CUT]; b = [r for r in L if ms[r["id"]]["date"] >= CUT]
            if a and b and sum(x["profit"] for x in a) > 0 and sum(x["profit"] for x in b) > 0:
                print(f"  {ks[i]} + {ks[j]}: {agg(L)}")

print("\n[회차마다 상위 n개만]")
by = defaultdict(list)
for r in rec:
    by[rnd(r)].append(r)
SC = {
    "최종 확률 높은 순": lambda r: r.get("fin") or 0,
    "모델−배당 큰 순": lambda r: (r.get("p") or 0) - (r.get("imp") or 0),
    "그림 많은 순→최종": lambda r: ((r.get("aligned") or 0), r.get("fin") or 0),
    "기대 수익(최종×배당) 큰 순": lambda r: (r.get("fin") or 0) * r["od"],
}
for name, fn in SC.items():
    for k in (1, 2, 3, 4, 5):
        L = [x for v in by.values() for x in sorted(v, key=fn, reverse=True)[:k]]
        print(f"  {name} {k}개: {agg(L)}")
