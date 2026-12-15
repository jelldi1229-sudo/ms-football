"""배당이 어긋나는 경기 시험 (사이트에는 쓰지 않음). 먼저 python3 pipeline/backtest.py 를 돌릴 것.

1) 큰 구단 웃돈: 인기 구단이 나오는 경기에서 상대팀이 배당 예상보다 더 이겼나 (마감 배당 기준, 같은 돈 걸면 수익은?)
2) 서브픽을 '이유'로 나누기: 모델이 배당보다 높게 본 큰 배당(1.9+) 픽을, 라인업(확정 결장) 때문인지 아닌지로 나눠 성적 비교
3) 배당 움직임(유럽 13개 리그, football-data.co.uk 지난+이번 시즌): 처음 배당 → 마감 배당이 크게 움직인 쪽이 실제로 어땠나
"""
import os, sys, io, csv, math, urllib.request, datetime as dt
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MAIN, NOSTAT, load, parse_utc
import model as MD
import build

CUT = "2026-11-05"
BIG = ["Arsenal", "Chelsea", "Liverpool", "Manchester City", "Manchester United", "Tottenham Hotspur",
       "Real Madrid", "Barcelona", "Atletico Madrid", "Atlético Madrid", "Juventus", "Internazionale", "AC Milan", "Napoli", "AS Roma",
       "Bayern Munich", "Borussia Dortmund", "Paris Saint-Germain", "Marseille", "Ajax", "PSV Eindhoven", "Feyenoord",
       "Benfica", "FC Porto", "Sporting CP", "Galatasaray", "Fenerbahce", "Fenerbahçe", "Besiktas", "Beşiktaş", "Celtic", "Rangers",
       "Al Hilal", "Al Nassr", "Al Ittihad", "Al Ahli", "Club Brugge", "Anderlecht"]
BIGS = {b.lower() for b in BIG}


def dec(am):
    if am in (None, 0): return None
    am = float(am); return 1 + (am / 100 if am > 0 else 100 / -am)


def big(name):
    return (name or "").lower() in BIGS


def agg(L):
    n = len(L)
    if not n: return "0경기"
    hit = sum(1 for r, _ in L if r > 0); miss = sum(1 for r, _ in L if r < 0)
    return f"{n}경기 적중 {hit/max(hit+miss,1)*100:.1f}% 수익률 {sum(p for _, p in L)/n*100:+.1f}%"


def prof(res, od):
    return {1: od - 1, 0.5: (od - 1) / 2, 0: 0, -0.5: -0.5, -1: -1}[res]


def part1(ms):
    print("[1] 큰 구단 웃돈 (이번 시즌, ESPN 마감 배당)")
    names = set()
    rows = defaultdict(list)   # 이름 → [(결과, 수익, 날짜)]
    imp_sum = defaultdict(lambda: [0.0, 0])
    for m in ms:
        if m["comp"] not in MAIN or m["comp"] in NOSTAT: continue
        hb, ab = big(m["h"]["name"]), big(m["a"]["name"])
        if hb == ab: continue
        o = (MD.summ(m["id"]) or {}).get("odds") or {}
        oh, od_, oa = dec(o.get("h")), dec(o.get("d")), dec(o.get("a"))
        if not (oh and od_ and oa): continue
        names.add(m["h"]["name"] if hb else m["a"]["name"])
        s = 1 / oh + 1 / od_ + 1 / oa
        bs, os_ = ("h", "a") if hb else ("a", "h")
        res = "h" if m["hs"] > m["as"] else ("a" if m["hs"] < m["as"] else "d")
        ob, oo = (oh, oa) if hb else (oa, oh)
        where = "큰 구단 홈" if hb else "큰 구단 원정"
        for key in (where, "전체"):
            rows[key + " · 큰 구단 승"].append((1 if res == bs else -1, (ob - 1) if res == bs else -1, m["date"]))
            rows[key + " · 상대 승"].append((1 if res == os_ else -1, (oo - 1) if res == os_ else -1, m["date"]))
            rows[key + " · 무승부"].append((1 if res == "d" else -1, (od_ - 1) if res == "d" else -1, m["date"]))
            # 아시안 핸디: 상대 쪽
            if o.get("spread") is not None and o.get("hs") and o.get("as"):
                sel = os_; line = o["spread"] if sel == "h" else -o["spread"]
                pk = {"mkt": "핸디", "sel": sel, "line": o["spread"]}
                r = build.settle(pk, m["hs"], m["as"]); odd = dec(o["hs"] if sel == "h" else o["as"])
                if r is not None and odd:
                    rows[key + " · 상대 핸디"].append((r, prof(r, odd), m["date"]))
            ib = (1 / ob) / s
            v = imp_sum[key]; v[0] += ib; v[1] += 1
    print("  잡힌 큰 구단:", ", ".join(sorted(names))[:400])
    for key in ("전체", "큰 구단 홈", "큰 구단 원정"):
        n = imp_sum[key][1]
        if not n: continue
        wins = [x for x in rows[key + " · 큰 구단 승"] if x[0] > 0]
        print(f"  [{key}] {n}경기 · 배당이 본 큰 구단 승률 {imp_sum[key][0]/n*100:.1f}% vs 실제 {len(wins)/n*100:.1f}%")
        for k in ("큰 구단 승", "상대 승", "무승부", "상대 핸디"):
            L = rows[f"{key} · {k}"]
            a = [x[:2] for x in L if x[2] < CUT]; b = [x[:2] for x in L if x[2] >= CUT]
            print(f"     {k}: {agg([x[:2] for x in L])} | 앞 {agg(a)} | 뒤 {agg(b)}")


