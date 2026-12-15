"""홀짝(총 골 수 홀/짝) 시험 (사이트에는 쓰지 않음, 결과만 출력). 먼저 python3 pipeline/backtest.py 를 돌릴 것.

신호 (모두 그 경기 시작 전 자료만 씀):
  모델   : 점수별 확률에서 총 골 홀수 확률
  맞대결 : 두 팀 최근 10년 맞대결 중 홀수로 끝난 비율 (4경기 이상)
  홈팀   : 홈팀 최근 리그 10경기 홀수 비율
  원정팀 : 원정팀 최근 리그 10경기 홀수 비율
  홈팀 홈 : 홈팀 이번·지난 시즌 홈 경기 홀수 비율 (6경기 이상)
  원정팀 원정 : 원정팀 이번·지난 시즌 원정 경기 홀수 비율 (6경기 이상)
신호가 같은 쪽으로 몇 개 겹칠 때 얼마나 맞는지 본다. 배당 1.9 기준 본전은 약 52.6%, 1.85면 54%.
"""
import os, sys, math, datetime as dt
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MAIN, load, parse_utc
import model as MD

CUT = "2026-11-05"


def odd(m):
    return (m["hs"] + m["as"]) % 2 == 1


def share(lst):
    return sum(1 for m in lst if odd(m)) / len(lst) if lst else None


def main(hi=0.65, lo=0.35):
    rows = [r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("bl") and r.get("mg")]
    ms = load(os.path.join(CACHE, "matches.json"))
    byid = {m["id"]: m for m in ms}
    book = MD.Book(ms)
    out = []
    for r in rows:
        m = byid.get(r["id"])
        if not m:
            continue
        t = parse_utc(m["date"]); hid, aid = m["h"]["id"], m["a"]["id"]
        lh = r["bl"][0] * math.exp(sum(v[0] for v in r["mg"].values()))
        la = r["bl"][1] * math.exp(sum(v[1] for v in r["mg"].values()))
        M = MD.score_matrix(lh, la, draw_boost=r.get("db") or 0)
        p_odd = float(sum(M[i, j] for i in range(M.shape[0]) for j in range(M.shape[1]) if (i + j) % 2 == 1))
        sig = {"모델": 1 if p_odd >= 0.5 else -1} if abs(p_odd - 0.5) >= 0.03 else {}   # 모델은 반반에서 3%p 넘게 멀 때만
        h2h = [x for x in book.by_pair[frozenset((hid, aid))] if x["done"] and x.get("hs") is not None
               and parse_utc(x["date"]) < t and parse_utc(x["date"]) > t - dt.timedelta(days=3650)]
        ss = MD.season_start(t) - dt.timedelta(days=365)
        def lg(tid, n=10):
            return [x for x in sorted(book.before(tid, t), key=lambda x: x["date"], reverse=True) if x["comp"] in MAIN][:n]
        hh = [x for x in book.before(hid, t) if x["h"]["id"] == hid and x["comp"] in MAIN and parse_utc(x["date"]) >= ss]
        aa = [x for x in book.before(aid, t) if x["a"]["id"] == aid and x["comp"] in MAIN and parse_utc(x["date"]) >= ss]
        for nm, lst, need in (("맞대결", h2h, 4), ("홈팀", lg(hid), 8), ("원정팀", lg(aid), 8), ("홈팀 홈", hh, 6), ("원정팀 원정", aa, 6)):
            if len(lst) >= need:
                s = share(lst)
                if s >= hi:
                    sig[nm] = 1
                elif s <= lo:
                    sig[nm] = -1
        out.append({"y": 1 if odd(m) else -1, "p": p_odd, "sig": sig, "d": m["date"]})
    n = len(out)
    base = sum(1 for o in out if o["y"] == 1) / max(n, 1)
    print(f"시험 경기 {n} (2026-09-20~) | 실제 홀수 {base*100:.1f}% / 짝수 {(1-base)*100:.1f}% | 기준 홀 {hi:.0%}+ · 짝 {lo:.0%}- ")

    def acc(lst):
        k = len(lst)
        if not k:
            return "0경기"
        return f"{k}경기 {sum(1 for o, s in lst if o['y'] == s)/k*100:.1f}%"

    print("\n[모델만] 홀 확률이 반반에서 얼마나 멀 때")
    for a, b in ((0, 0.02), (0.02, 0.04), (0.04, 0.06), (0.06, 1)):
        L = [(o, 1 if o["p"] >= 0.5 else -1) for o in out if a <= abs(o["p"] - 0.5) < b]
        print(f"  {a*100:.0f}~{b*100:.0f}%p: {acc(L)}  (그중 홀 고름 {sum(1 for o, s in L if s == 1)})")
    print("  '늘 짝' 고르기:", acc([(o, -1) for o in out]))

    print("\n[신호 하나씩] 그 신호가 방향을 낼 때 맞은 비율")
    for nm in ("모델", "맞대결", "홈팀", "원정팀", "홈팀 홈", "원정팀 원정"):
        L = [(o, o["sig"][nm]) for o in out if nm in o["sig"]]
        Lo = [x for x in L if x[1] == 1]; Le = [x for x in L if x[1] == -1]
        print(f"  {nm}: {acc(L)} | 홀이라고 할 때 {acc(Lo)} | 짝이라고 할 때 {acc(Le)}")

    print("\n[겹침] 같은 쪽 신호 수 (반대쪽 신호 0개일 때) → 적중   전체 | 앞 기간 | 뒤 기간")
    for k in range(1, 7):
        L = []
        for o in out:
            v = list(o["sig"].values())
            up, dn = v.count(1), v.count(-1)
            if up == k and dn == 0:
                L.append((o, 1))
            elif dn == k and up == 0:
                L.append((o, -1))
        a = [x for x in L if x[0]["d"] < CUT]; b = [x for x in L if x[0]["d"] >= CUT]
        print(f"  {k}개: {acc(L)} | {acc(a)} | {acc(b)}  (홀 {sum(1 for _, s in L if s == 1)} / 짝 {sum(1 for _, s in L if s == -1)})")
    print("\n[표 차이] (같은 쪽 - 반대쪽)")
    for k in range(1, 7):
        L = []
        for o in out:
            v = list(o["sig"].values()); d = v.count(1) - v.count(-1)
            if abs(d) == k:
                L.append((o, 1 if d > 0 else -1))
        print(f"  {k}: {acc(L)}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a:
        main(*(float(x) for x in a[:2]))
    else:
        for hi, lo in ((0.65, 0.35), (0.7, 0.3), (0.75, 0.25)):
            print("\n==========", hi, lo); main(hi, lo)
