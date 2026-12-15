"""리그 순위표 (ESPN). 자동 갱신 때마다 받아서 site/data/standings.json 에 저장.
{대회: {"name": 이름, "groups": [{"name": 조 이름, "rows": [[팀 id, 한글 이름, 순위, 경기, 승, 무, 패, 득점, 실점, 득실, 승점, 구역 이름, 구역 색]]}], "at": 시각}}
받기 실패한 대회는 예전 것을 그대로 둔다."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import MAIN, DATA, COMP_KO, http_json, load, save, now_kst
import model as MD

URL = "https://site.api.espn.com/apis/v2/sports/soccer/{c}/standings"
OUT = os.path.join(DATA, "standings.json")
ZONE = [("Champions League qualifying", "챔스 예선"), ("Champions League", "챔스"), ("Europa League qualifying", "유로파 예선"),
        ("Europa League", "유로파"), ("Conference League qualifying", "컨퍼런스 예선"), ("Conference League", "컨퍼런스"),
        ("Relegation Playoff", "강등 플레이오프"), ("Relegation", "강등"), ("Promotion Playoff", "승격 플레이오프"),
        ("Promotion", "승격"), ("Knockout Round Playoffs", "플레이오프"), ("Round of 16", "16강"), ("Playoff", "플레이오프"),
        ("Championship Round", "상위 스플릿"), ("Relegation Round", "하위 스플릿"), ("AFC Champions League", "아시아 챔스"), ("Eliminated", "탈락")]


def zone_ko(d):
    d = str(d or "")
    for k, v in ZONE:
        if k.lower() in d.lower():
            return v
    return d[:16] if d else ""


def num(stats, k):
    for s in stats:
        if s.get("name") == k:
            try:
                return int(float(str(s.get("displayValue") or s.get("value") or 0).replace("+", "")))
            except Exception:
                return 0
    return 0


def run():
    old = load(OUT, {}) or {}
    out, ok = {}, 0
    for c in MAIN:
        try:
            d = http_json(URL.format(c=c), timeout=20, tries=2)
        except Exception as e:
            print("   순위표 실패", c, str(e)[:80])
            if c in old:
                out[c] = old[c]
            continue
        groups = []
        for ch in (d.get("children") or [d]):
            st = ch.get("standings") or {}
            rows = []
            for e in st.get("entries") or []:
                t = e.get("team") or {}; s = e.get("stats") or []; nt = e.get("note") or {}
                tid = str(t.get("id"))
                ko = MD.KO.get(tid) or MD.KO.get("name:" + (t.get("displayName") or "")) or t.get("shortDisplayName") or t.get("displayName")
                rows.append([tid, ko, num(s, "rank"), num(s, "gamesPlayed"), num(s, "wins"), num(s, "ties"), num(s, "losses"),
                             num(s, "pointsFor"), num(s, "pointsAgainst"), num(s, "pointDifferential"), num(s, "points"),
                             zone_ko(nt.get("description")), nt.get("color") or ""])
            rows.sort(key=lambda r: (r[2] or 999, -r[10]))
            if rows:
                groups.append({"name": ch.get("name") or "", "rows": rows})
        if groups:
            out[c] = {"name": COMP_KO.get(c, c), "groups": groups, "at": now_kst().strftime("%m-%d %H:%M")}; ok += 1
        elif c in old:
            out[c] = old[c]
    save(OUT, out, compact=True)
    print(f"   순위표: {ok}/{len(MAIN)}개 대회")
    return out


if __name__ == "__main__":
    run()