def part2(rows):
    print("\n[2] 서브픽(메인과 다른 종류, 배당 1.9+, 모델이 배당보다 가장 높게 본 것)을 이유로 나누기")
    out = defaultdict(list)
    for r in rows:
        o = r.get("odds") or {}; alts = r.get("alts") or []
        best = None
        for c in alts:
            if c.get("mkt") == r["mkt"] or c.get("imp") is None or c.get("p") is None: continue
            odd = dec(o.get(c["sel"])) if c["mkt"] == "승무패" else dec(o.get("hs" if c["sel"] == "h" else "as")) if c["mkt"] == "핸디" else dec(o.get("over" if c["sel"] == "over" else "under"))
            if not odd or odd < 1.9: continue
            e = c["p"] - c["imp"]
            if best is None or e > best[0]: best = (e, c, odd)
        if not best or best[0] <= 0: continue
        e, c, odd = best
        res = build.settle(c, r["hs"], r["as"])
        if res is None: continue
        mg = r.get("mg") or {}
        side = 1 if c.get("sel") == "h" else (-1 if c.get("sel") == "a" else 0)
        lu = (mg.get("라인업", [0, 0])[0] - mg.get("라인업", [0, 0])[1]) * side if side else 0
        x = (res, prof(res, odd), r["date"])
        out["전체"].append(x)
        if side:
            out["라인업이 이 쪽을 밀어줌 (0.05+)" if lu >= 0.05 else "라인업 이유 없음"].append(x)
            if lu >= 0.10: out["라인업이 크게 밀어줌 (0.10+)"].append(x)
            if c["mkt"] == "승무패" and side: out["승무패 역배"].append(x)
        else:
            out["무승부·언오버"].append(x)
        if e >= 0.08: out["모델-배당 8%p 이상"].append(x)
    for k, L in out.items():
        a = [y[:2] for y in L if y[2] < CUT]; b = [y[:2] for y in L if y[2] >= CUT]
        print(f"  {k}: {agg([y[:2] for y in L])} | 앞 {agg(a)} | 뒤 {agg(b)}")


def part3():
    print("\n[3] 배당 움직임 (football-data: 처음 배당 = 금요일쯤 업체 평균, 마감 = 경기 직전 업체 평균)")
    codes = ["E0", "E1", "SC0", "SP1", "SP2", "I1", "I2", "D1", "F1", "N1", "B1", "P1", "T1"]
    B = defaultdict(lambda: [0, 0, 0.0, 0.0, 0.0])   # 움직임 구간 → [수, 실제 맞음, 처음 확률 합, 마감 확률 합, 처음 배당으로 건 수익]
    nrow = 0
    for season in ("2526", "2627"):
        for code in codes:
            try:
                raw = urllib.request.urlopen(f"https://www.football-data.co.uk/mmz4281/{season}/{code}.csv", timeout=30).read().decode("utf-8-sig", "ignore")
            except Exception:
                continue
            for row in csv.DictReader(io.StringIO(raw)):
                try:
                    e = [float(row[k]) for k in ("AvgH", "AvgD", "AvgA")]; c = [float(row[k]) for k in ("AvgCH", "AvgCD", "AvgCA")]
                    hg, ag = int(row["FTHG"]), int(row["FTAG"])
                except Exception:
                    continue
                se = sum(1 / x for x in e); sc = sum(1 / x for x in c)
                res = 0 if hg > ag else (1 if hg == ag else 2)
                nrow += 1
                for i in range(3):
                    pe = (1 / e[i]) / se; pc = (1 / c[i]) / sc; mv = pc - pe
                    lab = ("크게 밀림 (−5%p 이하)" if mv <= -0.05 else "밀림 (−2~−5%p)" if mv <= -0.02 else
                           "거의 그대로" if mv < 0.02 else "몰림 (+2~+5%p)" if mv < 0.05 else "크게 몰림 (+5%p 이상)")
                    v = B[lab]; v[0] += 1; v[1] += res == i; v[2] += pe; v[3] += pc; v[4] += (e[i] - 1) if res == i else -1
    print(f"  경기 {nrow} · 선택지마다(홈·무·원정) 처음→마감 확률 변화로 나눔")
    for lab in ("크게 밀림 (−5%p 이하)", "밀림 (−2~−5%p)", "거의 그대로", "몰림 (+2~+5%p)", "크게 몰림 (+5%p 이상)"):
        n, h, pe, pc, pr = B[lab]
        if n:
            print(f"  {lab}: {n}개 | 실제 {h/n*100:.1f}% | 처음 배당 확률 {pe/n*100:.1f}% | 마감 배당 확률 {pc/n*100:.1f}% | 처음 배당으로 걸었으면 수익률 {pr/n*100:+.1f}%")


def main():
    ms = [m for m in load(os.path.join(CACHE, "matches.json"), []) if m.get("done") and m.get("hs") is not None and m["date"] >= "2026-07-01"]
    rows = [r for r in (load(os.path.join(CACHE, "backtest_rows.json"), []) or []) if r.get("alts") and r.get("odds")]
    part1(ms); part2(rows); part3()


if __name__ == "__main__":
    main()
