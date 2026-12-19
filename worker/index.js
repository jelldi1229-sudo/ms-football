// MSF 골 알림 서버 (클라우드플레어 무료)
// 1분마다 알림 켠 경기의 점수를 ESPN에서 확인 → 바뀌면 홈 화면 앱으로 알림
import { makeVapid, sendPush } from "./webpush.js";

const SITE = "https://jelldi1229-sudo.github.io/ms-football/";
const CORS = {
  "access-control-allow-origin": "*",
  "access-control-allow-methods": "GET,POST,OPTIONS",
  "access-control-allow-headers": "content-type",
};
const PUSH_HOSTS = /(^|\.)(push\.apple\.com|fcm\.googleapis\.com|googleapis\.com|push\.services\.mozilla\.com|notify\.windows\.com)$/;
const json = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { ...CORS, "content-type": "application/json" } });

async function vapid(env) {
  let v = await env.KV.get("vapid", "json");
  if (!v) { v = await makeVapid(); await env.KV.put("vapid", JSON.stringify(v)); }
  return v;
}
async function hashKey(s) {
  const b = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s));
  return [...new Uint8Array(b)].slice(0, 12).map(x => x.toString(16).padStart(2, "0")).join("");
}
const getSubs = async env => (await env.KV.get("subs", { type: "json" })) || {};
// 연결 코드별 즐겨찾기 (지난 경기는 킥오프 하루 뒤 정리)
async function getFol(env, code) {
  const f = (await env.KV.get("fol:" + code, "json")) || { games: {} };
  const now = Date.now();
  for (const [e, g] of Object.entries(f.games)) { const k = Date.parse(g.kick); if (k && now > k + 86400e3) delete f.games[e]; }
  return f;
}

