import os, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15", "X-Requested-With": "XMLHttpRequest", "Referer": "https://www.sportsgambler.com/lineups/football/england-championship/"}
os.makedirs("out", exist_ok=True)
for k, u in {"sg_one": "https://www.sportsgambler.com/lineups/lineups-load2.php?id=5837016", "sg_two": "https://www.sportsgambler.com/lineups/lineups-load2.php?id=5837006"}.items():
    try:
        t = urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read()
        open(f"out/{k}.html", "wb").write(t); print(k, len(t))
    except Exception as e:
        print(k, "실패", repr(e)[:120])
