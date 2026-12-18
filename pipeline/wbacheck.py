"""12-19 빠른 확인: 웨스트브롬–셰필드 FotMob 예상 라인업 이름이 우리 선수 목록과 맞는지."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
import model as MD
ab = load(os.path.join(CACHE, "absences.json"), {}) or {}
ms = load(os.path.join(CACHE, "matches.json"), []) or []
m = next(x for x in ms if str(x["id"]) == "401880078")
for tid in ("383", "398"):
    a = ab.get(tid) or ab.get(int(tid)) or {}
    print("팀", tid, "ptype", a.get("ptype"), "pred", a.get("pred"))
    try:
        P, lineups, _ = MD.team_players(MD.Book(ms), tid, MD.parse_utc(m["date"]))
    except Exception as e:
        print("  선수표 실패", e); P = None
    if P:
        for n in a.get("pred") or []:
            q = MD.find_player(P, n)
            print("   ", n, "->", q["name"] if q else "못 찾음")
        reg = sorted(P.values(), key=lambda q: -q["share_r"])[:14]
        print("  자주 선발:", [(q["name"], round(q["share_r"], 2), q.get("g")) for q in reg])
