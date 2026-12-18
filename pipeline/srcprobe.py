"""12-19 예상 라인업 출처 HTML 받아 out/에 저장 (작업 공간에서 구조 보기)."""
import os, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"}
os.makedirs("out", exist_ok=True)
U = {"sg_champ": "https://www.sportsgambler.com/lineups/football/england-championship/",
     "sg_j1": "https://www.sportsgambler.com/lineups/football/japan-j1-league/",
     "sm_prev": "https://www.sportsmole.co.uk/football/derby-county/preview/derby-vs-lincoln-prediction-team-news-lineups_611344.html",
     "sm_prev2": "https://www.sportsmole.co.uk/football/aberdeen/preview/aberdeen-vs-celtic-prediction-team-news-lineups_611443.html"}
for k, u in U.items():
    try:
        t = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read()
        open(f"out/{k}.html", "wb").write(t); print(k, len(t))
    except Exception as e:
        print(k, "실패", repr(e)[:120])
