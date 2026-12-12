// MS 축구 골 알림 서버 (클라우드플레어 무료)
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
const getSubs = async env => (await env.KV.get("subs", { type: "json", cacheTtl: 30 })) || {};

export default {
  async fetch(req, env) {
    if (req.method === "OPTIONS") return new Response(null, { headers: CORS });
    const u = new URL(req.url);
    if (u.pathname === "/key") return new Response((await vapid(env)).pub, { headers: CORS });

    if (u.pathname === "/follow" && req.method === "POST") {
      let b; try { b = await req.json(); } catch (e) { return json({ ok: false, err: "형식 오류" }, 400); }
      const sub = b.sub, eid = String(b.eid || "");
      if (!sub || !sub.endpoint || !sub.keys || !/^\d+$/.test(eid) || !/^[a-z0-9.]+$/.test(b.comp || "")) return json({ ok: false, err: "형식 오류" }, 400);
      if (!PUSH_HOSTS.test(new URL(sub.endpoint).hostname)) return json({ ok: false, err: "알림 주소 오류" }, 400);
      const subs = await getSubs(env);
      const k = await hashKey(sub.endpoint);
      const s = subs[k] || { sub, games: {} };
      s.sub = sub;
      if (b.on) {
        const cut = t => String(t || "").slice(0, 40);
        s.games[eid] = { comp: b.comp, h: cut(b.h), a: cut(b.a), kick: cut(b.kick), pick: cut(b.pick) };
      } else delete s.games[eid];
      subs[k] = s;
      await env.KV.put("subs", JSON.stringify(subs));
      if (b.on) {
        const g = s.games[eid];
        const st = await sendPush(sub, { title: "🔔 골 알림 켜짐", body: `${g.h} vs ${g.a} — 골이 나면 바로 알려드릴게요.`, tag: `${eid}-on`, url: `${SITE}#/g/${eid}` }, await vapid(env), SITE);
        if (st >= 300) return json({ ok: false, err: "알림 보내기 실패 " + st }, 502);
      }
      return json({ ok: true, games: Object.keys(s.games) });
    }

    if (u.pathname === "/mine" && req.method === "POST") {
      const b = await req.json().catch(() => ({}));
      const subs = await getSubs(env);
      const s = b.endpoint ? subs[await hashKey(b.endpoint)] : null;
      return json({ games: s ? Object.keys(s.games) : [] });
    }
    return new Response("MS 축구 골 알림 서버", { headers: CORS });
  },

  async scheduled(ev, env, ctx) { ctx.waitUntil(tick(env)); },
};

async function tick(env) {
  const subs = await getSubs(env);
  const now = Date.now();
  const games = {};
  for (const s of Object.values(subs)) for (const [eid, g] of Object.entries(s.games)) games[eid] = g;
  // 킥오프 15분 전 ~ 킥오프 4시간 뒤만 확인
  const live = Object.keys(games).filter(eid => {
    const k = Date.parse(games[eid].kick);
    return !k || (now > k - 15 * 60e3 && now < k + 4 * 3600e3);
  });
  let subsDirty = false;
  // 끝났거나 오래된 경기는 정리
  const stAll = (await env.KV.get("st", { type: "json", cacheTtl: 30 })) || {};
  for (const s of Object.values(subs)) for (const [eid, g] of Object.entries(s.games)) {
    const k = Date.parse(g.kick);
    if ((k && now > k + 5 * 3600e3) || (stAll[eid] && stAll[eid].state === "post" && stAll[eid].done)) { delete s.games[eid]; subsDirty = true; }
  }
  if (!live.length) {
    if (subsDirty) await env.KV.put("subs", JSON.stringify(subs));
    return;
  }
  const st = stAll; let stDirty = false; const msgs = [];
  await Promise.all(live.map(async eid => {
    const g = games[eid];
    let j;
    try {
      const r = await fetch(`https://site.api.espn.com/apis/site/v2/sports/soccer/${g.comp}/summary?event=${eid}`, { cf: { cacheTtl: 0 } });
      if (!r.ok) return;
      j = await r.json();
    } catch (e) { return; }
    const c = j.header && j.header.competitions && j.header.competitions[0];
    if (!c) return;
    const H = c.competitors.find(x => x.homeAway === "home"), A = c.competitors.find(x => x.homeAway === "away");
    const hs = +H.score || 0, as = +A.score || 0, state = c.status.type.state;
    const prev = st[eid];
    const url = `${SITE}#/g/${eid}`;
    const pk = g.pick ? ` · 내 픽 ${g.pick}` : "";
    if (!prev) { st[eid] = { hs, as, state }; stDirty = true; return; }
    if (prev.done) return;
    if (hs !== prev.hs || as !== prev.as) {
      const scored = hs + as > prev.hs + prev.as;
      const who = hs > prev.hs ? g.h : as > prev.as ? g.a : "";
      let line = "";
      if (scored) {
        const goals = (j.keyEvents || []).filter(k => k.scoringPlay);
        const last = goals[goals.length - 1];
        if (last) {
          const nm = last.participants && last.participants[0] && last.participants[0].athlete ? last.participants[0].athlete.displayName : "";
          const t = (last.type && last.type.type) || "";
          const kind = /own/.test(t) ? " (자책골)" : /penalty/.test(t) ? " (페널티킥)" : "";
          line = `\n${(last.clock && last.clock.displayValue) || ""} ${nm}${kind}`.trimEnd();
        }
      }
      msgs.push({ eid, title: scored ? `⚽ 골! ${who}` : "골 취소 (비디오 판독)", body: `${g.h} ${hs} : ${as} ${g.a}${pk}${line}`, tag: `${eid}-${hs}-${as}`, url });
    }
    if (state === "post" && prev.state !== "post") {
      msgs.push({ eid, title: "경기 종료", body: `${g.h} ${hs} : ${as} ${g.a}${pk}`, tag: `${eid}-ft`, url });
    }
    if (hs !== prev.hs || as !== prev.as || state !== prev.state) {
      st[eid] = { hs, as, state, done: state === "post" }; stDirty = true;
    }
  }));
  if (stDirty) await env.KV.put("st", JSON.stringify(st));
  if (msgs.length) {
    const v = await vapid(env);
    for (const [k, s] of Object.entries(subs)) {
      for (const m of msgs) {
        if (!s.games[m.eid]) continue;
        const code = await sendPush(s.sub, m, v, SITE).catch(() => 0);
        if (code === 404 || code === 410) { delete subs[k]; subsDirty = true; break; }
      }
    }
  }
  if (subsDirty) await env.KV.put("subs", JSON.stringify(subs));
}
