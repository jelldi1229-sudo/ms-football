"""12-20 실제 적중 정리에서 나온 표시 후보 8가지 조건 (실제 경기·지난 경기 시험이 같은 코드로 판정).
pick: mkt, sel, line(홈 기준), od, aligned, edge
F: [{s, o, g, t}]  ou: [{d, ref, t}]  lam: {h, a}  mT: 배당 예상 골"""
import re


def kind(p):
    m = p["mkt"]
    if m == "승무패":
        return "승" if p["sel"] in ("h", "a") else "무"
    if m == "핸디":
        l = p["line"] if p["sel"] == "h" else -p["line"]
        return "플핸" if l > 0 else "마핸"
    return "오버" if p["sel"] == "over" else "언더"


def conds(p, F, ou, lam, mT):
    """조건 이름 → True/False (해당 픽 종류가 아니면 키 없음)"""
    k = kind(p); out = {}
    if k == "오버":
        sc = sum(i["d"] for i in ou if not i.get("ref"))
        out["1 골 근거 있음(+1 이상)"] = sc >= 1
        out["1 근거 없는 오버(0·반대)"] = sc <= 0
        if mT and lam:
            out["2 분석 기대 골이 배당보다 0.25+"] = (lam["h"] + lam["a"]) * 1.1 - mT >= 0.25
        out["3 홈팀 홈 다득점"] = any("홈에서 다득점" in (i.get("t") or "") and i["d"] > 0 for i in ou)
    if k in ("승", "플핸", "마핸"):
        sg = 1 if p["sel"] == "h" else -1
        sup = ag = 0.0
        opp_streak = opp_h2h = core_gone = False
        h2h = 0.0
        for f in F:
            v = (f.get("s") or 0) * sg
            t = f.get("t") or ""
            if v >= 0.008:
                sup += v
            elif v <= -0.008:
                ag += -v
            if v <= -0.008 and re.search(r"연승|무패", t) and not f.get("g", "").startswith("흐름×"):
                opp_streak = True
            if (f.get("g") or "").startswith("상성") and not (f.get("g") or "").startswith("상성×"):
                h2h += v
            if (f.get("g") or "").startswith("흐름×") and v >= 0.008:
                core_gone = True
        if k == "플핸":
            out["4a 상대가 연승·무패 중"] = opp_streak
            out["4b 상성이 상대 쪽"] = h2h <= -0.02
            out["4c 상대 흐름 주축 빠짐"] = core_gone
            out["4 셋 중 하나"] = opp_streak or h2h <= -0.02 or core_gone
            out["7 4/5 플핸"] = p.get("aligned") == 4
        if k == "승":
            out["5 승 배당 1.21~1.45"] = 1.21 <= (p.get("od") or 0) <= 1.45
            out["6 근거가 크게 몰린 승(합 0.15+)"] = sup - ag >= 0.15
    e = p.get("edge")
    if e is not None:
        out["8 모델−배당 0~4%p"] = 0 <= e < 0.04
        out["8 모델−배당 4~8%p"] = 0.04 <= e < 0.08
        if p.get("aligned") == 4:
            out["8 4/5 · 모델−배당 0~4%p"] = 0 <= e < 0.04
            out["8 4/5 · 모델−배당 4~8%p"] = 0.04 <= e < 0.08
    return k, out


ORDER = ["1 골 근거 있음(+1 이상)", "1 근거 없는 오버(0·반대)", "2 분석 기대 골이 배당보다 0.25+", "3 홈팀 홈 다득점",
         "4a 상대가 연승·무패 중", "4b 상성이 상대 쪽", "4c 상대 흐름 주축 빠짐", "4 셋 중 하나", "7 4/5 플핸",
         "5 승 배당 1.21~1.45", "6 근거가 크게 몰린 승(합 0.15+)",
         "8 모델−배당 0~4%p", "8 모델−배당 4~8%p", "8 4/5 · 모델−배당 0~4%p", "8 4/5 · 모델−배당 4~8%p"]
BASE = {"1": "오버", "2": "오버", "3": "오버", "4": "플핸", "7": "플핸", "5": "승", "6": "승", "8": None}


def _pf(x):
    od = x["od"]; r = x["res"]
    return {1: od - 1, 0.5: (od - 1) / 2, 0: 0, -0.5: -0.5, -1: -1}.get(r, 0)


def report(R, early_cut=None, title=""):
    """R: [{k, c(조건 dict), res, od, date, draw}]"""
    def s(xs):
        n = len(xs)
        if not n:
            return "0경기"
        w = sum(1 for x in xs if x["res"] > 0)
        pr = sum(_pf(x) for x in xs)
        t = f"{n}경기 {w / n * 100:.0f}% 수익 {pr / n * 100:+.1f}%"
        if early_cut:
            e = [x for x in xs if x["date"] < early_cut]; l = [x for x in xs if x["date"] >= early_cut]
            f = lambda ys: (sum(_pf(y) for y in ys) / len(ys) * 100) if ys else 0
            t += f" (앞 {f(e):+.1f} / 뒤 {f(l):+.1f})"
        return t
    print(f"\n##### {title}")
    for kk in ("오버", "플핸", "승", "전체"):
        xs = R if kk == "전체" else [x for x in R if x["k"] == kk]
        print(f"  기준: {kk} 픽 전체 {s(xs)}")
    for name in ORDER:
        base = BASE[name.split()[0][0]]
        xs = [x for x in R if (base is None or x["k"] == base) and name in x["c"]]
        a = [x for x in xs if x["c"][name]]; b = [x for x in xs if not x["c"][name]]
        extra = ""
        if name.startswith("5") or name.startswith("6"):
            m = [x for x in a if x["res"] < 0]
            if m:
                extra = f" · 미적중 {len(m)}개 중 무승부 {sum(1 for x in m if x.get('draw'))}"
        print(f"  {name}: 해당 {s(a)}{extra} | 아님 {s(b)}")