export default {
  async fetch(req, env) {
    if (req.method === "OPTIONS") return new Response(null, { headers: CORS });
    const u = new URL(req.url);
    if (u.pathname === "/key") return new Response((await vapid(env)).pub, { headers: CORS });

    if (u.pathname === "/follow" && req.method === "POST") {
      let b; try { b = await req.json(); } catch (e) { return json({ ok: false, err: "형식 오류" }, 400); }
      const sub = b.sub, eid = String(b.eid || ""), code = /^[A-Z2-9]{8}$/.test(b.c || "") ? b.c : null;
      if ((!sub && !code) || !/^\d+$/.test(eid) || !/^[a-z0-9._]+$/.test(b.comp || "")) return json({ ok: false, err: "형식 오류" }, 400);
      if (sub && (!sub.endpoint || !sub.keys || !PUSH_HOSTS.test(new URL(sub.endpoint).hostname))) return json({ ok: false, err: "알림 주소 오류" }, 400);
      const cut = t => String(t || "").slice(0, 40);
      const g = { comp: b.comp, h: cut(b.h), a: cut(b.a), kick: cut(b.kick), pick: cut(b.pick) };
      const subs = await getSubs(env);
      let mine = null;
      if (sub) {
        const k = await hashKey(sub.endpoint);
        const s = subs[k] || { sub, games: {} };
        s.sub = sub; if (code) s.code = code;
        if (b.on) s.games[eid] = g; else delete s.games[eid];
        subs[k] = s; mine = s;
      }
      // 연결 코드: 같은 코드로 연결된 모든 폰에 같이 적용 (PC에서 눌러도 폰 앱으로 알림)
      let fol = null;
      if (code) {
        fol = await getFol(env, code);
        if (b.on) fol.games[eid] = g; else delete fol.games[eid];
        await env.KV.put("fol:" + code, JSON.stringify(fol));
        for (const s of Object.values(subs)) if (s.code === code) { if (b.on) s.games[eid] = g; else delete s.games[eid]; }
      }
      await env.KV.put("subs", JSON.stringify(subs));
      const phones = code ? Object.values(subs).filter(s => s.code === code).length : (mine ? 1 : 0);
      return json({ ok: true, games: Object.keys((fol || mine).games), phones });
    }

    // 폰 앱의 알림 주소를 연결 코드에 묶음 (그 코드의 즐겨찾기를 이 폰도 받음)
    if (u.pathname === "/link" && req.method === "POST") {
      let b; try { b = await req.json(); } catch (e) { return json({ ok: false, err: "형식 오류" }, 400); }
      const sub = b.sub, code = b.c;
      if (!/^[A-Z2-9]{8}$/.test(code || "") || !sub || !sub.endpoint || !sub.keys || !PUSH_HOSTS.test(new URL(sub.endpoint).hostname)) return json({ ok: false, err: "형식 오류" }, 400);
      const subs = await getSubs(env); const k = await hashKey(sub.endpoint);
      const s = subs[k] || { sub, games: {} }; s.sub = sub; s.code = code;
      const fol = await getFol(env, code);
      Object.assign(fol.games, s.games); s.games = { ...fol.games };   // 서로 합침
      subs[k] = s;
      await env.KV.put("fol:" + code, JSON.stringify(fol)); await env.KV.put("subs", JSON.stringify(subs));
      return json({ ok: true, games: Object.keys(fol.games) });
    }

    // 연결 코드의 즐겨찾기 목록
    if (u.pathname === "/fol") {
      const code = u.searchParams.get("c") || "";
      if (!/^[A-Z2-9]{8}$/.test(code)) return json({ ok: false, err: "코드 오류" }, 400);
      const fol = await getFol(env, code); const subs = await getSubs(env);
      return json({ ok: true, games: Object.fromEntries(Object.entries(fol.games).map(([e, g]) => [e, g.kick])), phones: Object.values(subs).filter(s => s.code === code).length });
    }

    if (u.pathname === "/mine" && req.method === "POST") {
      const b = await req.json().catch(() => ({}));
      const subs = await getSubs(env);
      const s = b.endpoint ? subs[await hashKey(b.endpoint)] : null;
      return json({ games: s ? Object.keys(s.games) : [] });
    }
    // 내 폰으로 시험 알림 (받는 사람 본인의 알림 주소로만 보냄)
    if (u.pathname === "/test" && req.method === "POST") {
      let b; try { b = await req.json(); } catch (e) { return json({ ok: false, err: "형식 오류" }, 400); }
      const sub = b.sub;
      if (!sub || !sub.endpoint || !sub.keys) return json({ ok: false, err: "형식 오류" }, 400);
      if (!PUSH_HOSTS.test(new URL(sub.endpoint).hostname)) return json({ ok: false, err: "알림 주소 오류" }, 400);
      const v = await vapid(env), t = Date.now(), url = SITE;
      const list = [
        ["🟢 경기 시작", "울버햄튼 vs 밀월"],
        ["⚽ 울버햄튼 골", "울버햄튼 1 : 0 밀월 · 23'"],
        ["⚽ 밀월 득점 (자책골)", "울버햄튼 1 : 1 밀월 · 40'"],
        ["❌ 골 취소", "울버햄튼 1 : 0 밀월"],
        ["⏸ 전반 종료", "울버햄튼 1 : 0 밀월"],
        ["▶ 후반 시작", "울버햄튼 1 : 0 밀월"],
        ["🏁 경기 종료", "울버햄튼 1 : 0 밀월"],
      ];
      let ok = 0;
      const wait = Math.min(Math.max(+b.wait || 0, 0), 10), n = b.one ? 1 : list.length;   // 사이트 "시험 알림": 10초 뒤 1개
      if (wait) await sleep(wait * 1000);
      for (let i = 0; i < n; i++) {
        if (i) await sleep(2000);
        const code = await sendPush(sub, { eid: "t", title: list[i][0], body: list[i][1], tag: `test-${t}-${i}`, url }, v, SITE).catch(() => 0);
        if (code >= 200 && code < 300) ok++;
      }
      return json({ ok: ok > 0, sent: ok });
    }
    // 실시간 점수 대신 받아주기: /live?ids=esp.1:401882771,ita.1:401874820
    if (u.pathname === "/live") {
      const ids = (u.searchParams.get("ids") || "").split(",").filter(x => /^[a-z0-9._]+:\d+$/.test(x)).slice(0, 20);
      const out = await Promise.all(ids.map(async x => {
        const [comp, eid] = x.split(":");
        try {
          const r = await fetch(`https://site.api.espn.com/apis/site/v2/sports/soccer/${comp}/scoreboard/${eid}`, { cf: { cacheTtl: 5, cacheEverything: true } });
          if (!r.ok) return null;
          const e = await r.json(); const c = e.competitions[0], st = c.status;
          const H = c.competitors.find(z => z.homeAway === "home"), A = c.competitors.find(z => z.homeAway === "away");
          return { id: eid, state: st.type.state, name: st.type.name, short: st.type.shortDetail, disp: st.displayClock, clk: st.clock, per: st.period, h: +H.score || 0, a: +A.score || 0 };
        } catch (e) { return null; }
      }));
      return new Response(JSON.stringify(out.filter(Boolean)), { headers: { ...CORS, "content-type": "application/json", "cache-control": "no-store" } });
    }
    // 점검용: 알림 켠 경기와 마지막으로 본 상태 (구독 정보는 빼고)
    // 나의 배팅 동기화: 같은 연결 코드를 쓰는 기기(폰·PC)끼리 조합 목록을 공유
    if (u.pathname === "/bets") {
      const code = (req.method === "POST" ? null : u.searchParams.get("c")) ;
      if (req.method === "GET") {
        if (!/^[A-Z2-9]{8}$/.test(code || "")) return json({ ok: false, err: "코드 오류" }, 400);
        const v = (await env.KV.get("bets:" + code, "json")) || { bets: [], del: [] };
        return json({ ok: true, ...v });
      }
      if (req.method === "POST") {
        const body = await req.text();
        if (body.length > 2000000) return json({ ok: false, err: "너무 큼" }, 413);
        let b; try { b = JSON.parse(body); } catch (e) { return json({ ok: false, err: "형식 오류" }, 400); }
        if (!/^[A-Z2-9]{8}$/.test(b.c || "")) return json({ ok: false, err: "코드 오류" }, 400);
        const key = "bets:" + b.c;
        const cur = (await env.KV.get(key, "json")) || { bets: [], del: [] };
        const del = [...new Set([...(cur.del || []), ...((Array.isArray(b.del) ? b.del : []).filter(x => typeof x === "number"))])].slice(-500);
        const m = {};
        for (const x of [...(cur.bets || []), ...(Array.isArray(b.bets) ? b.bets : [])]) {
          if (!x || typeof x.id !== "number" || !Array.isArray(x.legs)) continue;
          const o = m[x.id]; if (!o || (x.u || 0) > (o.u || 0)) m[x.id] = x;
        }
        const ds = new Set(del);
        const bets = Object.values(m).filter(x => !ds.has(x.id)).sort((a, z) => z.id - a.id).slice(0, 2000);
        const out = { bets, del, at: Date.now() };
        await env.KV.put(key, JSON.stringify(out));
        return json({ ok: true, ...out });
      }
    }

    // 점수 새로고침 연동: 같은 연결 코드 기기 중 하나가 누르면 시각을 남기고, 다른 기기들이 10초마다 확인해서 따라 새로고침
    if (u.pathname === "/rf") {
      let code = u.searchParams.get("c");
      if (req.method === "POST") { const b = await req.json().catch(() => ({})); code = b.c; }
      if (!/^[A-Z2-9]{8}$/.test(code || "")) return json({ ok: false, err: "코드 오류" }, 400);
      if (req.method === "POST") {
        const t = Date.now(); await env.KV.put("rf:" + code, String(t), { expirationTtl: 86400 });
        return json({ ok: true, t });
      }
      const t = +(await env.KV.get("rf:" + code)) || 0;
      return new Response(JSON.stringify({ ok: true, t }), { headers: { ...CORS, "content-type": "application/json", "cache-control": "no-store" } });
    }

    if (u.pathname === "/status") {
      const subs = await getSubs(env); const st = (await env.KV.get("st", "json")) || {};
      const games = {};
      for (const s of Object.values(subs)) for (const [eid, g] of Object.entries(s.games)) games[eid] = { h: g.h, a: g.a, kick: g.kick, seen: st[eid] || null };
      return json({ phones: Object.keys(subs).length, games, last_tick: await env.KV.get("tick"), pushes: (await env.KV.get("plog", { type: "json" })) || [] });
    }
    // FotMob 시험: 이 서버에서 FotMob 경기 페이지가 열리는지 (/fm?u=/matches/...)
    if (u.pathname === "/fm") {
      const path = u.searchParams.get("u") || "";
      if (!/^\/[A-Za-z0-9\-\/#_?=&.]+$/.test(path)) return json({ ok: false, err: "형식 오류" }, 400);
      if (u.searchParams.get("s")) { const t0 = Date.now(); return json({ lt: await fmType(path), ms: Date.now() - t0 }); }
      const r = await fetch("https://www.fotmob.com" + path, { cf: { cacheTtl: 0 }, headers: { "user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36", "accept-language": "en-GB,en" } });
      const t = await r.text();
      const kw = u.searchParams.get("k");
      if (kw) { const out = []; let i = -1; while (out.length < 6 && (i = t.indexOf(kw, i + 1)) >= 0) out.push(t.slice(Math.max(0, i - 80), i + 220)); return json({ code: r.status, n: t.split(kw).length - 1, out }); }
      return json({ code: r.status, size: t.length, age: r.headers.get("age"), cc: r.headers.get("cache-control"), cf: r.headers.get("cf-cache-status") || r.headers.get("x-vercel-cache"), lt: [...t.matchAll(/"lineupType":"([^"]+)"/g)].map(x => x[1]).slice(0, 3), head: t.slice(0, 120) });
    }
    // 라인업 지켜보기 상태 (깃허브 쪽 예비 감시가 이 값을 보고 겹치지 않게 쉼)
    if (u.pathname === "/lu") {
      const L = (await env.KV.get("lu", "json")) || {};
      let chk = null;   // ?check=1: 열쇠가 통하는지 읽기만 해 봄 (200이면 정상)
      if (u.searchParams.get("check") && env.GH_DISPATCH) chk = (await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/update.yml`, { headers: { authorization: "Bearer " + env.GH_DISPATCH, accept: "application/vnd.github+json", "user-agent": "ms-goal" } })).status;
      return json({ on: !!env.GH_DISPATCH, check: chk, tick: await env.KV.get("tick"), last: L.last || 0, log: L.log || [] });
    }
    return new Response("MSF 골 알림 서버", { headers: CORS });
  },

  async scheduled(ev, env, ctx) {
    ctx.waitUntil(tick(env));
    ctx.waitUntil(luTick(env).catch(e => console.log("라인업 확인 실패", e && e.message)));
    ctx.waitUntil(favLu(env).catch(e => console.log("즐겨찾기 라인업 알림 실패", e && e.message)));
  },
};

const sleep = ms => new Promise(r => setTimeout(r, ms));
const ROUNDS = 4, GAP = 15000;   // 1분 안에 15초 간격으로 4번 확인

const last_title = (who, kind) => kind === " (자책골)" ? `⚽ ${who} 득점${kind}` : `⚽ ${who} 골${kind}`;
async function tick(env) {
  const subs = await getSubs(env);
  try { const lt = await env.KV.get("tick", { cacheTtl: 60 }); if (!lt || Date.now() - Date.parse(lt) > 5 * 60e3) await env.KV.put("tick", new Date().toISOString()); } catch (e) {}
  const now = Date.now();
  const games = {};
  for (const s of Object.values(subs)) for (const [eid, g] of Object.entries(s.games)) games[eid] = g;
  const st = (await env.KV.get("st", { type: "json" })) || {};
  // 끝났거나 오래된 경기는 정리
  const drop = [], dead = [];   // 지울 것만 모아뒀다가 마지막에 최신 목록에 반영 (그 사이 새로 켠 알림을 덮어쓰지 않게)
  for (const [k, s] of Object.entries(subs)) for (const [eid, g] of Object.entries(s.games)) {
    const t = Date.parse(g.kick);
    if ((t && now > t + 5 * 3600e3) || (st[eid] && st[eid].done)) drop.push([k, eid]);
  }
  // 킥오프 15분 전 ~ 킥오프 4시간 뒤만 확인 (한 번에 최대 12경기)
  const live = Object.keys(games).filter(eid => {
    const k = Date.parse(games[eid].kick);
    return !(st[eid] && st[eid].done) && (!k || (now > k - 15 * 60e3 && now < k + 4 * 3600e3));
  }).slice(0, 12);
  if (live.length) {
    const v = await vapid(env);
    for (let round = 0; round < ROUNDS; round++) {
      if (round) await sleep(GAP);
      const msgs = []; let stDirty = false;
      await Promise.all(live.map(async eid => {
        const g = games[eid];
        if (st[eid] && st[eid].done) return;
        let e;
        try {
          const r = await fetch(`https://site.api.espn.com/apis/site/v2/sports/soccer/${g.comp}/scoreboard/${eid}?_=${Math.floor(Date.now() / 1000)}`, { cf: { cacheTtl: 0 } });
          if (!r.ok) return;
          e = await r.json();
        } catch (x) { return; }
        const c = e.competitions && e.competitions[0];
        if (!c) return;
        const H = c.competitors.find(x => x.homeAway === "home"), A = c.competitors.find(x => x.homeAway === "away");
        const hs = +H.score || 0, as = +A.score || 0, state = c.status.type.state, nm = c.status.type.name || "";
        const prev = st[eid];
        const url = `${SITE}#/g/${eid}`;
        if (!prev) {
          // 처음 볼 때가 이미 시작 직후(10분 이내)면 시작 알림은 보냄, 그보다 늦으면 조용히 기록만
          const k0 = Date.parse(g.kick), early = state === "in" && k0 && now - k0 < 10 * 60e3 && nm === "STATUS_FIRST_HALF";
          st[eid] = { hs, as, state, nm, sent: [], ev: { ...(nm === "STATUS_HALFTIME" || nm === "STATUS_SECOND_HALF" ? { ht: 1 } : {}), ...(state !== "pre" ? { ks: 1 } : {}) } };
          if (early) msgs.push({ eid, title: "🟢 경기 시작", body: `${g.h} vs ${g.a}`, tag: `${eid}-ks`, url });
          stDirty = true; return;
        }
        const tot = k => String(k).split("-").reduce((x, y) => x + (+y || 0), 0);
        let sent = prev.sent || [];
        if (hs !== prev.hs || as !== prev.as) {
          const scored = hs + as > prev.hs + prev.as;
          // 점수가 줄어드는 건 두 번 연속 같은 값이 나올 때만 인정 (자료가 잠깐 옛날 값으로 돌아오는 경우 막기)
          if (!scored && !(prev.pd && prev.pd.hs === hs && prev.pd.as === as)) {
            st[eid] = { ...prev, pd: { hs, as } }; stDirty = true; return;
          }
          const key = `${hs}-${as}`;
          const who = hs > prev.hs ? g.h : as > prev.as ? g.a : "";
          let min = "", kind = "";
          if (scored) {
            const goals = (c.details || []).filter(k => k.scoringPlay);
            const last = goals[goals.length - 1];
            if (last) {
              const m = (last.clock && last.clock.displayValue) || "";
              min = m ? ` · ${m}` : "";
              kind = last.ownGoal ? " (자책골)" : last.penaltyKick ? " (페널티킥)" : "";
            }
          }
          const sc = `${g.h} ${hs} : ${as} ${g.a}`;
          if (scored) {
            if (!sent.includes(key)) msgs.push({ eid, title: last_title(who, kind), body: sc + min, tag: `${eid}-${key}`, url });   // 이미 알린 점수면 다시 안 보냄
            sent = [...sent.filter(k => tot(k) < hs + as), key];
          } else {
            msgs.push({ eid, title: "❌ 골 취소", body: sc, tag: `${eid}-${key}`, url });
            sent = sent.filter(k => tot(k) <= hs + as);
          }
        }
        if (state === "post" && prev.state !== "post") {
          msgs.push({ eid, title: "🏁 경기 종료", body: `${g.h} ${hs} : ${as} ${g.a}`, tag: `${eid}-ft`, url });
        }
        // 전반 종료·후반 시작은 경기당 딱 한 번만 (자료가 잠깐 이전 상태로 돌아와도 다시 안 보냄)
        const ev = { ...(prev.ev || {}) };
        // 경기 시작: 시작 전(pre) → 진행 중(in)으로 바뀌는 순간 한 번만
        if (state === "in" && prev.state === "pre" && !ev.ks) { msgs.push({ eid, title: "🟢 경기 시작", body: `${g.h} vs ${g.a}`, tag: `${eid}-ks`, url }); ev.ks = 1; }
        if (nm === "STATUS_HALFTIME" && !ev.ht) { msgs.push({ eid, title: "⏸ 전반 종료", body: `${g.h} ${hs} : ${as} ${g.a}`, tag: `${eid}-ht`, url }); ev.ht = 1; }
        else if (nm === "STATUS_SECOND_HALF" && !ev.h2 && ev.ht) { msgs.push({ eid, title: "▶ 후반 시작", body: `${g.h} ${hs} : ${as} ${g.a}`, tag: `${eid}-2h`, url }); ev.h2 = 1; }
        const evChg = JSON.stringify(ev) !== JSON.stringify(prev.ev || {});
        if (hs !== prev.hs || as !== prev.as || state !== prev.state || nm !== prev.nm || evChg || prev.pd) {
          st[eid] = { hs, as, state, nm, sent, ev, done: state === "post" }; stDirty = true;
        }
      }));
      if (stDirty) {
        for (const k of Object.keys(st)) if (!games[k]) delete st[k];
        await env.KV.put("st", JSON.stringify(st));
      }
      const plog = [];
      for (const [k, s] of Object.entries(subs)) {
        for (const m of msgs) {
          if (!s.games[m.eid]) continue;
          let code = await sendPush(s.sub, m, v, SITE).catch(() => 0);
          if (code === 0 || code === 429 || code >= 500) { await sleep(2000); code = await sendPush(s.sub, m, v, SITE).catch(() => 0); }   // 한 번 더
          plog.push({ t: new Date().toISOString(), title: m.title, body: m.body, code, host: new URL(s.sub.endpoint).hostname });
          if (code === 404 || code === 410) { dead.push(k); delete subs[k]; break; }
        }
      }
      if (plog.length) {   // 보낸 결과 기록 (상태 화면에서 확인용, 최근 30개)
        const old = (await env.KV.get("plog", { type: "json" })) || [];
        await env.KV.put("plog", JSON.stringify([...plog, ...old].slice(0, 30)));
      }
      if (live.every(eid => st[eid] && st[eid].done)) break;
    }
  }
  if (drop.length || dead.length) {
    const fresh = await getSubs(env);
    for (const [k, eid] of drop) if (fresh[k]) delete fresh[k].games[eid];
    for (const k of dead) delete fresh[k];
    await env.KV.put("subs", JSON.stringify(fresh));
  }
}

// ── 라인업 지켜보기 (1분마다): 깃허브 예약 실행이 밀려서 라인업을 놓치는 걸 막으려고 여기서 직접 본다.
// 사이트의 data/luwatch.json(갱신 때 만듦)에서 킥오프 80분 안·라인업 고정 전 경기를 골라
//  ① ESPN 선발 22명이 나왔는지 → ② 없으면 FotMob 경기 화면의 라인업 종류가 '확정'인지 (둘 다 1분마다)
//  → 둘 중 하나라도 나오면 바로 데이터 갱신(update.yml) 실행. 갱신은 ESPN 또는 FotMob 확정 라인업으로 픽을 고정한다.
// FotMob 주소를 모르는 경기만 예전처럼 킥오프 75~38분 전 10분마다 갱신(갱신이 FotMob을 직접 봄).
// 클라우드플레어 무료 저장소는 하루 쓰기 1,000번이라, 갱신을 실행할 때만 기록한다.
const REPO = "jelldi1229-sudo/ms-football";
const FM_OK = new Set(["standard", "lineup", "confirmed", "official"]);
async function fmType(path) {
  // FotMob 화면(약 600KB)을 끝까지 읽지 않고 "lineupType"이 나오면 바로 멈춤 (무료 서버 계산 시간 아끼기)
  // FotMob 화면은 1시간까지 저장본을 줌 → 주소 뒤에 매번 다른 값을 붙여 새로 만든 화면을 받음
  const r = await fetch("https://www.fotmob.com" + path + "?v=" + Date.now(), { cf: { cacheTtl: 0 }, headers: { "user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36", "accept-language": "en-GB,en" } });
  if (!r.ok || !r.body) return null;
  const rd = r.body.getReader(), dec = new TextDecoder(); let tail = "";
  for (;;) {
    const { value, done } = await rd.read(); if (done) break;
    const t = tail + dec.decode(value, { stream: true });
    const m = t.match(/\\?"lineupType\\?":\\?"([^"\\]+)/);   // 화면 안 자료가 \" 로 감싸여 있기도 함
    if (m) { rd.cancel().catch(() => {}); return m[1]; }
    tail = t.slice(-40);
  }
  return null;
}
async function luTick(env) {
  if (!env.GH_DISPATCH) return;
  const r = await fetch(SITE + "data/luwatch.json", { cf: { cacheTtl: 60, cacheEverything: true } });
  if (!r.ok) return;
  const W = await r.json(), now = Date.now(), even = new Date().getUTCMinutes() % 2 === 0;
  const L = (await env.KV.get("lu", "json")) || { done: {}, last: 0, fm: 0, log: [] };
  for (const e of Object.keys(L.done)) if (now - L.done[e] > 6 * 3600e3) delete L.done[e];
  const wait = (W.g || []).filter(g => !g.lu && !g.lk && !L.done[g.e]).map(g => ({ ...g, m: (Date.parse(g.k) - now) / 60e3 })).filter(g => g.m > 0 && g.m <= 80);
  if (!wait.length) return;
  const found = [], blind = [];
  await Promise.all(wait.map(async g => {
    // ESPN과 FotMob을 동시에 봄 (먼저 뜬 쪽으로 확정)
    const es = (async () => {
      try {
        const t = await (await fetch(`https://site.api.espn.com/apis/site/v2/sports/soccer/${g.c}/summary?event=${g.e}&_=${Math.floor(now / 60e3)}`, { cf: { cacheTtl: 0 } })).text();
        return t.split('"starter":true').length - 1 >= 22;
      } catch (e) { return false; }
    })();
    const fm = (g.u && g.m <= 75) ? fmType(g.u).then(lt => !!lt && FM_OK.has(String(lt).toLowerCase())).catch(() => false) : Promise.resolve(false);
    const [a, b] = await Promise.all([es, fm]);
    if (a || b) found.push({ ...g, src: a && b ? "ESPN·FotMob" : a ? "ESPN" : "FotMob" });
    else if (!g.u && g.m <= 75 && g.m > 38) blind.push(g);
  }));
  let why = null;
  L.sched = L.sched || {};
  for (const e of Object.keys(L.sched)) if (now - L.sched[e] > 6 * 3600e3) delete L.sched[e];
  const slot = wait.filter(g => g.m <= 58.5 && g.m > 50 && !L.sched[g.e]);
  if (found.length && now - L.last > 90e3) { why = found.map(g => `${g.src} 라인업 ${g.e}(${Math.round(g.m)}분 전)`).join(", "); for (const g of found) L.done[g.e] = now; }
  else if (!found.length && blind.length && now - L.fm > 600e3 && now - L.last > 90e3) { why = "FotMob 주소 없음 → 갱신으로 확인 " + blind.map(g => g.e).join(","); L.fm = now; }
  // 사용자 규칙: 라인업은 보통 킥오프 60분 전 발표 → 정각·15·30·45분 경기는 2·17·32·47분에 기본 갱신 (그 사이는 위 1분 확인이 맡음)
  if (!why && slot.length && now - L.last > 90e3) why = "정시 갱신(킥오프 58분 전) " + slot.map(g => g.e).join(",");
  if (why) for (const g of slot) L.sched[g.e] = now;
  if (!why) return;
  const res = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/update.yml/dispatches`, {
    method: "POST", body: JSON.stringify({ ref: "main" }),
    headers: { authorization: "Bearer " + env.GH_DISPATCH, accept: "application/vnd.github+json", "user-agent": "ms-goal", "x-github-api-version": "2022-11-28", "content-type": "application/json" },
  });
  L.last = now;
  L.log = [{ at: new Date(now).toISOString(), why, code: res.status }, ...(L.log || [])].slice(0, 20);
  await env.KV.put("lu", JSON.stringify(L));
}

// ── 즐겨찾기 경기 라인업 확정 알림 (12-19 사용자 요청): 킥오프 90분 전 ~ 킥오프 사이, 1분마다
//  ① 사이트 갱신이 이미 라인업으로 고정했거나(luwatch lu) ② ESPN 선발 22명 ③ FotMob 라인업 종류가 '확정'이면
//  그 경기를 즐겨찾기한 폰에 "라인업 확정 ✅" 한 번만 보냄. 보낸 경기만 저장소에 기록(쓰기 횟수 아끼기).
async function favLu(env) {
  const subs = await getSubs(env), now = Date.now(), games = {};
  for (const s of Object.values(subs)) for (const [eid, g] of Object.entries(s.games || {})) games[eid] = g;
  const cand = Object.entries(games).filter(([e, g]) => { const k = Date.parse(g.kick); return k && now > k - 90 * 60e3 && now < k; });
  if (!cand.length) return;
  const L = (await env.KV.get("flu", "json")) || {};
  const todo = cand.filter(([e]) => !L[e]).slice(0, 6);
  if (!todo.length) return;
  const W = {};
  try { const r = await fetch(SITE + "data/luwatch.json", { cf: { cacheTtl: 60, cacheEverything: true } }); if (r.ok) for (const g of ((await r.json()).g || [])) W[g.e] = g; } catch (e) {}
  const hit = [];
  await Promise.all(todo.map(async ([e, g]) => {
    const w = W[e], m = (Date.parse(g.kick) - now) / 60e3;
    let src = w && w.lu ? "사이트" : null;
    if (!src) {
      try {
        const t = await (await fetch(`https://site.api.espn.com/apis/site/v2/sports/soccer/${g.comp}/summary?event=${e}&_=${Math.floor(now / 60e3)}`, { cf: { cacheTtl: 0 } })).text();
        if (t.split('"starter":true').length - 1 >= 22) src = "ESPN";
      } catch (x) {}
    }
    if (!src && w && w.u && m <= 75) {
      try { const lt = await fmType(w.u); if (lt && FM_OK.has(String(lt).toLowerCase())) src = "FotMob"; } catch (x) {}
    }
    if (src) hit.push({ e, g, m, src });
  }));
  if (!hit.length) return;
  const v = await vapid(env), plog = [];
  for (const { e, g, m } of hit) {
    const msg = { eid: e, title: "라인업 확정 ✅", body: `${g.h} vs ${g.a} · 킥오프 ${Math.max(0, Math.round(m))}분 전`, tag: `${e}-lu`, url: `${SITE}#/g/${e}` };
    for (const s of Object.values(subs)) {
      if (!s.games || !s.games[e]) continue;
      let code = await sendPush(s.sub, msg, v, SITE).catch(() => 0);
      if (code === 0 || code === 429 || code >= 500) { await sleep(2000); code = await sendPush(s.sub, msg, v, SITE).catch(() => 0); }
      plog.push({ t: new Date().toISOString(), title: msg.title, body: msg.body, code, host: new URL(s.sub.endpoint).hostname });
    }
    L[e] = now;
  }
  for (const e of Object.keys(L)) if (now - L[e] > 12 * 3600e3) delete L[e];
  await env.KV.put("flu", JSON.stringify(L));
  if (plog.length) {
    const old = (await env.KV.get("plog", { type: "json" })) || [];
    await env.KV.put("plog", JSON.stringify([...plog, ...old].slice(0, 30)));
  }
}
