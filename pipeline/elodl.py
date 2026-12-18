"""12-18 클럽 엘로 점수 받기 (시험용): api.clubelo.com 날짜별 순위를 매주 받아 out/elo.csv.gz로 남김 (작업 공간에서 분석)."""
import os, gzip, time, sys, datetime as dt, urllib.request
CT = {"ENG", "ESP", "ITA", "GER", "FRA", "NED", "BEL", "POR", "TUR", "SCO"}
os.makedirs("out", exist_ok=True)
d = dt.date(2020, 7, 27); end = dt.date(2026, 12, 14)
STEP = int(os.environ.get("ELO_STEP") or 14); T0 = time.time()
rows = ["day,club,country,level,elo"]; bad = 0; n = 0
while d <= end:
    for k in range(3):
        try:
            t0 = time.time()
            t = urllib.request.urlopen(f"http://api.clubelo.com/{d.isoformat()}", timeout=20).read().decode("utf-8", "replace")
            print(d, f"{time.time()-t0:.1f}초", len(t), flush=True)
            break
        except Exception as e:
            t = None; print(d, "실패", repr(e)[:80], flush=True); time.sleep(2)
    if not t:
        bad += 1
    else:
        for ln in t.splitlines()[1:]:
            p = ln.split(",")
            if len(p) >= 5 and p[2] in CT:
                rows.append(f"{d},{p[1]},{p[2]},{p[3]},{p[4]}")
        n += 1
    d += dt.timedelta(days=STEP); time.sleep(0.2)
    if time.time() - T0 > 1500: print("시간 끝"); break
with gzip.open("out/elo.csv.gz", "wt") as f:
    f.write("\n".join(rows))
print("받은 주", n, "실패", bad, "줄", len(rows))
