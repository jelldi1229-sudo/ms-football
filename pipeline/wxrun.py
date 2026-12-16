"""날씨 예보 시험 실행 (깃허브): 이번 주말 경기로 weather.run"""
import sys, os, json, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_espn as FE, weather as W
ms = []
for comp in ("eng.1", "esp.1", "ger.1", "ksa.1", "jpn.1", "ita.1", "sco.1", "tur.1", "eng.2", "fra.1"):
    for d in ("20261217", "20261218", "20261219"):
        try:
            r = json.loads(urllib.request.urlopen(urllib.request.Request(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{comp}/scoreboard?dates={d}", headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
        except Exception as e:
            print(comp, d, e); continue
        ms += [x for x in (FE.slim_event(e, comp) for e in r.get("events", [])) if x]
print("경기", len(ms), "도시 있음", sum(1 for m in ms if m.get("vcity")))
W.DATA = "/tmp"; W.GEO = "/tmp/geo_city.json"
W.run(ms, budget=60)
d = json.load(open("/tmp/wx.json"))
print(sorted(d.items(), key=lambda x: -x[1]["w"])[:5]); print(sorted(d.items(), key=lambda x: -x[1]["p"])[:3])
print("위치 못 찾음", [k for k, v in json.load(open("/tmp/geo_city.json")).items() if not v])
