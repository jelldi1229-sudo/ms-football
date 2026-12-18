"""12-19 승 픽은 그대로 두고, '마핸도 같이 걸 만한 경기'를 찾기 (사용자 요청). 마핸 = 그 팀 쪽 주 핸디 라인 −1.5 등(2골 차+ 승).
조건 하나·둘 겹침을 다 보고, 앞/뒤 기간 모두 이익 + 30경기 이상인 것만 출력."""
import os, sys, math, itertools
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load, BIG_CLUBS
import build
from mhtest import dec, prof, margin_p, M, cut
def mh(r, sl, od):
    res = build.settle({"mkt": "핸디", "sel": r["sel"], "line": sl if r["sel"] == "h" else -sl}, r["hs"], r["as"])
    return prof(res, od), res > 0
_ms = {str(m["id"]): m for m in (load(os.path.join(CACHE, "matches.json"), []) or [])}
F = []
for r, sl, od in M:
    _m = _ms.get(str(r["id"])) or {}
    lam = r.get("lam") or {}
    P = margin_p(lam["h"], lam["a"], r["sel"]) if lam else {}
    p2 = sum(v for k, v in P.items() if k >= 2) if P else None
    pw = sum(v for k, v in P.items() if k >= 1) if P else None
    alt = next((a for a in (r.get("alts") or []) if a["mkt"] == "핸디" and a["sel"] == r["sel"]), {})
    pro = r.get("pro") or []
    nm = ((_m.get("h") if r["sel"] == "h" else _m.get("a")) or {}).get("name") or ""
    c = {
        "승60~65": 0.60 <= r["fin"] < 0.65, "승65~70": 0.65 <= r["fin"] < 0.70, "승70+": r["fin"] >= 0.70, "승65+": r["fin"] >= 0.65,
        "2골+35~45": p2 is not None and 0.35 <= p2 < 0.45, "2골+40~50": p2 is not None and 0.40 <= p2 < 0.50, "2골+45+": p2 is not None and p2 >= 0.45,
        "2골/승 0.55+": bool(p2 and pw and p2 / pw >= 0.55), "2골/승 0.6+": bool(p2 and pw and p2 / pw >= 0.6),
        "마핸 모델>배당": bool(alt) and alt.get("p", 0) > (alt.get("imp") or 1), "마핸 모델>배당 3%p": bool(alt) and alt.get("p", 0) - (alt.get("imp") or 1) >= 0.03,
        "마핸 배당 1.9+": od >= 1.9, "마핸 배당 2.1+": od >= 2.1, "마핸 배당 1.9 미만": od < 1.9,
        "홈 승": r["sel"] == "h", "원정 승": r["sel"] == "a",
        "그림 5": r.get("aligned", 0) >= 5, "그림 4+": r.get("aligned", 0) >= 4,
        "상성": "상성" in pro, "흐름": "흐름" in pro, "일정": "일정" in pro, "라인업": "라인업" in pro, "홈·원정": "홈·원정" in pro,
        "큰 구단": nm.lower() in BIG_CLUBS,
        "추천 통과": build.rec_ok(dict(mkt=r["mkt"], sel=r["sel"], fin=r["fin"], p=r["p"], pro=pro, od=r["od"], first={"mkt": r["mkt"], "sel": r["sel"], "fin": r["fin"], "pro": pro, "od": r["od"]}, lineup=True), r.get("comp")),
    }
    pf, hit = mh(r, sl, od)
    F.append((c, pf, hit, r["date"] >= cut, od, r))
keys = list(F[0][0].keys())
def stat(S):
    n = len(S); e = [x for x in S if not x[3]]; l = [x for x in S if x[3]]
    roi = lambda q: sum(x[1] for x in q) / len(q) * 100 if q else float("nan")
    return n, sum(x[2] for x in S) / n * 100, roi(S), roi(e), roi(l), len(e), len(l), sum(x[4] for x in S) / n
print("마핸 전체:", "%d경기 %.1f%% 수익 %+.1f%% (앞 %+.1f / 뒤 %+.1f) 앞 %d 뒤 %d 평균 배당 %.2f" % stat(F))
out = []
for k in keys:
    S = [x for x in F if x[0][k]]
    if len(S) >= 20: out.append((k,) + stat(S))
for a, b in itertools.combinations(keys, 2):
    S = [x for x in F if x[0][a] and x[0][b]]
    if len(S) >= 30: out.append((a + " + " + b,) + stat(S))
print("\n[하나씩 (20경기+)]")
for o in out:
    if " + " not in o[0]: print("  %-26s %3d경기 %5.1f%% 수익 %+6.1f%% (앞 %+6.1f / 뒤 %+6.1f) 앞 %d 뒤 %d 배당 %.2f" % o)
print("\n[둘 겹침, 30경기+, 앞·뒤 모두 이익]")
for o in sorted([o for o in out if " + " in o[0] and o[4] > 0 and o[5] > 0 and o[6] >= 10 and o[7] >= 10], key=lambda o: -o[3])[:25]:
    print("  %-34s %3d경기 %5.1f%% 수익 %+6.1f%% (앞 %+6.1f / 뒤 %+6.1f) 앞 %d 뒤 %d 배당 %.2f" % o)
print("\n둘 겹침 조건 수:", sum(1 for o in out if " + " in o[0]), " 그중 앞·뒤 모두 이익:", sum(1 for o in out if " + " in o[0] and o[4] > 0 and o[5] > 0))
