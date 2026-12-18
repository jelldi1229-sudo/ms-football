"""12-18 클럽 엘로 점수 받기 (시험용): api.clubelo.com 날짜별 순위를 매주 받아 out/elo.csv.gz로 남김 (작업 공간에서 분석)."""
import os, gzip, time, datetime as dt, urllib.request
CT = {"ENG", "ESP", "ITA", "GER", "FRA", "NED", "BEL", "POR", "TUR", "SCO"}
os.makedirs("out", exist_ok=True)
d = dt.date(2020, 7, 27); end = dt.date(2026, 12, 14)
rows = ["day,club,country,level,elo"]; bad = 0; n = 0
while d <= end:
    for k in range(3):
        try:
            t = urllib.request.urlopen(f"http://api.clubelo.com/{d.isoformat()}", timeout=30).read().decode("utf-8", "replace")
            break
        except Exception as e:
            t = None; time.sleep(2)
    if not t:
        bad += 1
    else:
        for ln in t.splitlines()[1:]:
            p = ln.split(",")
            if len(p) >= 5 and p[2] in CT:
                rows.append(f"{d},{p[1]},{p[2]},{p[3]},{p[4]}")
        n += 1
    d += dt.timedelta(days=7); time.sleep(0.2)
with gzip.open("out/elo.csv.gz", "wt") as f:
    f.write("\n".join(rows))
print("받은 주", n, "실패", bad, "줄", len(rows))
