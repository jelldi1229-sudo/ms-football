"""FotMob 시험: 컵대회 일정 받기 + 오늘 경기 페이지에서 라인업 종류 읽기 (깃허브에서 실행)"""
import os, sys, re, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import injuries as I
CAND = {"eng.fa": (132, "fa-cup"), "eng.league_cup": (133, "efl-cup"), "esp.copa_del_rey": (138, "copa-del-rey"),
        "ita.coppa_italia": (141, "coppa-italia"), "ger.dfb_pokal": (209, "dfb-pokal"), "fra.coupe_de_france": (134, "coupe-de-france"),
        "ned.cup": (235, "knvb-beker"), "por.taca.portugal": (186, "taca-de-portugal"), "uefa.europa.conf": (10216, "conference-league"),
        "esp.super_cup": (139, "super-cup"), "ita.super_cup": (222, "super-cup")}
for c, v in CAND.items():
    I.FM_LEAGUE[c] = v
    I.FAIL[0] = 0
    fx = I.fm_fixtures(c)
    near = [f for f in fx if "2026-12-1" in str(f["t"]) or "2026-12-2" in str(f["t"])]
    print(c, v, "일정", len(fx), "가까운", len(near), near[:2])
I.FAIL[0] = 0
fx = I.fm_fixtures("jpn.1")
today = [f for f in fx if "2026-12-16" in str(f["t"])]
print("J1 오늘", today[:3])
for f in today[:2]:
    I.FAIL[0] = 0
    d = I.fm_match(f)
    t, lt = I.parse_unavail(d) if d else ([], None)
    print("페이지", f.get("url"), "라인업 종류", lt, [len(x["xi"]) for x in t])
    try:
        html = I.http_json(I.FOTMOB + f["url"], timeout=25, tries=1) if f.get("url") else None
        s = html if isinstance(html, str) else json.dumps(html)
        print("  글자에서 찾기", re.findall(r'"lineupType":"([^"]+)"', s)[:3], len(s))
    except Exception as e:
        print("  원문 실패", e)
