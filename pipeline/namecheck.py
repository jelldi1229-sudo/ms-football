"""12-19 FotMob 예상 라인업 이름 중 우리 선수표와 안 맞는 이름 찾기 (예정 경기 전부)."""
import os, sys, difflib, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load, parse_utc
import model as MD
ab = (load(os.path.join(CACHE, "absences.json"), {}) or {}).get("teams", {})
ms = load(os.path.join(CACHE, "matches.json"), []) or []
book = MD.Book(ms)
now = dt.datetime.now(dt.timezone.utc)
up = [m for m in ms if not m.get("done") and now < parse_utc(m["date"]) < now + dt.timedelta(days=3)]
miss = []
for m in up:
    for s in "ha":
        tid = m[s]["id"]; a = ab.get(str(tid)) or ab.get(tid) or {}
        pred = a.get("pred") or []
        if not pred: continue
        P, _, _ = MD.team_players(book, tid, parse_utc(m["date"]))
        for n in pred:
            if not MD.find_player(P, n):
                cands = sorted(P.values(), key=lambda q: -difflib.SequenceMatcher(None, MD.name_key(n) if hasattr(MD, "name_key") else n.lower(), q["name"].lower()).ratio())[:2]
                miss.append((m[s]["name"], n, [c["name"] for c in cands], round(max([0] + [c["share_r"] for c in cands if True]), 2)))
print("못 찾은 이름", len(miss))
for x in miss: print(" ", x)
