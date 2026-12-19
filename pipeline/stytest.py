"""12-20 경기 스타일 → 언오버 시험 (run-test 에 stytest). 그 경기 전 기록만 씀. 리그 평균도 그 전 경기로."""
import os, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CACHE, MAIN, load, parse_utc
import model as MD

ms = [m for m in (load(os.path.join(CACHE, "matches.json"), []) or []) if m.get("done") and m.get("hs") is not None and m["comp"] in MAIN]
ms.sort(key=lambda m: m["date"])
book = MD.Book(ms)


def dec(a):
    try:
        a = float(a)
        return 1 + (a / 100 if a > 0 else 100 / -a)
    except Exception:
        return None


LG = defaultdict(lambda: {"pace": [], "sp": [0, 0], "sh": []})
R = []
for m in ms:
    if m["date"] < "2025-08-01":
        continue
    s = MD.summ(m["id"])
    if not s:
        continue
    kick = parse_utc(m["date"])
    key = (m["comp"], MD.season_start(kick))
    L = LG[key]
    o = s.get("odds") or {}
    ln, ov, un = o.get("ou"), dec(o.get("over")), dec(o.get("under"))
    if ln is not None and ov and un and len(L["pace"]) >= 30:
        ph = MD._prof(MD._team_rows(book, m["h"]["id"], kick)); pa = MD._prof(MD._team_rows(book, m["a"]["id"], kick))
        if ph and pa:
            lp = sum(L["pace"]) / len(L["pace"]); lsp = L["sp"][0] / max(L["sp"][1], 1); lsh = sum(L["sh"]) / len(L["sh"])
            tot = m["hs"] + m["as"]
            res = 1 if tot > ln else (-1 if tot < ln else 0)
            io, iu = 1 / ov, 1 / un
            R.append({"d": m["date"], "pace": ((ph["pace"] + pa["pace"]) / 2) / lp, "res": res, "ov": ov, "un": un, "imp": io / (io + iu),
                      "sp": (ph["spf"] or 0) >= lsp * 1.3 and (pa["spa"] or 0) >= lsp * 1.3 or (pa["spf"] or 0) >= lsp * 1.3 and (ph["spa"] or 0) >= lsp * 1.3,
                      "shv": (ph["sh"] + pa["sh"]) / 2 / lsh, "ln": ln})
    st = s.get("stats") or {}
    if len(st) == 2:
        L["pace"].append(sum(float(v.get("totalShots") or 0) for v in st.values()))
        for v in st.values():
            L["sh"].append(float(v.get("totalShots") or 0))
    for e in s.get("ev") or []:
        t = str(e[0])
        if ("goal" in t or "penalty---scored" in t) and "own" not in t:
            L["sp"][1] += 1
            L["sp"][0] += 1 if ("header" in t or "free-kick" in t or "penalty" in t) else 0


def agg(xs, side):
    xs = [x for x in xs if x["res"] != 0 or True]
    n = len(xs)
    if not n:
        return "0"
    w = sum(1 for x in xs if (x["res"] > 0 if side == "o" else x["res"] < 0))
    pr = sum(((x["ov"] if side == "o" else x["un"]) - 1) if (x["res"] > 0 if side == "o" else x["res"] < 0) else (0 if x["res"] == 0 else -1) for x in xs)
    im = sum((x["imp"] if side == "o" else 1 - x["imp"]) for x in xs) / n
    return f"{n}경기 {'오버' if side == 'o' else '언더'} {w / n * 100:.1f}% (배당 {im * 100:.1f}%) 수익 {pr / n * 100:+.1f}%"


def per(lab, f, side):
    xs = [x for x in R if f(x)]
    a = [x for x in xs if x["d"] < "2026-07-01"]; b = [x for x in xs if "2026-07-01" <= x["d"] < "2026-11-05"]; c = [x for x in xs if x["d"] >= "2026-11-05"]
    print(f"{lab}: {agg(xs, side)} | 지난 시즌 {agg(a, side)} | 이번 앞 {agg(b, side)} | 이번 뒤 {agg(c, side)}")


print("전체", len(R))
per("모두 오버", lambda x: True, "o")
for lo, hi in ((0, 0.85), (0.85, 0.92), (0.92, 1.08), (1.08, 1.15), (1.15, 9)):
    per(f"경기 속도 {lo}~{hi} 오버", lambda x, lo=lo, hi=hi: lo <= x["pace"] < hi, "o")
per("빠른 경기(1.08+) 오버", lambda x: x["pace"] >= 1.08, "o")
per("느린 경기(0.92 이하) 언더", lambda x: x["pace"] <= 0.92, "u")
per("세트피스 맞물림 오버", lambda x: x["sp"], "o")
for lo, hi in ((0, 0.85), (0.85, 1.15), (1.15, 9)):
    per(f"두 팀 슈팅량 {lo}~{hi} 오버", lambda x, lo=lo, hi=hi: lo <= x["shv"] < hi, "o")
for L in (2.5, 3.5):
    per(f"{L} 라인 빠른 경기 오버", lambda x, L=L: x["ln"] == L and x["pace"] >= 1.08, "o")
    per(f"{L} 라인 느린 경기 언더", lambda x, L=L: x["ln"] == L and x["pace"] <= 0.92, "u")
