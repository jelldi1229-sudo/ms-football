"""12-26 그림 4/5·5/5 첫 픽 적중 공통점 (실제 경기·지난 경기 시험이 같은 코드로 판정).
feats(p, F): p = mkt, sel, line(홈 기준), od, aligned, edge, fin, imp / F = [{s, o, g, t}]"""
import re
from c8cond import kind, _pf

CL = [("결장", r"결장|제외 예상|빠짐|핵심"), ("상대·우리 연승무패", r"연승|\d+경기 무패|연속 득점"), ("연패·무승", r"연패|무승|못 이김"),
      ("시즌 홈·원정 성적", r"이번 시즌 (홈|원정)"), ("피로·휴식", r"피로|만의 경기|휴식|원정 다녀온|직전"), ("새 감독", r"새 감독"), ("전력 대비 득실", r"전력 대비")]


def cls(f):
    g = f.get("g") or ""; t = f.get("t") or ""
    if g.startswith("흐름×"): return "흐름 주축 빠짐"
    if g.startswith("상성(역사"): return "맞대결 연속 기록"
    if g.startswith("상성(스타일"): return "맞대결 경기 내용"
    if g.startswith("상성"): return "맞대결 성적"
    for k, rx in CL:
        if re.search(rx, t): return k
    return g


def feats(p, F):
    k = kind(p); o = {}
    side = k in ("승", "플핸", "마핸")
    sg = (1 if p["sel"] == "h" else -1) if side else (1 if p["sel"] == "over" else -1)
    sup, ag, gr = {}, {}, {}
    for f in F:
        v = ((f.get("s") if side else f.get("o")) or 0) * sg
        g = re.split(r"[(×]", f.get("g") or "")[0]
        gr[g] = gr.get(g, 0) + v
        if v >= 0.008: sup[cls(f)] = sup.get(cls(f), 0) + v
        elif v <= -0.008: ag[cls(f)] = ag.get(cls(f), 0) - v
    S, A = sum(sup.values()), sum(ag.values())
    o["종류=" + k] = True
    if side: o["홈 팀 쪽" if p["sel"] == "h" else "원정 팀 쪽"] = True
    od = p["od"]
    for lo, hi in ((1, 1.4), (1.4, 1.55), (1.55, 1.7), (1.7, 9)):
        if lo <= od < hi: o[f"배당 {lo}~{hi}"] = True
    e = p.get("edge")
    if e is not None:
        for lo, hi, n in ((-9, 0, "0 미만"), (0, .04, "0~4"), (.04, .08, "4~8"), (.08, .12, "8~12"), (.12, 9, "12+")):
            if lo <= e < hi: o[f"모델−배당 {n}%p"] = True
    fn = p.get("fin")
    if fn is not None:
        for lo, hi in ((0, .55), (.55, .6), (.6, .65), (.65, 1.1)):
            if lo <= fn < hi: o[f"최종 {int(lo*100)}~{int(hi*100)}%"] = True
    im = p.get("imp")
    if im is not None:
        o["배당도 55%+ 로 봄" if im >= .55 else "배당은 55% 미만"] = True
    for c in sup: o["우리 편: " + c] = True
    for c in ag: o["반대: " + c] = True
    for lo, hi, n in ((-9, .05, "0.05 미만"), (.05, .12, "0.05~0.12"), (.12, .2, "0.12~0.2"), (.2, 9, "0.2+")):
        if lo <= S - A < hi: o["근거 합 " + n] = True
    o["반대 근거 거의 없음(0.03 미만)" if A < .03 else ("반대 근거 많음(0.08+)" if A >= .08 else "반대 근거 보통")] = True
    for g in ("라인업", "흐름", "일정", "홈·원정", "상성"):
        if gr.get(g, 0) >= .05: o[f"강한 그림: {g}"] = True
    if gr:
        g = max(gr, key=gr.get); o["가장 큰 그림: " + g] = True
        if S > 0 and gr[g] / S >= .6: o["한 그림에 쏠림(60%+)"] = True
        o[f"0.03+ 그림 {sum(1 for x in gr.values() if x >= .03)}개"] = True
    return k, o, gr


def st(xs, cut=None):
    n = len(xs)
    if not n: return "0"
    w = sum(x["res"] > 0 for x in xs)
    t = f"{n}경기 {w}적중 {w/n*100:.0f}% {sum(map(_pf, xs))/n*100:+.1f}%"
    if cut:
        f = lambda ys: f"{sum(map(_pf, ys))/len(ys)*100:+.0f}({len(ys)})" if ys else "-"
        t += " [앞 " + f([x for x in xs if x["date"] < cut]) + " 뒤 " + f([x for x in xs if x["date"] >= cut]) + "]"
    return t
