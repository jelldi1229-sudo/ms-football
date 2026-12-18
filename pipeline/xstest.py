"""12-19 Sports Mole·RotoWire 읽기가 멈추지 않는지 시험 (각 단계 시간 재기, 30초 넘으면 멈춤으로 봄)"""
import time, threading, xsrc
def t(name, f, *a):
    r = {}
    th = threading.Thread(target=lambda: r.setdefault("v", f(*a)), daemon=True); t0 = time.time(); th.start(); th.join(30)
    v = r.get("v"); print(name, "멈춤" if th.is_alive() else f"{time.time()-t0:.1f}초", (len(v) if hasattr(v, "__len__") else v), flush=True)
    return v
for c, code in xsrc.RW.items():
    L = t("RW " + code, xsrc.rw_league, code, 0)
    if L: print("  ", L[0][0], L[0][1], {k: len(v["xi"]) for k, v in L[0][2].items()})
idx = t("SM 목록", xsrc.sm_index, 0)
for p in (idx or [])[:15]:
    g = t("SM " + p[-60:], xsrc.sm_game, p, 0)
    if g: print("  ", [(a, len(b)) for a, b in g])
for slug in xsrc.SG.values():
    t("SG " + slug, xsrc.sg_league, slug, 0)
