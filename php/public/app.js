"use strict";
// MOLGANG bar — vanilla JS client (dapp build). Polls /api/state and renders the bar,
// your ledger, and the explorer. Same API a bot would drive. Path-prefix-safe.

const $ = (id) => document.getElementById(id);
// Works whether served at the root or under a subpath like https://5mart.ml/molgang/.
const BASE = location.pathname.replace(/\/(index\.html)?$/, "");
const api = async (path, method = "GET", body = null) => {
  const r = await fetch(BASE + path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : null,
  });
  return r.json();
};

const avatarImg = (id, cls = "av-img") => `<img class="${cls}" src="avatars/${esc(id)}.svg" alt="" />`;
// esc() is mandatory at EVERY interpolation of peer-influenced data (names, terms,
// cids, …) into innerHTML — peer-supplied strings replicate between clients, so a
// missed sink is stored XSS.
const esc = (s) => (s == null ? "" : String(s)).replace(/[&<>"]/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

let sid = localStorage.getItem("molgang_sid") || null;
let chosenAvatar = null;
let view = "bar";
let table = localStorage.getItem("molgang_table") || null;
let refreshTimer = null;

// a stable per-device id → the same PLS wallet every visit (shared with the desktop app)
const DEVICE_ID = (() => {
  let d = localStorage.getItem("molgang_device");
  if (!d) {
    d = (window.crypto && crypto.randomUUID) ? crypto.randomUUID()
      : "dev-" + Math.random().toString(36).slice(2) + Date.now().toString(36);
    localStorage.setItem("molgang_device", d);
  }
  return d;
})();

// ---- walk-in ----
async function boot() {
  const avs = (await api("/api/state")).avatars || [];
  $("avatars").innerHTML = "";
  avs.forEach((a, i) => {
    const b = document.createElement("button");
    b.className = "av-pick" + (i === 0 ? " sel" : "");
    b.title = a.name;
    b.innerHTML = `<img src="avatars/${esc(a.id)}.svg" alt="${esc(a.name)}" /><span>${esc(a.name)}</span>`;
    b.onclick = () => {
      chosenAvatar = a.id;
      document.querySelectorAll(".av-pick").forEach((x) => x.classList.remove("sel"));
      b.classList.add("sel");
    };
    $("avatars").appendChild(b);
  });
  chosenAvatar = avs[0].id;
  $("go").onclick = walkIn;
  if (sid) { $("enter").classList.add("hidden"); start(); }
}

async function walkIn() {
  const name = $("name").value.trim() || "guest";
  const res = await api("/api/join", "POST", { name, avatar: chosenAvatar, device: DEVICE_ID });
  sid = res.sid; localStorage.setItem("molgang_sid", sid);
  $("enter").classList.add("hidden");
  start();
}

function start() {
  $("me").classList.remove("hidden");
  $("tabs").classList.remove("hidden");
  document.querySelectorAll("#tabs button").forEach((b) => {
    b.onclick = () => { view = b.dataset.view; setActiveTab(); refresh(); };
  });
  setActiveTab();
  refresh();
  if (refreshTimer) clearInterval(refreshTimer);
  refreshTimer = setInterval(refresh, 1500);
}

function resetSession() {
  sid = null;
  table = null;
  localStorage.removeItem("molgang_sid");
  localStorage.removeItem("molgang_table");
  if (refreshTimer) clearInterval(refreshTimer);
  refreshTimer = null;
  $("me").classList.add("hidden");
  $("tabs").classList.add("hidden");
  ["floor", "table", "ledger", "explorer", "web", "monitor"].forEach((v) => $(v).classList.add("hidden"));
  $("enter").classList.remove("hidden");
}

function setActiveTab() {
  document.querySelectorAll("#tabs button").forEach((b) =>
    b.classList.toggle("active", b.dataset.view === view));
  ["floor", "table", "ledger", "explorer", "web", "monitor"].forEach((v) => $(v).classList.add("hidden"));
  if (view === "ledger") $("ledger").classList.remove("hidden");
  else if (view === "explorer") $("explorer").classList.remove("hidden");
  else if (view === "web") $("web").classList.remove("hidden");
  else if (view === "monitor") $("monitor").classList.remove("hidden");
  else $(table ? "table" : "floor").classList.remove("hidden");
}

// ---- render ----
async function refresh() {
  const s = await api("/api/state?sid=" + encodeURIComponent(sid));
  renderPulseHost(s.pulse_host);
  renderPresence(s.peers);
  if (sid && !s.you) {
    resetSession();
    return;
  }
  if (s.you) {
    $("me-av").innerHTML = avatarImg(s.you.avatar);
    $("me-name").textContent = s.you.name;
    if (s.you.address) {
      $("me-wallet").textContent = "👛 " + s.you.address.slice(0, 10) + "…";
      $("me-wallet").title = "your device wallet: " + s.you.address;
    }
    $("me-pulses").textContent = s.you.pulses;
    $("me-silk").textContent = s.you.silk;
    $("me-knits").textContent = s.you.knits_made;
    $("me-level").textContent = "L" + s.you.level;
    $("me-title").textContent = s.you.title;
    table = s.you.table; localStorage.setItem("molgang_table", table || "");
  }
  $("bar-woven").textContent = s.bar_woven;
  if (view === "ledger") renderLedger(s.my_knits);
  else if (view === "explorer") renderExplorer(s.explorer);
  else if (view === "web") renderWeb(await api("/api/web"));
  else if (view === "monitor") renderMonitor();
  else if (table) renderTable(s);
  else renderFloor(s);
  setActiveTab();
}

function renderPulseHost(host) {
  if (!host || !host.account) { $("pulse-host").textContent = ""; return; }
  const addr = host.account.address || "";
  const bal = host.account.balance_pls || 0;
  $("pulse-host").textContent = `Pulse host ${addr.slice(0, 10)}… · ${bal} PLS`;
  $("pulse-host").title = `${addr}\nwallet: ${host.wallet || ""}`;
}

// Cross-client awareness: show whether the DESKTOP app is live / was used before (this is the
// browser, so we surface the *other* client). The desktop reads the same /api/presence to see us.
function renderPresence(peers) {
  const el = $("presence");
  if (!el || !peers || !peers.desktop) { if (el) el.textContent = ""; return; }
  const d = peers.desktop;
  if (d.active) {
    el.textContent = "🖥️ desktop active";
    el.style.color = "#3fb950";
  } else if (d.used_before) {
    const ago = d.last_seen ? Math.round((Date.now() / 1000 - d.last_seen) / 60) : null;
    el.textContent = "🖥️ desktop seen" + (ago != null ? ` ${ago}m ago` : " before");
    el.style.color = "";
  } else {
    el.textContent = "";
  }
  el.title = "same wallet on the desktop app — " + JSON.stringify(peers);
}

function renderFloor(s) {
  const f = $("floor"); f.innerHTML = "";
  s.tables.forEach((t) => {
    // built via DOM APIs, not innerHTML: table/player names are peer-supplied,
    // and taint-tracking can't follow esc() through avatarImg either.
    const card = document.createElement("div");
    card.className = "table-card";
    const h3 = document.createElement("h3");
    h3.textContent = t.name;
    const chairs = document.createElement("div");
    chairs.className = "chairs";
    Array.from({ length: t.seats }, (_, i) => t.seated[i]).forEach((occ) => {
      const chair = document.createElement("span");
      chair.className = "chair" + (occ ? " occ" : "");
      chair.title = occ ? occ.name : "empty";
      if (occ) {
        const img = document.createElement("img");
        img.className = "chair-av";
        img.src = "avatars/" + encodeURIComponent(occ.avatar) + ".svg";
        img.alt = "";
        chair.appendChild(img);
      } else {
        chair.textContent = "·";
      }
      chairs.appendChild(chair);
    });
    const meta = document.createElement("div");
    meta.className = "dim small";
    meta.textContent = `${t.seated.length}/${t.seats} seated · ${t.fabric.length} woven`;
    const join = document.createElement("button");
    join.className = "join-table";
    join.textContent = "take a seat →";
    join.onclick = async () => {
      const st = await api("/api/sit", "POST", { sid, table: t.id });
      table = st.you ? st.you.table : t.id;
      view = "bar"; refresh();
    };
    card.append(h3, chairs, meta, join);
    f.appendChild(card);
  });
}

function renderTable(s) {
  const t = s.tables.find((x) => x.id === table);
  if (!t) { table = null; return; }
  $("table-name").textContent = "🍸 " + t.name;
  $("rename-table").classList.toggle("hidden", !t.can_rename);
  $("seats").innerHTML = t.seated.map((p) =>
    `<div class="seat ${p.you ? "you" : ""}">${avatarImg(p.avatar, "seat-av")}
      <div><b>${esc(p.name)}</b><br><span class="dim small">L${esc(p.level)} ${esc(p.title)} · ${esc(p.woven)}🧬</span></div></div>`).join("");
  $("leave-table").onclick = () => { table = null; setActiveTab(); refresh(); };
  $("rename-table").onclick = async () => {
    const nextName = prompt("Rename this table", t.name);
    if (nextName === null) return;
    const r = await api("/api/table/rename", "POST", { sid, table: t.id, name: nextName });
    if (r.error) alert(r.error);
    else refresh();
  };
  $("knit").onclick = async () => {
    const term = $("term").value.trim();
    if (!term) return;
    const r = await api("/api/propose", "POST", { sid, term });
    if (r.error) alert(r.error); else $("term").value = "";
    refresh();
  };
  $("suggest").innerHTML = "try: " + ["H2O","CO2","NaCl","CH4","NH3"].map((x) =>
    `<button class="chip" onclick="document.getElementById('term').value='${x}'">${x}</button>`).join("");
  $("open").innerHTML = t.open.length ? t.open.map((p) => {
    const v = p.votes;
    const buttons = (p.mine || p.voted) ? `<span class="dim small">${p.mine ? "your knit" : "voted ✓"}</span>` :
      `<button class="vote ok" data-pid="${esc(p.pid)}" data-v="confirm">👍 pulse</button>
       <button class="vote no" data-pid="${esc(p.pid)}" data-v="mismatch">👎 pulse</button>`;
    return `<div class="knit"><b>${esc(p.term)}</b> <span class="dim small">by ${esc(p.by)}</span>
      <span class="tally">✓${esc(v.confirm)} ✗${esc(v.mismatch)} · ${esc(v.total)}</span> ${buttons}</div>`;
  }).join("") : `<div class="dim">no open knits — brainstorm one above</div>`;
  $("open").querySelectorAll("button.vote").forEach((b) => {
    b.onclick = async () => {
      const r = await api("/api/vote", "POST", { sid, pid: b.dataset.pid, verdict: b.dataset.v });
      if (r.error) alert(r.error);
      refresh();
    };
  });
  $("fabric").innerHTML = t.fabric.length ? t.fabric.map((w) =>
    `<span class="woven" title="Fiber ${esc(w.fiber_cid)}">${esc(w.term)} <span class="dim small">·${esc(w.confirmations)}✓</span></span>`).join("") :
    `<span class="dim">nothing woven yet</span>`;
}

function renderLedger(mk) {
  if (!mk) return;
  $("ledger-summary").innerHTML =
    `<span class="bal">🪢 <b>${esc(mk.knits_made)}</b> knits</span>
     <span class="bal">🧬 <b>${esc(mk.woven)}</b> woven</span>
     <span class="bal">🗳️ <b>${esc(mk.total_votes)}</b> total votes on my knits</span>`;
  $("ledger-rows").innerHTML = mk.knits.map((k) => {
    const v = k.votes, st = k.woven ? "✅ woven" : (k.settled ? "✗ " + esc(k.outcome) : "… open");
    return `<tr><td><b>${esc(k.term)}</b></td><td class="dim">${esc(k.topic)}</td><td>${st}</td>
      <td>${esc(v.confirm)} / ${esc(v.mismatch)} / ${esc(v.abstain)} / <b>${esc(v.total)}</b></td>
      <td class="mono small">${k.fiber_cid ? esc(k.fiber_cid.slice(0, 20)) + "…" : "—"}</td></tr>`;
  }).join("") || `<tr><td colspan="5" class="dim">no knits yet — sit at a table and knit a term</td></tr>`;
}

function renderExplorer(rows) {
  $("explorer-rows").innerHTML = (rows || []).map((row) => {
    const cols = row.columns.map((c, i) => {
      const v = c.votes, rank = ["🥇","🥈","🥉"][i] || ("#" + (i + 1));
      return `<div class="ecol ${c.woven ? "won" : ""}">
        <div class="erank">${rank}</div>
        <div class="eterm"><b>${esc(c.term)}</b> <span class="dim small">by ${esc(c.by)}</span></div>
        <div class="evotes">net <b>${esc(c.net)}</b> · ✓${esc(v.confirm)} ✗${esc(v.mismatch)} – ${esc(v.abstain)} · total ${esc(v.total)}</div>
        <div class="mono small">${c.woven ? "Fiber " + esc((c.fiber_cid || "").slice(0, 16)) + "…" : (c.settled ? esc(c.outcome) : "open")}</div>
      </div>`;
    }).join("");
    return `<div class="erow"><div class="etopic">${esc(row.topic)} <span class="dim small">(${esc(row.competing)})</span></div>
      <div class="ecols">${cols}</div></div>`;
  }).join("") || `<div class="dim">no knits yet</div>`;
}

function renderWeb(w) {
  $("web-stats").innerHTML =
    `<span class="bal">🔵 <b>${esc(w.nodes)}</b> nodes</span>
     <span class="bal">🔗 <b>${esc(w.edges)}</b> edges</span>
     <span class="bal mono small">root ${esc((w.state_root || "").slice(0, 16))}…</span>`;
  const a = w.anchor || {};
  $("web-anchor").innerHTML = a.ual
    ? `🔗 anchored to OriginTrail: <span class="mono small">${esc(a.ual)}</span>
       <span class="dim small">· ${esc(a.nodes)}n/${esc(a.edges)}e · verified ${esc(a.verified)}</span>`
    : `<span class="dim">not yet anchored — weave a term to extend the web</span>`;
  $("web-recent").innerHTML = (w.recent || []).map((r) =>
    `<span class="woven" title="Fiber ${esc(r.fiber)}">${r.kind === "link" ? "🔗" : "🧬"} ${esc(r.label)} <span class="dim small">·${esc(r.confirmations)}✓ ${esc(r.by)}</span></span>`).join("")
    || `<span class="dim">empty</span>`;
  $("web-links").innerHTML = (w.links || []).map((l) =>
    `<div class="linkrow"><span class="chip">${esc(l.subject)}</span> <span class="dim small">${esc(l.relation)} →</span> <span class="chip">${esc(l.object)}</span></div>`).join("")
    || `<span class="dim">no links yet — knit two terms with "=" (e.g. <code>V2O5 = vanadium pentoxide</code>)</span>`;
  renderGraph();
}

async function renderGraph() {
  const g = await api("/api/graph");
  const s = g.stats || {};
  $("gx-stats").innerHTML =
    `<span class="bal">🔵 <b>${esc(s.nodes || 0)}</b> nodes</span>
     <span class="bal">🔗 <b>${esc(s.edges || 0)}</b> edges</span>
     <span class="bal">🧩 <b>${esc(s.clusters || 0)}</b> clusters</span>
     <span class="bal">density <b>${esc(s.density || 0)}</b></span>`;
  $("gx-hubs").innerHTML = "<b>hubs:</b> " + ((g.hubs || []).map((h) =>
    `<span class="chip" title="centrality ${esc(h.centrality)}">${esc(h.term)} <span class="dim small">·${esc(h.degree)}</span></span>`).join(" ") || "<span class='dim'>none yet</span>");
  $("gx-go").onclick = async () => {
    const t = $("gx-term").value.trim(); if (!t) return;
    const r = await api("/api/graph?term=" + encodeURIComponent(t));
    const n = r.neighbors;
    $("gx-result").innerHTML = !n ? `<span class="dim">“${esc(t)}” isn't in the web yet.</span>`
      : `<b>${esc(t)}</b> → ${(n.out.map((x) => `${esc(x.relation)} <span class="chip">${esc(x.to)}</span>`).join(", ") || "—")}<br>
         <b>${esc(t)}</b> ← ${(n.in.map((x) => `<span class="chip">${esc(x.from)}</span> ${esc(x.relation)}`).join(", ") || "—")}`;
  };
  $("gx-path").onclick = async () => {
    const a = $("gx-a").value.trim(), b = $("gx-b").value.trim(); if (!a || !b) return;
    const r = await api(`/api/graph?from=${encodeURIComponent(a)}&to=${encodeURIComponent(b)}`);
    const p = r.path;
    $("gx-result").innerHTML = !p ? `<span class="dim">one of those terms isn't woven yet.</span>`
      : p.path ? `path (${esc(p.hops)} hops): ${p.path.map((x) => `<span class="chip">${esc(x)}</span>`).join(" → ")}`
      : `<span class="dim">no path between “${esc(a)}” and “${esc(b)}” yet.</span>`;
  };
}

// ---- 📡 monitor tab (#83) — PHP parity of web/'s Monitor tab over GET /api/monitor ----
// Read-only: renders Monitor::summary() (node+registry+relay+telemetry+web+game). Every
// server-supplied string goes through mesc() before landing in innerHTML.
const mesc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const mage = (s) => (s == null ? "—" : s < 90 ? `${Math.round(s)}s` : `${Math.round(s / 60)}m`);
const mbal = (icon, val, label) => `<span class="bal">${icon} <b>${mesc(val)}</b> ${mesc(label)}</span>`;

async function renderMonitor() {
  const m = await api("/api/monitor").catch(() => null);
  if (!m || m.error) {
    $("mon-node").innerHTML = `<span class="dim">monitor unavailable — <a href="monitor.html" target="_blank" rel="noopener">try the full monitor ↗</a></span>`;
    return;
  }
  renderMonStatus(m);
  renderMonKg(m);
}

function renderMonStatus(m) {
  const n = m.node || {}, reg = m.registry || {};
  $("mon-node").innerHTML =
    mbal("🛰️", n.node || "—", n.scheme || "") +
    mbal("🔵", reg.registered ?? 0, "registered") +
    mbal("🟢", reg.online ?? 0, "online") +
    mbal("⛔", reg.revoked ?? 0, "revoked");
  const roster = reg.online_list || [];
  $("mon-roster").innerHTML = roster.length
    ? roster.map((p) =>
        `<tr><td class="mono small">${mesc(p.address)}</td><td class="dim small">${mesc(p.endpoint || "—")}</td>` +
        `<td>${mesc(mage(p.age_s))}</td></tr>`).join("")
    : `<tr><td colspan="3" class="dim">no nodes online (registered: ${mesc(reg.registered ?? 0)})</td></tr>`;

  const rl = m.relay || {}, tel = m.telemetry || {};
  $("mon-relay").innerHTML =
    mbal("✉️", rl.messages ?? 0, "messages") +
    mbal("📢", rl.broadcast ?? 0, "broadcast") +
    mbal("🎯", rl.addressed ?? 0, "addressed") +
    mbal("🏷️", (rl.topics || []).length, "topics");
  $("mon-telemetry").textContent = tel.peers_online != null
    ? `· ${tel.peers_online} live peers · ${tel.knits_per_sec ?? 0} knits/s (road-to-1M)`
    : "";

  const g = m.game || {};
  $("mon-game").innerHTML =
    mbal("🧑", g.players ?? 0, "players") +
    mbal("🤖", g.bots ?? 0, "bots") +
    mbal("🎮", g.active ?? 0, "active sessions") +
    mbal("🧵", g.woven ?? 0, "woven fibers") +
    mbal("⚡", g.votes ?? 0, "votes");
}

function renderMonKg(m) {
  const w = m.web || {};
  $("mon-web").innerHTML =
    mbal("🔵", w.nodes ?? 0, "web nodes") +
    mbal("🔗", w.edges ?? 0, "edges") +
    mbal("🧪", w.terms ?? 0, "terms") +
    mbal("🪢", w.links ?? 0, "links") +
    `<span class="bal mono small">root ${mesc((w.state_root || "—").slice(0, 14))}…</span>`;
  $("mon-anchor").innerHTML = w.ual
    ? `🔗 OriginTrail: <span class="mono small">${mesc(w.ual)}</span>` +
      `<span class="dim small"> · ${w.anchored ? "✓ verified" : "unverified"}</span>`
    : `<span class="dim">shared web not yet anchored</span>`;
}

boot();
