"""12-19 빠른 확인: 셰필드 유나이티드 '원정 · 직전 승리 뒤' 경기들에 주요 선수(지금 결장 명단)가 뛰었나."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, load
from model import summ
ms = sorted(load(os.path.join(CACHE, "matches.json"), []) or [], key=lambda m: m["date"])
T = "Sheffield United"
mine = [m for m in ms if m.get("done") and m.get("hs") is not None and T in (m["h"]["name"], m["a"]["name"])]
tid = next(str(m["h"]["id"] if m["h"]["name"] == T else m["a"]["id"]) for m in mine)
KEY = ["Bamford", "Chong", "Donovan", "Doherty", "Seriki", "Rothwell", "One"]
out = []
prev = None
for m in mine:
    home = m["h"]["name"] == T
    gf, ga = (m["hs"], m["as"]) if home else (m["as"], m["hs"])
    if prev is not None and not home and prev == "W":
        s = summ(m["id"]) or {}
        rost = ((s.get("rost") or {}).get(tid) or {}).get("p") or []
        st = {p[1]: (p[3], p[4]) for p in rost}
        played = []
        for k in KEY:
            hit = [n for n in st if n and k in n]
            played.append(f"{k}:" + ("선발" if hit and st[hit[0]][0] else (f"교체{st[hit[0]][1]}분" if hit and st[hit[0]][1] else "없음")))
        opp = m["h"]["name"] if not home else m["a"]["name"]
        out.append(f"{m['date'][:10]} {m['comp']} @{opp} {gf}-{ga} {'2골+' if gf >= 2 else '  '} | " + " ".join(played) + ("" if rost else " (명단 없음)"))
    prev = "W" if gf > ga else ("D" if gf == ga else "L")
print(len(out), "경기")
for x in out[-14:]: print(x)
