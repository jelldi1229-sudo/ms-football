"""배당 출처 비교 시험 (사이트에는 쓰지 않음, 결과만 출력).

football-data.co.uk 의 이번 시즌 CSV(유럽 13개 리그, 여러 업체 평균·bet365 마감 배당)를
지금 쓰는 ESPN 배당과 같은 경기끼리 맞춰서, 어느 쪽 확률이 실제 결과를 더 잘 맞히는지(틀린 정도) 본다.
"""
import os, sys, io, csv, math, urllib.request, datetime as dt
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load, parse_utc
import model as MD
from injuries import sim

FD = {"eng.1": "E0", "eng.2": "E1", "sco.1": "SC0", "esp.1": "SP1", "esp.2": "SP2", "ita.1": "I1", "ita.2": "I2",
      "ger.1": "D1", "fra.1": "F1", "ned.1": "N1", "bel.1": "B1", "por.1": "P1", "tur.1": "T1"}
SEASON = "2627"


def fnum(x):
    try:
        v = float(x)
        return v if v > 1 else None
    except Exception:
        return None


def norm(ps):
    if not all(ps):
        return None
    ps = [1 / p for p in ps]
    s = sum(ps)
    return [p / s for p in ps]


def main():
    ms = load(os.path.join(CACHE, "matches.json"))
    by = defaultdict(list)
    for m in ms:
        if m["comp"] in FD and m["done"] and m.get("hs") is not None:
            by[(m["comp"], parse_utc(m["date"]).date())].append(m)
    L = defaultdict(lambda: [0.0, 0])   # 이름 → [틀린 정도 합, 경기 수]
    LO = defaultdict(lambda: [0.0, 0])
    per_comp = defaultdict(lambda: defaultdict(lambda: [0.0, 0]))
    matched = 0
    for comp, code in FD.items():
        try:
            raw = urllib.request.urlopen(f"https://www.football-data.co.uk/mmz4281/{SEASON}/{code}.csv", timeout=30).read().decode("utf-8-sig", "ignore")
        except Exception as e:
            print("못 받음", comp, e); continue
        for row in csv.DictReader(io.StringIO(raw)):
            try:
                d = dt.datetime.strptime(row["Date"], "%d/%m/%Y").date()
            except Exception:
                continue
            cands = by[(comp, d)] + by[(comp, d - dt.timedelta(days=1))] + by[(comp, d + dt.timedelta(days=1))]
            best, bs = None, 0
            for m in cands:
                sc = sim(row["HomeTeam"], m["h"]["name"]) + sim(row["AwayTeam"], m["a"]["name"])
                if sc > bs:
                    best, bs = m, sc
            if not best or bs < 1.2:
                continue
            m = best
            od = (MD.summ(m["id"]) or {}).get("odds") or {}
            pe = [MD.am_to_p(od.get(k)) for k in ("h", "d", "a")]
            if not all(pe):
                continue
            s = sum(pe); pe = [p / s for p in pe]
            res = 0 if m["hs"] > m["as"] else (1 if m["hs"] == m["as"] else 2)
            srcs = {"ESPN(지금)": pe,
                    "bet365 마감": norm([fnum(row.get(k)) for k in ("B365CH", "B365CD", "B365CA")]),
                    "여러 업체 평균 마감": norm([fnum(row.get(k)) for k in ("AvgCH", "AvgCD", "AvgCA")]),
                    "여러 업체 평균 (마감 전)": norm([fnum(row.get(k)) for k in ("AvgH", "AvgD", "AvgA")]),
                    "가장 높은 배당 묶음 마감": norm([fnum(row.get(k)) for k in ("MaxCH", "MaxCD", "MaxCA")])}
            if not all(srcs.values()):
                continue
            matched += 1
            for k, p in srcs.items():
                v = -math.log(max(p[res], 1e-9))
                L[k][0] += v; L[k][1] += 1
                per_comp[comp][k][0] += v; per_comp[comp][k][1] += 1
            # 언오버 2.5
            if od.get("ou") == 2.5 and od.get("over") and od.get("under"):
                po, pu = MD.am_to_p(od["over"]), MD.am_to_p(od["under"])
                over = (m["hs"] + m["as"]) > 2.5
                o_srcs = {"ESPN(지금)": po / (po + pu),
                          "bet365 마감": (norm([fnum(row.get("B365C>2.5")), fnum(row.get("B365C<2.5"))]) or [None])[0],
                          "여러 업체 평균 마감": (norm([fnum(row.get("AvgC>2.5")), fnum(row.get("AvgC<2.5"))]) or [None])[0]}
                if all(o_srcs.values()):
                    for k, p in o_srcs.items():
                        LO[k][0] += -math.log(max(p if over else 1 - p, 1e-9)); LO[k][1] += 1
    print(f"맞춘 경기 {matched}")
    print("승무패 틀린 정도 (낮을수록 좋음):")
    for k, (s, n) in sorted(L.items(), key=lambda x: x[1][0] / max(x[1][1], 1)):
        print(f"  {k}: {s/n:.4f} ({n}경기)")
    print("언오버 2.5 틀린 정도:")
    for k, (s, n) in sorted(LO.items(), key=lambda x: x[1][0] / max(x[1][1], 1)):
        print(f"  {k}: {s/n:.4f} ({n}경기)")
    print("리그별 승무패 (ESPN vs 여러 업체 평균 마감):")
    for c, d in per_comp.items():
        a, b = d["ESPN(지금)"], d["여러 업체 평균 마감"]
        if a[1]:
            print(f"  {c}: ESPN {a[0]/a[1]:.4f} / 평균 {b[0]/b[1]:.4f} ({a[1]}경기)")


if __name__ == "__main__":
    main()
