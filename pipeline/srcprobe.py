"""12-19 예상 라인업·결장 다른 출처 접속 시험 (깃허브에서)."""
import os, sys, re, json, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"}
def get(u, h=None):
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers=dict(UA, **(h or {}))), timeout=25)
        return r.status, r.read().decode("utf-8", "replace")
    except Exception as e:
        return getattr(e, "code", None), repr(e)[:200]
for u in ["https://www.rotowire.com/soccer/lineups.php", "https://www.rotowire.com/soccer/lineups.php?league=LIGA",
          "https://www.rotowire.com/soccer/lineups.php?league=EFL", "https://www.sportsmole.co.uk/football/preview/",
          "https://www.sportsgambler.com/lineups/football/", "https://www.fantasyfootballscout.co.uk/team-news/",
          "https://www.premierinjuries.com/injury-table.php"]:
    st, t = get(u)
    print(u, st, len(t) if isinstance(t, str) else t)
    if st == 200:
        names = re.findall(r'lineup__player[^>]*>\s*<[^>]*>\s*<a[^>]*title="([^"]+)"', t)[:15]
        print("   선수 예:", names[:12])
        print("   제목:", re.findall(r"<title>(.*?)</title>", t)[:1])
k = os.environ.get("APISPORTS_KEY")
if k:
    st, t = get("https://v3.football.api-sports.io/injuries?league=40&season=2026&date=2026-12-19", {"x-apisports-key": k})
    print("api-football injuries", st, t[:600])
    st, t = get("https://v3.football.api-sports.io/status", {"x-apisports-key": k})
    print("status", t[:400])
