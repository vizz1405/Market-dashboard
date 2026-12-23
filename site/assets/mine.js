// My trades: Vizz's real POEMS trades, locked with a passphrase.
// Trades are encrypted in this browser (PBKDF2-SHA256 + AES-GCM) before they are saved to GitHub,
// so the public repo and site only ever hold scrambled data. The morning run unlocks them with the
// same passphrase (GitHub secret TRADES_KEY) and writes back locked Buy / Hold / Sell notes.
(() => {
  "use strict";
  const REPO = "vizz1405/Market-dashboard", PATH = "site/data/private/trades.enc", ITER = 250000;
  const LS = { pw: "mine.pw", tok: "mine.token", ntfy: "mine.ntfy" };
  const ls = { get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } }, set: (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (e) {} } };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const dmy = (s) => { const [y, m, d] = String(s).split("-").map(Number); return d ? `${d} ${MON[m - 1]} ${y}` : esc(s); };
  const today = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  const money = (v, c) => v == null || isNaN(v) ? "–" : (v < 0 ? "-" : "") + ({ SGD: "S$", CNY: "¥" }[c] || "$") + Math.abs(+v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const pct = (v) => v == null || isNaN(v) ? "–" : (v > 0 ? "+" : "") + (v * 100).toFixed(1) + "%";
  const cls = (v) => v > 0 ? "pos" : v < 0 ? "neg" : "";
  const HZ = { long: "Long-term", swing: "Swing", day: "Day trade" };
  const ACT = { Buy: "in", Sell: "out", "Sell part": "part", Hold: "stage" };

  // ---------- crypto ----------
  const b64 = (u8) => btoa(String.fromCharCode(...u8));
  const unb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
  async function keyFor(pw, salt) {
    const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pw), "PBKDF2", false, ["deriveKey"]);
    return crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt, iterations: ITER }, base, { name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]);
  }
  async function lock(obj, pw) {
    const salt = crypto.getRandomValues(new Uint8Array(16)), iv = crypto.getRandomValues(new Uint8Array(12));
    const ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await keyFor(pw, salt), new TextEncoder().encode(JSON.stringify(obj))));
    return { v: 1, kdf: "pbkdf2-sha256", iter: ITER, salt: b64(salt), iv: b64(iv), ct: b64(ct) };
  }
  async function unlock(blob, pw) {
    const pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(blob.iv) }, await keyFor(pw, unb64(blob.salt)), unb64(blob.ct));
    return JSON.parse(new TextDecoder().decode(pt));
  }

  // ---------- storage ----------
  const gh = (path, opt = {}) => fetch(`https://api.github.com/repos/${REPO}/contents/${path}`, { ...opt, headers: { Accept: "application/vnd.github+json", Authorization: "Bearer " + ls.get(LS.tok), ...(opt.headers || {}) }, cache: "no-store" });
  async function fetchBlob(file) {
    // Fresh copy through GitHub when a token is set (Pages can lag a minute after a save), else the site copy.
    if (ls.get(LS.tok) && file === "trades.enc") {
      const r = await gh(PATH);
      if (r.status === 404) return null;
      if (r.ok) { const j = await r.json(); S.sha = j.sha; return JSON.parse(atob(j.content.replace(/\n/g, ""))); }
    }
    const r = await fetch(`data/private/${file}?t=${Date.now()}`, { cache: "no-store" });
    return r.ok ? r.json() : null;
  }
  async function save(trades) {
    const blob = await lock({ trades }, S.pw);
    if (!S.sha) { const r = await gh(PATH); if (r.ok) S.sha = (await r.json()).sha; }
    const r = await gh(PATH, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ message: "Update locked trade log", content: btoa(JSON.stringify(blob)), ...(S.sha ? { sha: S.sha } : {}) }) });
    if (r.status === 401 || r.status === 403) throw new Error("GitHub refused the token. Check it has Contents: Read and write on Market-dashboard.");
    if (r.status === 409) { S.sha = null; throw new Error("The log changed on another device. Reload and try again."); }
    if (!r.ok) throw new Error("GitHub said " + r.status);
    S.sha = (await r.json()).content.sha;
  }

  // ---------- state ----------
  const S = { pw: ls.get(LS.pw), trades: null, notes: null, exists: null, sha: null, side: "buy", msg: "", busy: false, el: null };

  function holdings(trades) {
    const m = new Map();
    for (const t of [...trades].sort((a, b) => (a.date + a.created).localeCompare(b.date + b.created))) {
      const h = m.get(t.ticker) || { ticker: t.ticker, market: t.market, ccy: t.ccy, horizon: t.horizon, shares: 0, cost: 0, realised: 0, first: t.date };
      const fees = +t.fees || 0;
      if (t.side === "buy") { if (h.shares <= 1e-9) { h.first = t.date; h.horizon = t.horizon; } h.cost += t.shares * t.price + fees; h.shares += +t.shares; }
      else { const avg = h.shares ? h.cost / h.shares : 0, q = Math.min(+t.shares, h.shares); h.realised += q * (t.price - avg) - fees; h.cost -= avg * q; h.shares -= q; }
      m.set(t.ticker, h);
    }
    return [...m.values()];
  }

  async function load() {
    const blob = await fetchBlob("trades.enc");
    S.exists = !!blob;
    if (!S.pw) return;
    if (!blob) { S.trades = []; return; }
    try { S.trades = (await unlock(blob, S.pw)).trades || []; }
    catch (e) { S.pw = null; ls.set(LS.pw, null); S.msg = "That passphrase did not unlock your log."; return; }
    try { const nb = await fetchBlob("alerts.enc"); S.notes = nb ? await unlock(nb, S.pw) : null; } catch (e) { S.notes = null; }
  }

  // ---------- views ----------
  const field = (id, label, input) => `<label class="fld" for="${id}"><span>${label}</span>${input}</label>`;
  function viewLocked() {
    const isNew = !S.exists;
    return `<section class="hero"><p class="eyebrow">Private · locked with your passphrase</p><h1>My trades</h1>
      <p class="lede">Log the buys and sells you place on POEMS. Each morning at 7:35 AM the dashboard tells you which holdings to <b>Buy</b>, <b>Hold</b> or <b>Sell</b>.</p></section>
      <div class="card" style="max-width:520px"><h3>${isNew ? "Create a passphrase" : "Unlock your trades"}</h3>
      <p class="sub">${isNew ? "Your trades are scrambled with it on this device before they are saved, so nobody with the dashboard link can read them. Pick at least 12 characters and keep it safe: it cannot be recovered." : "Enter the passphrase you set up."}</p>
      <form id="mUnlock" class="mform">
        ${field("mPw", "Passphrase", `<input id="mPw" type="password" autocomplete="${isNew ? "new-password" : "current-password"}" minlength="${isNew ? 12 : 1}" required>`)}
        ${isNew ? field("mPw2", "Type it again", `<input id="mPw2" type="password" autocomplete="new-password" required>`) : ""}
        <label class="chk"><input id="mRem" type="checkbox" checked> Remember on this device</label>
        <div class="row"><button class="btn" type="submit">${isNew ? "Create" : "Unlock"}</button><span class="msg" role="status">${esc(S.msg)}</span></div>
      </form></div>`;
  }

  function setupCard() {
    if (ls.get(LS.tok)) return "";
    return `<h2>Finish setting up</h2><div class="card setup"><ol class="msteps">
      <li><b>Let this device save to GitHub.</b> Open <a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noopener">New fine-grained token</a>. Name it Dashboard and set Expiration to 1 year. Under Repository access, choose Only select repositories, then Market-dashboard. Under Permissions, set Contents to Read and write. Click Generate token, then paste it here.
        <form id="mTok" class="mform" style="margin-top:10px">${field("mTokIn", "GitHub token", `<input id="mTokIn" type="password" autocomplete="off" placeholder="github_pat_…" required>`)}<div class="row"><button class="btn" type="submit">Save token</button></div></form></li>
      <li><b>Let the 7:35 AM run read your trades.</b> Open <a href="https://github.com/${REPO}/settings/secrets/actions/new" target="_blank" rel="noopener">New repository secret</a>. Set Name to <code>TRADES_KEY</code> and Secret to your passphrase, then click Add secret. Do this once.</li>
      <li>On your other device, open this tab, unlock it with the same passphrase and paste a token there too. You can use the same token.</li></ol>
      <p class="small muted">The token stays in this browser only. You can revoke it anytime on GitHub.</p></div>`;
  }

  function alertsCard() {
    const t = ls.get(LS.ntfy);
    return `<h2>Phone alerts</h2><div class="card">
      <p class="sub" style="margin:0 0 12px">Each morning after the 7:35 AM run, your phone gets a ping when a holding needs action, such as "1 holding to sell". The alert never names your stocks; open this tab for the details.</p>
      ${t ? `<ol class="msteps">
        <li><b>Install the free ntfy app.</b> <a href="https://apps.apple.com/app/ntfy/id1625396347" target="_blank" rel="noopener">iPhone</a> or <a href="https://play.google.com/store/apps/details?id=io.heckel.ntfy" target="_blank" rel="noopener">Android</a>. No account needed.</li>
        <li><b>Subscribe to your alert code.</b> In the app, tap + and enter this code as the topic, on the default server:
          <div class="row" style="margin-top:8px"><code id="mNtfy" style="font-size:15px;user-select:all">${esc(t)}</code><button class="btn" type="button" id="mNtfyCopy" style="height:36px;font-size:14px;padding:0 14px">Copy</button></div></li>
        <li><b>Give the code to the morning run.</b> Open <a href="https://github.com/${REPO}/settings/secrets/actions/new" target="_blank" rel="noopener">New repository secret</a>. Set Name to <code>NTFY_TOPIC</code> and Secret to the same code, then click Add secret.</li></ol>
        <p class="small muted" style="margin:12px 0 0">Keep the code to yourself: anyone who has it can see these pings. <button class="linkbtn" id="mNtfyNew">Make a new code</button></p>`
      : `<button class="btn" type="button" id="mNtfyNew">Set up phone alerts</button>`}</div>`;
  }

  function viewOpen() {
    const T = S.trades, hs = holdings(T), open = hs.filter((h) => h.shares > 1e-9);
    const N = S.notes && S.notes.items ? S.notes.items : [], nBy = Object.fromEntries(N.filter((n) => n.shares).map((n) => [n.ticker, n]));
    let h = `<section class="hero"><p class="eyebrow">Private · ${S.notes ? "notes for " + dmy(S.notes.as_of) : "notes each morning at 7:35 AM"}</p><h1>My trades</h1>
      <p class="lede">${S.notes ? esc(S.notes.summary) : T.length ? "Your first Buy, Hold and Sell notes arrive with the next morning run." : "Log your first POEMS trade below."}</p></section>`;
    // money tiles
    const by = {};
    for (const x of open) { const n = nBy[x.ticker]; const c = by[x.ccy] || (by[x.ccy] = { cost: 0, val: 0, ok: true }); c.cost += x.cost; if (n && n.last != null) c.val += n.last * x.shares; else c.ok = false; }
    const real = {}; for (const x of hs) if (x.realised) real[x.ccy] = (real[x.ccy] || 0) + x.realised;
    const tiles = [`<div class="card"><p class="sub" style="margin:0">Open holdings</p><div class="num">${open.length}</div></div>`];
    for (const [c, v] of Object.entries(by)) { const pl = v.ok ? v.val - v.cost : null; tiles.push(`<div class="card"><p class="sub" style="margin:0">Invested, ${esc(c)}</p><div class="num">${money(v.cost, c)}</div><p class="small ${cls(pl)}" style="margin:2px 0 0">${pl == null ? "Value after the next morning run" : "Open " + (pl >= 0 ? "profit " : "loss ") + money(pl, c) + " (" + pct(pl / v.cost) + ")"}</p></div>`); }
    for (const [c, v] of Object.entries(real)) tiles.push(`<div class="card"><p class="sub" style="margin:0">Realised, ${esc(c)}</p><div class="num ${cls(v)}">${money(v, c)}</div></div>`);
    h += `<div class="grid tiles">${tiles.join("")}</div>`;
    // notes
    if (N.length) h += `<h2>What to do</h2><div class="grid notes">${N.map((n) => `<div class="card note ${n.action === "Sell" ? "sell" : ""}"><div class="card-h" style="margin-bottom:6px"><div><h3>${esc(n.ticker)}</h3><p class="sub" style="margin:0">${esc(HZ[n.horizon] || "")}${n.shares ? "" : " · idea"}</p></div><span class="pill ${ACT[n.action] || "stage"}">${esc(n.action)}</span></div>
      ${n.last != null ? `<p class="small muted" style="margin:0 0 6px">Last ${money(n.last, n.ccy)}${n.ret != null ? ` · <span class="${cls(n.ret)}">${pct(n.ret)}</span> on your cost` : ""}</p>` : ""}
      <p style="margin:0">${esc(n.why)}</p>${n.sell_if ? `<p class="small muted" style="margin:6px 0 0">${esc(n.sell_if)}</p>` : ""}</div>`).join("")}</div>`;
    h += setupCard();
    // form
    h += `<h2>Log a trade</h2><div class="card"><form id="mForm" class="mform grid-f">
      <div class="seg wide" role="group" aria-label="Buy or sell"><button type="button" id="mBuy" aria-pressed="${S.side === "buy"}">Buy</button><button type="button" id="mSell" aria-pressed="${S.side === "sell"}">Sell</button></div>
      ${field("mTk", "Ticker", `<input id="mTk" required autocapitalize="characters" autocomplete="off" placeholder="AMZN" list="mTkList"><datalist id="mTkList">${open.map((x) => `<option value="${esc(x.ticker)}">`).join("")}</datalist>`)}
      ${field("mMk", "Market", `<select id="mMk"><option value="US">US</option><option value="SGX">SGX</option><option value="CN">China A</option></select>`)}
      ${field("mSh", "Shares", `<input id="mSh" type="number" inputmode="decimal" step="any" min="0" required>`)}
      ${field("mPr", "Price per share", `<input id="mPr" type="number" inputmode="decimal" step="any" min="0" required>`)}
      ${field("mCc", "Currency", `<select id="mCc"><option>USD</option><option>SGD</option><option>CNY</option></select>`)}
      ${field("mDt", "Date", `<input id="mDt" type="date" required value="${today()}">`)}
      ${field("mFe", "Fees (optional)", `<input id="mFe" type="number" inputmode="decimal" step="any" min="0">`)}
      ${field("mHz", "Plan", `<select id="mHz"><option value="long">Long-term</option><option value="swing">Swing, about 3 months</option><option value="day">Day trade</option></select>`)}
      ${field("mNt", "Note (optional)", `<input id="mNt" autocomplete="off" placeholder="Why">`).replace('class="fld"', 'class="fld wide"')}
      <div class="row wide"><button class="btn" id="mSave" type="submit">${S.side === "buy" ? "Save buy" : "Save sell"}</button><span class="msg" id="mMsg" role="status">${esc(S.msg)}</span></div></form></div>`;
    // holdings
    h += `<h2>Holdings</h2><div class="card">${open.length ? `<div class="scroll"><table class="tbl"><thead><tr><th>Stock</th><th>Plan</th><th class="r">Shares</th><th class="r">Avg cost</th><th class="r">Last</th><th class="r">Return</th><th>Since</th></tr></thead><tbody>${open.map((x) => { const n = nBy[x.ticker], avg = x.cost / x.shares, r = n && n.last != null ? n.last / avg - 1 : null;
      return `<tr><td><b>${esc(x.ticker)}</b></td><td>${esc(HZ[x.horizon] || x.horizon)}</td><td class="r">${+x.shares.toFixed(4)}</td><td class="r">${money(avg, x.ccy)}</td><td class="r">${n && n.last != null ? money(n.last, x.ccy) : "–"}</td><td class="r ${cls(r)}">${pct(r)}</td><td>${dmy(x.first)}</td></tr>`; }).join("")}</tbody></table></div>` : `<p class="sub" style="margin:0">No open holdings yet.</p>`}</div>`;
    // trades
    const ts = [...T].sort((a, b) => (b.date + b.created).localeCompare(a.date + a.created));
    h += `<h2>All trades</h2><div class="card">${ts.length ? `<div class="scroll"><table class="tbl"><thead><tr><th>Date</th><th></th><th>Stock</th><th class="r">Shares</th><th class="r">Price</th><th>Plan</th><th></th></tr></thead><tbody>${ts.map((t) => `<tr><td>${dmy(t.date)}</td><td><span class="pill ${t.side === "buy" ? "in" : "out"}">${t.side === "buy" ? "Buy" : "Sell"}</span></td><td><b>${esc(t.ticker)}</b>${t.note ? `<br><span class="small muted">${esc(t.note)}</span>` : ""}</td><td class="r">${esc(t.shares)}</td><td class="r">${money(t.price, t.ccy)}</td><td>${esc(HZ[t.horizon] || t.horizon)}</td><td class="r"><button class="linkbtn" data-del="${esc(t.id)}">Delete</button></td></tr>`).join("")}</tbody></table></div>` : `<p class="sub" style="margin:0">No trades yet.</p>`}</div>`;
    h += alertsCard();
    h += `<p class="small muted" style="margin-top:20px"><button class="linkbtn" id="mLock">Lock and forget passphrase on this device</button> · Educational, not advice.</p>`;
    return h;
  }

  function draw() {
    if (!S.el || !document.body.contains(S.el)) return;
    S.el.innerHTML = S.pw && S.trades ? viewOpen() : viewLocked();
    bind();
  }
  const $ = (id) => document.getElementById(id);
  function say(t) { S.msg = t; const m = $("mMsg") || S.el.querySelector(".msg"); if (m) m.textContent = t; }

  function bind() {
    const u = $("mUnlock");
    if (u) u.onsubmit = async (e) => {
      e.preventDefault(); const pw = $("mPw").value;
      if (!S.exists) { if (pw.length < 12) return say("Use at least 12 characters."); if (pw !== $("mPw2").value) return say("The two passphrases do not match."); }
      S.pw = pw; S.msg = "Unlocking…"; say("Unlocking…");
      if ($("mRem").checked) ls.set(LS.pw, pw);
      await load(); if (S.pw) S.msg = ""; draw();
    };
    const tk = $("mTok");
    if (tk) tk.onsubmit = async (e) => {
      e.preventDefault(); const v = $("mTokIn").value.trim(); ls.set(LS.tok, v);
      const r = await gh(PATH).catch(() => null);
      if (!r || (r.status !== 200 && r.status !== 404)) { ls.set(LS.tok, null); alertBox("GitHub refused that token. Check it is for Market-dashboard with Contents: Read and write."); return; }
      S.msg = "Token saved on this device."; draw();
    };
    const f = $("mForm"); if (!f) return;
    $("mBuy").onclick = () => { S.side = "buy"; $("mBuy").setAttribute("aria-pressed", "true"); $("mSell").setAttribute("aria-pressed", "false"); $("mSave").textContent = "Save buy"; };
    $("mSell").onclick = () => { S.side = "sell"; $("mSell").setAttribute("aria-pressed", "true"); $("mBuy").setAttribute("aria-pressed", "false"); $("mSave").textContent = "Save sell"; };
    $("mMk").onchange = () => { $("mCc").value = { US: "USD", SGX: "SGD", CN: "CNY" }[$("mMk").value]; };
    $("mTk").onchange = () => { const x = holdings(S.trades).find((h) => h.ticker === $("mTk").value.trim().toUpperCase()); if (x) { $("mMk").value = x.market; $("mCc").value = x.ccy; $("mHz").value = x.horizon; } };
    f.onsubmit = async (e) => {
      e.preventDefault(); if (S.busy) return;
      if (!ls.get(LS.tok)) return say("Finish setting up first: paste a GitHub token above.");
      const t = { side: S.side, ticker: $("mTk").value.trim().toUpperCase(), market: $("mMk").value, ccy: $("mCc").value, shares: +$("mSh").value, price: +$("mPr").value, date: $("mDt").value, fees: +$("mFe").value || 0, horizon: $("mHz").value, note: $("mNt").value.trim(), created: new Date().toISOString() };
      if (!/^[A-Z0-9.\-]{1,12}$/.test(t.ticker) || !(t.shares > 0) || !(t.price > 0) || !t.date) return say("Fill in ticker, shares, price and date.");
      if (t.side === "sell") { const x = holdings(S.trades).find((h) => h.ticker === t.ticker); if (!x || x.shares < t.shares - 1e-9) return say(`You hold ${x ? +x.shares.toFixed(4) : 0} ${t.ticker}. Check the shares.`); }
      t.id = t.date.replaceAll("-", "") + "-" + t.ticker.replace(/[^A-Z0-9]/g, "") + "-" + Math.random().toString(36).slice(2, 8);
      S.busy = true; $("mSave").disabled = true; say("Locking and saving…");
      try { await save([...S.trades, t]); S.trades.push(t); S.side = "buy"; S.msg = `Saved: ${t.side === "buy" ? "Buy" : "Sell"} ${t.shares} ${t.ticker} at ${money(t.price, t.ccy)}. New notes come with the next update, in a few minutes.`; draw(); }
      catch (err) { say("Not saved. " + err.message); }
      finally { S.busy = false; const b = $("mSave"); if (b) b.disabled = false; }
    };
    S.el.querySelectorAll("[data-del]").forEach((b) => b.onclick = async () => {
      if (b.dataset.sure !== "1") { b.dataset.sure = "1"; b.textContent = "Tap again to delete"; setTimeout(() => { b.dataset.sure = ""; b.textContent = "Delete"; }, 4000); return; }
      const rest = S.trades.filter((t) => t.id !== b.dataset.del);
      try { b.textContent = "Deleting…"; await save(rest); S.trades = rest; S.msg = "Deleted."; draw(); } catch (err) { say("Not deleted. " + err.message); }
    });
    const nn = $("mNtfyNew"); if (nn) nn.onclick = () => { const a = crypto.getRandomValues(new Uint8Array(15)); ls.set(LS.ntfy, "mytrades-" + Array.from(a, (x) => "abcdefghijkmnpqrstuvwxyz23456789"[x % 32]).join("")); draw(); };
    const nc = $("mNtfyCopy"); if (nc) nc.onclick = async () => { try { await navigator.clipboard.writeText(ls.get(LS.ntfy)); nc.textContent = "Copied"; } catch (e) { nc.textContent = "Select and copy"; } };
    $("mLock").onclick = () => { ls.set(LS.pw, null); S.pw = null; S.trades = null; S.notes = null; S.msg = ""; draw(); };
  }
  function alertBox(t) { say(t); }

  // ---------- public ----------
  window.Mine = {
    async mount(el) { S.el = el; el.innerHTML = `<div class="loading">Loading…</div>`; try { await load(); } catch (e) { S.msg = "Could not load your log. Check your connection."; } draw(); },
    // Small line for the Today page, only on a device that remembers the passphrase.
    async banner() {
      if (!ls.get(LS.pw)) return "";
      try {
        S.pw = S.pw || ls.get(LS.pw);
        const nb = await fetchBlob("alerts.enc"); if (!nb) return "";
        const n = await unlock(nb, S.pw); const act = n.items.filter((i) => i.shares && i.action !== "Hold");
        try { if (navigator.setAppBadge) act.length ? navigator.setAppBadge(act.length) : navigator.clearAppBadge(); } catch (e) {}
        return `<a class="card link mine-banner ${act.length ? "act" : ""}" href="#/mine"><div class="card-h" style="margin:0"><div><h3>My trades</h3><p class="sub" style="margin:2px 0 0">${esc(n.summary)}${act.length ? " " + act.map((i) => `<b>${esc(i.action)} ${esc(i.ticker)}</b>`).join(", ") + "." : ""}</p></div><span class="chip">Open ›</span></div></a>`;
      } catch (e) { return ""; }
    },
  };
})();
