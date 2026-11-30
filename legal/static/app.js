"use strict";
/* Legal Advisor - the page. Plain JavaScript, no outside libraries (everything stays on this server). */

const $ = (sel, el = document) => el.querySelector(sel);
const ICONS = {
  send: '<path d="M4 12 20 4l-6 16-2.5-6.5L4 12z"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  close: '<path d="M6 6l12 12M18 6 6 18"/>',
  left: '<path d="M15 6l-6 6 6 6"/>',
  right: '<path d="M9 6l6 6-6 6"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  panel: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16M14 10l-2 2 2 2"/>',
  panelOpen: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16M13 10l2 2-2 2"/>',
  copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16v4z"/>',
  file: '<path d="M14 3H6v18h12V7l-4-4z"/><path d="M14 3v4h4"/>',
  folder: '<path d="M3 6h6l2 2h10v11H3z"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  logout: '<path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10"/>',
  ask: '<path d="M4 5h16v11H9l-5 4V5z"/>',
  library: '<path d="M5 4h4v16H5zM10 4h4v16h-4zM15 5l4 1-3 14-4-1z"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9 7 7M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1"/>',
  ext: '<path d="M14 4h6v6M20 4l-9 9M18 14v6H4V6h6"/>',
  download: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14.9-3M4 4v4h4M4 13a8 8 0 0 0 14.9 3M20 20v-4h-4"/>',
  clip: '<path d="M20 11.5 12.4 19a5 5 0 0 1-7.1-7.1L13 4.3a3.4 3.4 0 0 1 4.8 4.8l-7.7 7.6a1.7 1.7 0 0 1-2.4-2.4l7-7"/>',
  image: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="m21 16-5-5-9 9"/>',
};
const icon = (name) => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ""}</svg>`;
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (n) => Number(n || 0).toLocaleString("en-US");
const money = (n) => "$" + Number(n || 0).toFixed(Number(n) < 0.1 ? 4 : 2);

function dirOf(text) {
  const s = String(text || "").slice(0, 400);
  const ar = (s.match(/[؀-ۿ]/g) || []).length;
  const lat = (s.match(/[A-Za-z]/g) || []).length;
  return ar > lat ? "rtl" : "ltr";
}

function when(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  const today = new Date();
  const time = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === today.toDateString()) return "today " + time;
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: d.getFullYear() === today.getFullYear() ? undefined : "numeric" }) + ", " + time;
}

function toast(text, ms = 3500) {
  const t = document.createElement("div");
  t.className = "toast";
  t.textContent = text;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), ms);
}

async function api(path, opts = {}) {
  const o = { method: opts.method || "GET", headers: { "X-Requested-With": "legal-advisor" }, credentials: "same-origin" };
  if (opts.json !== undefined) {
    o.headers["Content-Type"] = "application/json";
    o.body = JSON.stringify(opts.json);
  }
  if (opts.signal) o.signal = opts.signal;
  const res = await fetch(path, o);
  if (res.status === 401) {
    location.href = "login";
    throw new Error("Please log in.");
  }
  if (opts.raw) return res;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Error ${res.status}`);
  return data;
}

/* ============================== Markdown (safe: all text is escaped first) ============================== */
const CITE = /\[((?:\s*[DEA]\d+(?:\.\d+)?\s*[,;]?)+)\]/g;
const REF = /[DEA]\d+(?:\.\d+)?/g;

function shortLabel(label) {
  const l = String(label || "");
  let m;
  if ((m = l.match(/^page (\d+)/))) return "p. " + m[1];
  if ((m = l.match(/^part (\d+)/))) return "part " + m[1];
  if ((m = l.match(/^picture (\d+)/))) return "pic " + m[1];
  return l;
}

function citeChip(ref, ctx) {
  const s = ctx.sources && ctx.sources[ref];
  let html = esc(ref), title = ref;
  if (s && s.ok) {
    if (s.kind === "email") {
      html = "✉ " + esc(s.label || ref);
      title = `${s.name} (${s.label}), ${s.file}`;
    } else if (s.kind === "file") {
      const name = String(s.name || "");
      html = `📎 <bdi>${esc(name.length > 28 ? name.slice(0, 27) + "…" : name)}</bdi>`;
      title = `${s.name} (${s.label})`;
    } else {
      const name = String(s.name || "").replace(/\.[a-z0-9]{2,4}$/i, "");
      // <bdi>: an Arabic file name does not turn the page number around
      html = `<bdi>${esc(name.length > 26 ? name.slice(0, 25) + "…" : name)}</bdi>, ${esc(shortLabel(s.label))}`;
      title = `${s.file}, ${s.label}`;
    }
  }
  const bad = s && !s.ok ? " bad" : "";
  return `<button type="button" class="cite${bad}" data-ref="${ref}" dir="ltr" title="${esc(bad ? ref + ": not found in the papers" : title)}">${html}</button>`;
}

function inline(raw, ctx) {
  let h = esc(raw);
  const codes = [];
  h = h.replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
  h = h.replace(CITE, (_, inner) => inner.match(REF).map((r) => citeChip(r, ctx)).join(""));
  h = h.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, t, u) => `<a href="${u}" target="_blank" rel="noopener noreferrer">${t}</a>`);
  h = h.replace(/(^|[\s(])(https?:\/\/[^\s<)]+[^\s<).,;:!?])/g, (_, p, u) => `${p}<a href="${u}" target="_blank" rel="noopener noreferrer">${u}</a>`);
  h = h.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  h = h.replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\w)/g, "$1<em>$2</em>");
  return h.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[i]}</code>`);
}

function renderList(items, ctx) {
  let html = "";
  const stack = [];
  for (const it of items) {
    if (!stack.length || it.indent > stack[stack.length - 1].indent) {
      html += `<${it.type}>`;
      stack.push(it);
    } else {
      while (stack.length > 1 && it.indent < stack[stack.length - 1].indent) html += `</li></${stack.pop().type}>`;
      html += "</li>";
    }
    html += `<li dir="auto">${inline(it.text, ctx).replace(/\n/g, "<br>")}`;
  }
  while (stack.length) html += `</li></${stack.pop().type}>`;
  return html;
}

function md(text, ctx = {}) {
  const lines = String(text || "").replace(/\r/g, "").split("\n");
  const out = [];
  const para = [];
  const flush = () => {
    if (!para.length) return;
    const t = para.join("\n");
    out.push(`<p dir="${dirOf(t)}">${inline(t, ctx).replace(/\n/g, "<br>")}</p>`);
    para.length = 0;
  };
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    let m;
    if (/^\s*```/.test(line)) {
      flush();
      const buf = [];
      i++;
      while (i < lines.length && !/^\s*```/.test(lines[i])) buf.push(lines[i++]);
      i++;
      out.push(`<pre><code>${esc(buf.join("\n"))}</code></pre>`);
    } else if ((m = line.match(/^(#{1,6})\s+(.*)$/))) {
      flush();
      const n = Math.min(4, m[1].length);
      out.push(`<h${n} dir="${dirOf(m[2])}">${inline(m[2], ctx)}</h${n}>`);
      i++;
    } else if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) {
      flush();
      out.push("<hr>");
      i++;
    } else if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      flush();
      const rows = [];
      while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(lines[i++]);
      const cells = (r) => r.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
      const head = cells(rows[0]);
      const dir = dirOf(rows.join(" "));
      out.push(`<div class="table-wrap"><table dir="${dir}"><thead><tr>${head.map((c) => `<th>${inline(c, ctx)}</th>`).join("")}</tr></thead><tbody>` +
        rows.slice(2).map((r) => `<tr>${cells(r).map((c) => `<td>${inline(c, ctx)}</td>`).join("")}</tr>`).join("") + "</tbody></table></div>");
    } else if (/^\s*>/.test(line)) {
      flush();
      const buf = [];
      while (i < lines.length && /^\s*>/.test(lines[i])) buf.push(lines[i++].replace(/^\s*>\s?/, ""));
      out.push(`<blockquote>${md(buf.join("\n"), ctx)}</blockquote>`);
    } else if (/^\s*([-*+•]|\d+[.)])\s+/.test(line)) {
      flush();
      const items = [];
      while (i < lines.length) {
        const lm = lines[i].match(/^(\s*)([-*+•]|\d+[.)])\s+(.*)$/);
        if (lm) {
          items.push({ indent: lm[1].replace(/\t/g, "    ").length, type: /\d/.test(lm[2]) ? "ol" : "ul", text: lm[3] });
          i++;
        } else if (items.length && /^\s{2,}\S/.test(lines[i])) {
          items[items.length - 1].text += "\n" + lines[i].trim();
          i++;
        } else break;
      }
      out.push(renderList(items, ctx));
    } else if (!line.trim()) {
      flush();
      i++;
    } else {
      para.push(line);
      i++;
    }
  }
  flush();
  return out.join("");
}

/* ============================== state, start ============================== */
const S = { warnedPapers: new Set(), me: null, chats: [], chatId: null, messages: [], busy: false, ctrl: null, web: true, view: "ask", pending: [],
  paneMode: "both", mailGroup: "", mailOffset: 0, mailItems: [], libFolder: null };

const SUGGEST = [
  "List all his court cases: court, case number, parties, subject and status",
  "Make a timeline of the Ajman court case with Verizon",
  "What is the Vasos case in Cyprus about? What is the latest step?",
  "Summarise the Marbella house contracts in Spain",
  "ما هي آخر الأحكام في قضية عجمان؟",
  "Prepare 10 questions for his lawyer about the Spain case",
];

function setupStatic() {
  const labels = { ask: ["ask", "Ask"], library: ["library", "Library"], emails: ["mail", "Emails"], settings: ["gear", "Settings"] };
  document.querySelectorAll("#tabs a").forEach((a) => {
    const [ic, text] = labels[a.dataset.view];
    a.innerHTML = `${icon(ic)}<span class="lbl">${text}</span>`;
  });
  $("#menuBtn").innerHTML = icon("menu");
  $("#sideHide").innerHTML = icon("panel");
  $("#sideShow").innerHTML = `${icon("panelOpen")} Chats`;
  $("#newChat").innerHTML = `${icon("plus")} New question`;
  $("#send").innerHTML = `${icon("send")} Ask`;
  $("#stop").innerHTML = `${icon("stop")} Stop`;
  $("#mailSync").innerHTML = `${icon("refresh")} Get new emails`;
  $("#attachBtn").innerHTML = icon("clip");
}

/* The chats panel: slid away (more room for the answer) or shown. Remembered on this device. */
function setSide(closed, save = true) {
  document.body.classList.toggle("side-closed", !!closed);
  if (save) { try { localStorage.setItem("legal-side", closed ? "closed" : "open"); } catch (_) { /* private mode */ } }
}

function renderWeb() {
  const b = $("#webToggle");
  b.classList.toggle("on", S.web);
  b.innerHTML = `${icon("globe")} Laws online: ${S.web ? "on" : "off"}`;
}

async function boot() {
  setupStatic();
  try {
    S.me = await api("api/me");
  } catch (err) {
    toast(err.message, 8000);
    return;
  }
  S.web = !!S.me.web_default;
  try { const saved = localStorage.getItem("legal-web"); if (saved !== null) S.web = saved === "1"; } catch (_) { /* private mode */ }
  renderWeb();
  try { setSide(localStorage.getItem("legal-side") === "closed", false); } catch (_) { /* private mode */ }
  $("#ownerLine").textContent = `for ${S.me.owner}`;
  if (S.me.hub) { $("#hubLink").href = S.me.hub + "/"; $("#hubLink").classList.remove("hidden"); }
  await loadChats();
  bind();
  route();
}

function route() {
  const view = (location.hash || "#ask").slice(1).split("/")[0];
  S.view = ["ask", "library", "emails", "settings"].includes(view) ? view : "ask";
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("hidden", v.id !== "view-" + S.view));
  document.querySelectorAll("#tabs a").forEach((a) => a.classList.toggle("on", a.dataset.view === S.view));
  $("#menuBtn").classList.toggle("hidden", S.view !== "ask");
  $("#sideShow").classList.toggle("hidden", S.view !== "ask");
  $("#side").classList.remove("open");
  if (S.view === "ask") renderThread();
  if (S.view === "library") loadLibrary();
  if (S.view === "emails") loadEmails(true);
  if (S.view === "settings") loadSettings();
}

/* ============================== chats ============================== */
async function loadChats() {
  try {
    S.chats = (await api("api/chats")).chats;
  } catch (err) {
    S.chats = [];
  }
  const list = $("#chatList");
  if (!S.chats.length) {
    list.innerHTML = '<div class="side-empty">No questions yet.</div>';
    return;
  }
  list.innerHTML = S.chats.map((c) => `
    <div class="chat-item${c.id === S.chatId ? " on" : ""}" data-id="${c.id}">
      <button class="t" data-act="open" title="${esc(c.title)}"><div dir="auto">${esc(c.title)}</div><small>${esc(when(c.updated))}</small></button>
      <button class="act" data-act="rename" aria-label="Rename" title="Rename">${icon("edit")}</button>
      <button class="act" data-act="delete" aria-label="Delete" title="Delete">${icon("trash")}</button>
    </div>`).join("");
}

async function openChat(id) {
  if (S.busy) return toast("Please wait until the answer is finished (or press Stop).");
  try {
    const data = await api(`api/chats/${id}`);
    S.chatId = id;
    S.messages = data.messages;
    location.hash = "#ask";
    renderThread(true);
    loadChats();
    $("#side").classList.remove("open");
  } catch (err) {
    toast(err.message);
  }
}

function newChat() {
  if (S.busy) return toast("Please wait until the answer is finished (or press Stop).");
  S.chatId = null;
  S.messages = [];
  location.hash = "#ask";
  renderThread();
  loadChats();
  $("#side").classList.remove("open");
  $("#question").focus();
}

/* ============================== the conversation ============================== */
function welcomeHtml() {
  const lib = S.me.library || {};
  const mail = S.me.emails || {};
  const stats = `${num(lib.files)} files and ${num(lib.parts)} pages` +
    (mail.total ? `, and ${num(mail.total)} legal emails.` : ". His legal emails are not linked yet.");
  const warn = !S.me.ai_on ? '<p class="warnbox">AI is off: put OPENAI_API_KEY in .env and restart the app.</p>' : "";
  return `<div class="welcome">
    <svg class="mark" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M16 4v23M9 27h14M6 9h20M16 6.5 16 9"/><path d="M8 9 3.5 18a4.5 3 0 0 0 9 0L8 9zM24 9l-4.5 9a4.5 3 0 0 0 9 0L24 9z"/></svg>
    <h2>What would you like to know?</h2>
    <p>Every answer comes from his own papers and legal emails, and names the page each fact is on.</p>
    ${warn}
    <div class="chips">${SUGGEST.map((q) => `<button class="chip" data-q="${esc(q)}" dir="${dirOf(q)}">${esc(q)}</button>`).join("")}</div>
    <div class="stats">${esc(stats)}</div>
  </div>`;
}

function stepsHtml(m) {
  const steps = m.live ? m.steps || [] : (m.meta && m.meta.steps) || [];
  if (m.live) {
    if (!steps.length && !m.content) return '<div class="steps"><div class="step live">Thinking…</div></div>';
    if (!steps.length) return "";
    const shown = steps.slice(-4);
    return `<div class="steps">${shown.map((s, i) => `<div class="step${i === shown.length - 1 && !m.content ? " live" : ""}" dir="auto">${esc(s)}</div>`).join("")}</div>`;
  }
  if (!steps.length) return "";
  const looked = (m.meta.looked || []).length;
  return `<div class="steps"><details><summary>${steps.length} step${steps.length > 1 ? "s" : ""}${looked ? `, ${looked} page${looked > 1 ? "s" : ""} read` : ""}</summary>
    ${steps.map((s) => `<div class="step" dir="auto">${esc(s)}</div>`).join("")}</details></div>`;
}

function sourcesHtml(m) {
  const src = m.sources || [];
  const web = (m.meta && m.meta.web) || [];
  if (m.live || (!src.length && !web.length)) return "";
  let h = '<div class="sources"><div class="label">Sources</div>';
  for (const s of src) {
    const what = s.ok ? `<bdi>${esc(s.name)}</bdi>, ${esc(s.label)}` : "not found in the papers";
    h += `<button type="button" class="src${s.ok ? "" : " bad"}" data-ref="${esc(s.ref)}" dir="ltr" title="${esc(s.file || "")}">${icon(s.kind === "email" ? "mail" : s.kind === "file" ? "clip" : "file")}<b>${esc(s.ref)}</b><span>${what}</span></button>`;
  }
  for (const w of web) {
    if (!/^https?:\/\//i.test(w.url || "")) continue;
    let host = "";
    try { host = new URL(w.url).hostname.replace(/^www\./, ""); } catch (_) { host = "web"; }
    h += `<a class="src" href="${esc(w.url)}" target="_blank" rel="noopener noreferrer" dir="ltr" title="${esc(w.url)}">${icon("globe")}<b>${esc(host)}</b><span><bdi>${esc(w.title)}</bdi></span></a>`;
  }
  return h + "</div>";
}

function aiHtml(m, index) {
  const ctx = { sources: Object.fromEntries((m.sources || []).map((s) => [s.ref, s])) };
  const isError = m.error || (m.meta && m.meta.error);
  let body = md(m.content, ctx);
  if (m.live && m.content) body += '<span class="typing"></span>';
  if (m.error) body += `<p class="warnbox">⚠️ ${esc(m.error)}</p>`;
  let foot = "";
  if (!m.live && m.content) {
    const meta = m.meta || {};
    const bits = [];
    if (meta.model) bits.push(esc(meta.model));
    if (meta.cost !== undefined) bits.push(money(meta.cost));
    if (meta.usage && meta.usage.web_searches) bits.push(`${meta.usage.web_searches} web search${meta.usage.web_searches > 1 ? "es" : ""}`);
    foot = `<div class="foot-row">${bits.map((b) => `<span>${b}</span>`).join("")}<span class="grow"></span>
      <button class="btn ghost" data-act="copy" data-index="${index}">${icon("copy")} Copy</button></div>`;
  }
  return `<div class="msg ai${isError ? " error" : ""}" data-index="${index}"><div class="card">${stepsHtml(m)}<div class="md">${body}</div>${sourcesHtml(m)}${foot}</div></div>`;
}

function renderThread(toBottom) {
  const thread = $("#thread");
  if (!S.me) return;
  if (!S.messages.length) {
    thread.innerHTML = welcomeHtml();
    return;
  }
  thread.innerHTML = S.messages.map((m, i) => m.role === "user" ? userHtml(m, i) : aiHtml(m, i)).join("");
  if (toBottom) scrollDown(true);
}

function fileChip(a) {
  const state = a.status === "ignored" ? " ignored" : a.status === "used" ? " used" : "";
  const note = a.status === "ignored" ? `Set aside: ${a.reason || "not a legal document"}`
    : a.status === "used" ? `Used${a.reason ? ": " + a.reason : ""}` : "Sent with the question";
  return `<a class="file-chip${state}" href="api/uploads/${a.id}" target="_blank" rel="noopener" title="${esc(note)}">
    ${icon(a.kind === "image" ? "image" : "clip")}<span class="nm"><bdi>${esc(a.name)}</bdi></span>
    ${a.status === "ignored" ? `<span class="why">set aside</span>` : ""}</a>`;
}

function userHtml(m, index) {
  const files = (m.attachments || []).length ? `<div class="att-chips">${m.attachments.map(fileChip).join("")}</div>` : "";
  const ignored = (m.attachments || []).filter((a) => a.status === "ignored");
  const why = ignored.length ? `<div class="att-note">${ignored.map((a) =>
    `<div><bdi>${esc(a.name)}</bdi>: ${esc(a.reason || "not a legal document")}. Not used.</div>`).join("")}</div>` : "";
  return `<div class="msg user" data-index="${index}"><div class="user-wrap"><div class="bubble" dir="${dirOf(m.content)}">${esc(m.content)}</div>${files}${why}</div></div>`;
}

/* ---------- files waiting to go with the next question ---------- */
const ACCEPT = /\.(pdf|docx|png|jpe?g|webp|gif|txt|md|csv|eml)$/i;
let fileKey = 0;

function renderPending() {
  const box = $("#attachList");
  box.classList.toggle("hidden", !S.pending.length);
  box.innerHTML = S.pending.map((p) => {
    const state = p.error ? " err" : p.id ? "" : " busy";
    const what = p.error ? esc(p.error) : p.id ? `${Math.max(1, Math.round(p.size / 1024))} KB` : `${p.progress}%`;
    return `<span class="file-chip pending${state}" title="${esc(p.error || p.name)}">${icon(/\.(png|jpe?g|webp|gif)$/i.test(p.name) ? "image" : "clip")}
      <span class="nm"><bdi>${esc(p.name)}</bdi></span><span class="why">${what}</span>
      <button type="button" class="x" data-key="${p.key}" aria-label="Remove ${esc(p.name)}">${icon("close")}</button></span>`;
  }).join("");
}

function addFiles(list) {
  for (const file of Array.from(list || [])) {
    if (S.pending.length >= 8) { toast("At most 8 files with one question."); break; }
    const p = { key: ++fileKey, name: file.name, size: file.size, progress: 0, id: null, error: "" };
    S.pending.push(p);
    if (!ACCEPT.test(file.name)) p.error = "This file type cannot be read: PDF, Word (.docx), pictures or text only.";
    else if (file.size > 20 * 1024 * 1024) p.error = "Too big: the most is 20 MB.";
    else uploadOne(p, file);
  }
  renderPending();
}

function uploadOne(p, file) {
  const xhr = new XMLHttpRequest();
  p.xhr = xhr;
  xhr.open("POST", "api/uploads");
  xhr.setRequestHeader("X-Requested-With", "legal-advisor");
  xhr.setRequestHeader("X-File-Name", encodeURIComponent(file.name));
  xhr.setRequestHeader("Content-Type", "application/octet-stream");
  xhr.upload.onprogress = (e) => { if (e.lengthComputable) { p.progress = Math.round((e.loaded / e.total) * 100); renderPending(); } };
  xhr.onload = () => {
    let data = {};
    try { data = JSON.parse(xhr.responseText); } catch (_) { /* not JSON */ }
    if (xhr.status === 401) { location.href = "login"; return; }
    if (xhr.status === 200) { p.id = data.id; p.info = data; } else p.error = data.detail || `Upload failed (${xhr.status}).`;
    p.xhr = null;
    renderPending();
  };
  xhr.onerror = () => { p.error = "Upload failed: the connection broke off."; p.xhr = null; renderPending(); };
  xhr.send(file);
}

function removePending(key) {
  const p = S.pending.find((x) => x.key === key);
  if (!p) return;
  if (p.xhr) p.xhr.abort();
  if (p.id) api(`api/uploads/${p.id}`, { method: "DELETE" }).catch(() => {});
  S.pending = S.pending.filter((x) => x.key !== key);
  renderPending();
}

function nearBottom() {
  const sc = $("#scroll");
  return sc.scrollHeight - sc.scrollTop - sc.clientHeight < 140;
}

function scrollDown(force) {
  const sc = $("#scroll");
  if (force || nearBottom()) sc.scrollTop = sc.scrollHeight;
}

let liveFrame = 0;
function updateLive(m, index) {
  if (liveFrame) return;
  liveFrame = requestAnimationFrame(() => {
    liveFrame = 0;
    const stick = nearBottom();
    const el = document.querySelector(`.msg.ai[data-index="${index}"]`);
    if (el) el.outerHTML = aiHtml(m, index);
    if (stick) scrollDown(true);
  });
}

function setBusy(on) {
  S.busy = on;
  $("#send").classList.toggle("hidden", on);
  $("#stop").classList.toggle("hidden", !on);
}

async function readEvents(res, onEvent) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let cut;
    while ((cut = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, cut);
      buf = buf.slice(cut + 2);
      for (const line of block.split("\n")) {
        if (line.startsWith("data: ")) {
          try { onEvent(JSON.parse(line.slice(6))); } catch (err) { console.error(err); }
        }
      }
    }
  }
}

async function ask(text) {
  if (S.busy) return;
  const box = $("#question");
  if (S.pending.some((p) => !p.id && !p.error)) return toast("Please wait until the files are uploaded.");
  const ready = S.pending.filter((p) => p.id);
  let question = String(text ?? box.value).trim();
  if (!question && ready.length) question = "What are these files about? How do they relate to his cases?";
  if (!question) return;
  box.value = "";
  autosize();
  const asked = { role: "user", content: question, attachments: ready.map((p) => ({ ...p.info, status: "new" })) };
  S.messages.push(asked);
  const userIndex = S.messages.length - 1;
  const m = { role: "assistant", content: "", sources: [], meta: {}, live: true, steps: [] };
  S.messages.push(m);
  const index = S.messages.length - 1;
  S.pending = [];
  renderPending();
  renderThread(true);
  setBusy(true);
  S.ctrl = new AbortController();
  const setFile = (a) => {
    const i = asked.attachments.findIndex((x) => x.id === a.id);
    if (i < 0) return;
    asked.attachments[i] = a;
    const el = document.querySelector(`.msg.user[data-index="${userIndex}"]`);
    if (el) el.outerHTML = userHtml(asked, userIndex);
  };
  try {
    const res = await api("api/ask", { method: "POST", raw: true, signal: S.ctrl.signal,
      json: { question, chat_id: S.chatId, web: S.web, attachments: ready.map((p) => p.id) } });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(typeof data.detail === "string" ? data.detail : `Error ${res.status}`);
    }
    await readEvents(res, (ev) => {
      if (ev.type === "chat") {
        if (S.chatId !== ev.chat_id) { S.chatId = ev.chat_id; loadChats(); }
      } else if (ev.type === "attachment") {
        setFile(ev.attachment);
      } else if (ev.type === "status") {
        m.steps.push(ev.text);
        updateLive(m, index);
      } else if (ev.type === "delta") {
        m.content += ev.text;
        updateLive(m, index);
      } else if (ev.type === "done") {
        (ev.attachments || []).forEach((a) => { const i = asked.attachments.findIndex((x) => x.id === a.id); if (i >= 0) asked.attachments[i] = a; });
        m.content = ev.answer;
        m.sources = ev.sources || [];
        m.meta = { looked: ev.looked, web: ev.web, usage: ev.usage, cost: ev.cost, model: ev.model, steps: m.steps };
      } else if (ev.type === "error") {
        m.error = ev.text;
      }
    });
  } catch (err) {
    if (err.name === "AbortError") m.content += (m.content ? "\n\n" : "") + "*(stopped)*";
    else m.error = err.message;
  } finally {
    m.live = false;
    if (m.error && !m.meta.steps) m.meta.steps = m.steps;
    setBusy(false);
    S.ctrl = null;
    const stick = nearBottom();
    renderThread();
    if (stick) scrollDown(true);
    loadChats();
  }
}

function plainCopy(m) {
  const byRef = Object.fromEntries((m.sources || []).map((s) => [s.ref, s]));
  return String(m.content || "").replace(CITE, (_, inner) => " (" + inner.match(REF).map((r) => {
    const s = byRef[r];
    return s && s.ok ? `${s.name}, ${s.label}` : r;
  }).join("; ") + ")");
}

function autosize() {
  const box = $("#question");
  box.style.height = "auto";
  box.style.height = Math.min(box.scrollHeight, window.innerHeight * 0.4) + "px";
}

/* ============================== the drawer: one page, one email ============================== */
function openDrawer() {
  $("#drawer").classList.remove("hidden");
  $("#scrim").classList.add("show");
}

function closeDrawer() {
  $("#drawer").classList.add("hidden");
  $("#scrim").classList.remove("show");
}

function openRef(ref) {
  const m = String(ref).match(/^([DEA])(\d+)(?:\.(\d+))?$/);
  if (!m) return;
  if (m[1] === "A") window.open(`api/uploads/${m[2]}`, "_blank", "noopener");
  else if (m[1] === "D" && m[3]) openPart(+m[2], +m[3]);
  else if (m[1] === "D") openFile(+m[2]);
  else openEmail(+m[2]);
}

async function openFile(fileId) {
  try {
    const r = await api(`api/files/${fileId}/first`);
    openRef(r.ref);
  } catch (err) {
    toast(err.message);
  }
}

async function openPart(fileId, no) {
  let p;
  try {
    p = await api(`api/parts/${fileId}/${no}`);
  } catch (err) {
    return toast(err.message);
  }
  S.curPart = { fileId: p.file_id, no: p.no };
  const folders = p.file.split("/").slice(0, -1).join(" › ");
  const same = p.text.trim() === p.english.trim();
  const mode = same ? "both" : S.paneMode;
  const pageLink = p.original ? `api/original/${p.file_id}${p.page ? "#page=" + p.page : ""}` : "";
  $("#drawerHead").innerHTML = `
    <div class="row">
      <div class="path"><div dir="auto">${esc(folders)}</div><h3 dir="auto">${esc(p.name)}</h3></div>
      <button class="btn ghost icon-only" data-act="close" aria-label="Close">${icon("close")}</button>
    </div>
    <div class="nav">
      <button class="btn icon-only" data-act="part" data-file="${p.file_id}" data-no="${p.prev ?? ""}" ${p.prev == null ? "disabled" : ""} aria-label="Previous page">${icon("left")}</button>
      <span><b>${esc(p.label)}</b> <span class="muted small">(${p.index} of ${p.total})</span></span>
      <button class="btn icon-only" data-act="part" data-file="${p.file_id}" data-no="${p.next ?? ""}" ${p.next == null ? "disabled" : ""} aria-label="Next page">${icon("right")}</button>
      <span class="badge">${esc(p.language || "")}</span>
      <span class="grow"></span>
      ${same ? "" : `<div class="seg" id="paneSeg">${["both", "original", "english"].map((k) => `<button type="button" data-mode="${k}" class="${mode === k ? "on" : ""}">${k[0].toUpperCase() + k.slice(1)}</button>`).join("")}</div>`}
    </div>
    <div class="nav">
      ${pageLink ? `<a class="btn" href="${pageLink}" target="_blank" rel="noopener">${icon("ext")} Open the original${p.page ? " at this page" : ""}</a>` : ""}
      <button class="btn" data-act="ask-file" data-ref="D${p.file_id}" data-name="${esc(p.name)}">${icon("ask")} Ask about this file</button>
      <span class="muted small">${esc(p.ref)}, ${p.method === "ocr" ? "read from the scanned page" : p.method === "text" ? "text taken from the file" : esc(p.method)}</span>
    </div>`;
  const warn = p.status === "check" ? '<div class="warnbox">This page may be read incompletely. Check the original.</div>' : "";
  const block = (title, text) => `<div class="pane-title">${title}</div><div class="text-block" dir="${dirOf(text)}">${esc(text || "(empty)")}</div>`;
  let body = warn;
  if (same) body += block("Text", p.text);
  else {
    if (mode !== "english") body += block("Original", p.text);
    if (mode !== "original") body += block("English", p.english);
  }
  $("#drawerBody").innerHTML = body;
  $("#drawerBody").scrollTop = 0;
  openDrawer();
}

async function openEmail(id) {
  let e;
  try {
    e = await api(`api/emails/${id}`);
  } catch (err) {
    return toast(err.message);
  }
  const badges = (e.groups || []).map((g) => `<span class="badge${g === "court" ? " court" : ""}">${g === "court" ? "Court order" : "Lawyer"}</span>`).join(" ");
  $("#drawerHead").innerHTML = `
    <div class="row">
      <div class="path"><div>${esc(e.date)}${e.mailbox ? ", " + esc(e.mailbox) : ""}</div><h3 dir="auto">${esc(e.subject || "(no subject)")}</h3></div>
      <button class="btn ghost icon-only" data-act="close" aria-label="Close">${icon("close")}</button>
    </div>
    <div class="nav">${badges}${e.action_needed ? ' <span class="badge warn">Action needed</span>' : ""}<span class="grow"></span>
      <button class="btn" data-act="ask-email" data-ref="E${e.email_id}" data-name="${esc(e.subject || "")}">${icon("ask")} Ask about this email</button></div>`;
  const kv = [["From", e.from], ["To", e.to], ["Cc", e.cc], ["Mailbox", e.mailbox]]
    .filter(([, v]) => v).map(([k, v]) => `<dt>${k}</dt><dd dir="auto">${esc(v)}</dd>`).join("");
  const atts = (e.attachments || []).map((a) => {
    const skipped = a.status === "skipped";
    const waiting = a.scanned_pages_not_read_yet || 0;
    return `
    <div class="att" data-att="${a.attachment_no}"><div class="row">${icon("file")}<span class="grow" dir="auto">${esc(a.name)} <span class="muted small">${a.size ? Math.round(a.size / 1024) + " KB" : ""}${a.pages ? ` · ${a.pages} page${a.pages > 1 ? "s" : ""}` : ""}${skipped ? ` · ${esc(a.note || "not read")}` : ""}</span></span>
      ${waiting ? `<button class="btn" data-act="read-att" data-email="${e.email_id}" data-att="${a.attachment_no}" title="The scanned pages are read once by the AI (a small cost); the text is kept">Read ${waiting} scanned page${waiting > 1 ? "s" : ""}</button>` : ""}
      ${skipped ? "" : `<a class="btn" href="api/emails/${e.email_id}/attachments/${a.attachment_no}">${icon("download")} Download</a>`}</div>
      <div class="att-text">${a.text ? `<details><summary class="small muted">Text read from it</summary><pre dir="${dirOf(a.text)}">${esc(a.text)}</pre></details>` : ""}</div></div>`;
  }).join("");
  $("#drawerBody").innerHTML = `<dl class="kv">${kv}</dl>
    ${e.summary ? `<div class="pane-title">AI summary</div><div class="text-block" dir="${dirOf(e.summary)}">${esc(e.summary)}</div>` : ""}
    <div class="pane-title">Email</div><div class="text-block" dir="${dirOf(e.body)}">${esc(e.body)}</div>
    ${atts ? `<div class="pane-title">Attachments</div>${atts}` : ""}`;
  $("#drawerBody").scrollTop = 0;
  openDrawer();
}

async function readAttachment(btn) {
  const box = btn.closest(".att").querySelector(".att-text");
  btn.disabled = true;
  btn.textContent = "Reading the scanned pages…";
  let a;
  try {
    a = await api(`api/emails/${btn.dataset.email}/attachments/${btn.dataset.att}/text`);
  } catch (err) {
    btn.disabled = false;
    btn.textContent = "Try again";
    return toast(err.message);
  }
  const text = (a.parts || []).filter((p) => p.text).map((p) => `--- ${p.label} ---\n${p.text}` + (p.english ? `\n[English]\n${p.english}` : "")).join("\n\n");
  const left = a.waiting_ocr || 0;
  box.innerHTML = (text ? `<details open><summary class="small muted">Text read from it</summary><pre dir="${dirOf(text)}">${esc(text)}</pre></details>` : "") +
    ((a.problems || []).length ? `<p class="warnbox">${esc(a.problems.join(" · "))}</p>` : "");
  if (left) { btn.disabled = false; btn.textContent = `Read ${left} more page${left > 1 ? "s" : ""}`; }
  else btn.remove();
}

function askAbout(ref, name) {
  closeDrawer();
  location.hash = "#ask";
  const box = $("#question");
  box.value = `About ${ref} (${name}): `;
  autosize();
  box.focus();
}

/* ============================== Library ============================== */
async function loadLibrary() {
  const holder = $("#libFolders");
  let data;
  try {
    data = await api("api/library");
  } catch (err) {
    holder.innerHTML = `<div class="list"><div class="empty">${esc(err.message)}</div></div>`;
    return;
  }
  const st = data.stats || {};
  $("#paperBar").classList.toggle("hidden", !data.can_upload);
  if (data.can_upload) loadPapers();
  $("#libLead").textContent = st.files
    ? `${num(st.files)} files, ${num(st.parts)} readable pages (copied ${st.copied}). Each page shows the English next to the original.`
    : "No legal database yet: the system manager loads it.";
  if (S.libFolder) return showFolder(S.libFolder);
  const groups = {};
  for (const f of data.folders) {
    const [top, ...rest] = f.folder.split("/");
    (groups[top] = groups[top] || []).push({ ...f, short: rest.join("/") || top });
  }
  holder.innerHTML = Object.entries(groups).map(([top, list]) => `
    <div class="group-title" dir="auto">${esc(top)}</div>
    <div class="folders">${list.map((f) => `<button class="folder" data-folder="${esc(f.folder)}">${icon("folder")}<div><b dir="auto">${esc(f.short)}</b><small>${f.files} file${f.files > 1 ? "s" : ""}, ${num(f.parts)} pages</small></div></button>`).join("")}</div>`).join("");
}

/* ---- papers Dr. Aziz uploads: kept and read (text by code, scans by OCR) in the email assistant ---- */
let paperTimer = 0;
async function loadPapers() {
  clearTimeout(paperTimer);
  let data;
  try {
    data = await api("api/papers");
  } catch (err) {
    $("#paperList").innerHTML = `<p class="warnbox">${esc(err.message)}</p>`;
    return;
  }
  const docs = (data.documents || []).slice(0, 15);
  if (!docs.length) { $("#paperList").innerHTML = ""; return; }
  const aside = (d) => d.legal === false && !d.kept;  // the AI thinks it is not a legal paper and he has not kept it
  for (const d of docs) {  // say it once, when the reading finds it
    if (aside(d) && !S.warnedPapers.has(d.id)) {
      S.warnedPapers.add(d.id);
      toast(`⚠️ "${d.name}" does not look like a legal paper (${d.legal_reason || "unrelated"}). Keep it or remove it.`, 8000);
    }
  }
  const line = (d) => d.status === "reading"
    ? `Reading… ${num(d.read)} of ${num(d.parts || 0)} parts ready`
    : d.status === "error" ? `Problem: ${esc(d.error || d.note || "could not be read")}`
    : `Ready · ${num(d.read)} part${d.read === 1 ? "" : "s"}${d.skipped ? ` · ${d.skipped} not kept (ID)` : ""}` +
      (d.legal && d.legal_reason ? ` · ${esc(d.legal_reason)}` : "");
  $("#paperList").innerHTML = `<div class="group-title">Uploaded files</div><div class="list">` + docs.map((d) => `
    <div class="item paper${aside(d) ? " aside" : ""}">
      <button class="open" type="button" ${d.read ? `data-file="${d.id}"` : "disabled"}>
        <div class="t" dir="auto">${icon("file")} ${esc(d.name)}</div>
        <div class="m"><span dir="auto">${esc(d.folder)}</span><span class="${d.status === "error" ? "bad" : ""}">${line(d)}</span><span class="muted">D${d.id}</span></div>
        ${aside(d) ? `<div class="warn-line">⚠️ This does not look like a legal paper: <b dir="auto">${esc(d.legal_reason || "unrelated")}</b>. It is set aside: the AI does not use it until you keep it.</div>` : ""}
      </button>
      ${aside(d) ? `<button class="btn" type="button" data-keep-paper="${d.id}">Keep it</button>` : ""}
      <button class="btn ghost icon-only" type="button" data-del-paper="${d.id}" data-name="${esc(d.name)}" title="Remove this file" aria-label="Remove">${icon("close")}</button>
    </div>`).join("") + "</div>";
  if (docs.some((d) => d.status === "reading") && S.view === "library") paperTimer = setTimeout(loadPapers, 4000);
}

async function uploadPapers(files) {
  const folder = $("#paperFolder").value.trim();
  for (const f of files) {
    toast(`Uploading ${f.name}…`);
    try {
      const res = await fetch("api/papers", { method: "POST", body: f, credentials: "same-origin",
        headers: { "X-Requested-With": "legal-advisor", "X-File-Name": encodeURIComponent(f.name), "X-Folder": encodeURIComponent(folder) } });
      const d = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof d.detail === "string" ? d.detail : `Error ${res.status}`);
      toast(d.duplicate ? `${f.name} is already there (D${d.id}).` : `${f.name} uploaded: it is being read now.`);
    } catch (err) {
      toast(`${f.name}: ${err.message}`, 6000);
    }
  }
  loadLibrary();
}

async function showFolder(folder) {
  S.libFolder = folder;
  const holder = $("#libFolders");
  let files;
  try {
    files = (await api(`api/library/files?folder=${encodeURIComponent(folder)}`)).files;
  } catch (err) {
    return toast(err.message);
  }
  holder.innerHTML = `
    <div class="toolbar"><button class="btn" data-act="folders">${icon("left")} All folders</button><b dir="auto">${esc(folder)}</b></div>
    <div class="list">${files.map((f) => f.status === "skipped"
      ? `<div class="item"><div class="t" dir="auto">${esc(f.name)}</div><div class="m">Not read and never shown (${esc(f.note || "skipped")})</div></div>`
      : `<button class="item" data-file="${f.id}"><div class="t" dir="auto">${icon("file")} ${esc(f.name)}</div><div class="m"><span>${f.parts} part${f.parts > 1 ? "s" : ""}</span><span>${esc(f.languages || "")}</span><span class="muted">D${f.id}</span></div></button>`).join("") || '<div class="empty">No files.</div>'}</div>`;
}

async function librarySearch(q) {
  const box = $("#libResults");
  if (!q.trim()) {
    box.innerHTML = "";
    $("#libClear").classList.add("hidden");
    $("#libFolders").classList.remove("hidden");
    return;
  }
  box.innerHTML = '<div class="list"><div class="empty">Searching…</div></div>';
  try {
    const hits = (await api(`api/search?q=${encodeURIComponent(q)}`)).hits;
    $("#libFolders").classList.add("hidden");
    $("#libClear").classList.remove("hidden");
    box.innerHTML = `<div class="group-title">${hits.length} page${hits.length === 1 ? "" : "s"} found</div><div class="list">` + (hits.map((h) => `
      <button class="item" data-ref="${h.ref}">
        <div class="t"><bdi>${esc(h.file.split("/").pop())}</bdi> <span class="muted small">${esc(h.label)}</span></div>
        <div class="s" dir="${dirOf(h.original || h.english)}">${esc(h.original || h.english)}</div>
        ${h.original ? `<div class="s" dir="ltr">${esc(h.english)}</div>` : ""}
        <div class="m"><span dir="auto">${esc(h.file)}</span><span class="badge">${esc(h.language || "")}</span></div>
      </button>`).join("") || '<div class="empty">Nothing found. Try other words or the other language.</div>') + "</div>";
  } catch (err) {
    box.innerHTML = `<div class="list"><div class="empty">${esc(err.message)}</div></div>`;
  }
}

/* ============================== Emails ============================== */
let mailTimer = 0;
async function loadEmails(reset) {
  if (reset) { S.mailOffset = 0; S.mailItems = []; }
  const q = $("#mailQuery").value.trim();
  let data;
  try {
    data = await api(`api/emails?q=${encodeURIComponent(q)}&group=${S.mailGroup}&offset=${S.mailOffset}`);
  } catch (err) {
    $("#mailList").innerHTML = `<div class="list"><div class="empty">${esc(err.message)}</div></div>`;
    return;
  }
  const st = data.status;
  clearTimeout(mailTimer);
  $("#mailSync").disabled = !st.available;
  $("#mailLead").textContent = !st.configured
    ? "Not linked yet. Put EMAIL_API_URL and EMAIL_API_KEY (from the email assistant) in .env, then restart."
    : !st.available ? `Not available: ${st.error}`
    : `${num(st.total)} legal emails from all his mailboxes (${st.first} to ${st.last}). ` +
      `New ones are added by the email assistant${st.last_sync ? `, last at ${when(st.last_sync)}` : ""}.` +
      (st.waiting_pages ? ` ${num(st.waiting_pages)} scanned pages are read when first needed.` : "") +
      (st.error ? ` Problem: ${st.error}` : "");
  S.mailItems = S.mailItems.concat(data.emails);
  const more = data.total != null && S.mailItems.length < data.total;
  $("#mailList").innerHTML = '<div class="list">' + (S.mailItems.map((e) => `
    <button class="item" data-ref="${e.ref}">
      <div class="t" dir="auto">${esc(e.subject || "(no subject)")}</div>
      ${e.summary ? `<div class="s" dir="auto">${esc(e.summary)}</div>` : ""}
      ${e.found ? `<div class="s" dir="auto">… ${esc(e.found)}</div>` : ""}
      ${e.found_in_attachments ? `<div class="s" dir="auto">📎 found in: ${esc(e.found_in_attachments.join(", "))}</div>` : ""}
      <div class="m"><span>E${e.email_id}</span><span>${esc(e.date)}</span><span dir="auto">${esc(e.from)}</span>
        ${(e.groups || []).map((g) => `<span class="badge${g === "court" ? " court" : ""}">${g === "court" ? "Court order" : "Lawyer"}</span>`).join("")}
        ${e.attachments && e.attachments.length ? `<span>📎 ${e.attachments.length}</span>` : ""}</div>
    </button>`).join("") || `<div class="empty">${st.available ? "No legal email matches." : "No emails: the email assistant is not linked."}</div>`) +
    "</div>" + (more ? '<div class="toolbar"><button class="btn" data-act="more-mail">Show more</button></div>' : "");
}

/* ============================== Settings ============================== */
let settingsTimer = 0;
async function loadSettings() {
  const box = $("#settingsBody");
  let s;
  try {
    s = await api("api/settings");
  } catch (err) {
    box.innerHTML = `<p>${esc(err.message)}</p>`;
    return;
  }
  const lib = s.library, mail = s.emails, mean = s.meaning, use = s.usage, set = s.setup;
  const job = mean.job || {};
  const pct = job.total ? Math.round((job.done / job.total) * 100) : 0;
  box.innerHTML = `
    <h2>Settings</h2>
    <p class="lead">What is loaded, what it costs, and who did what.</p>
    <div class="cards">
      <div class="panel"><h3>Legal papers</h3>
        <div class="big-num">${num(lib.files)} <span class="small muted">files</span></div>
        <p>${num(lib.parts)} readable pages, copied ${esc(lib.copied || "never")}.${lib.waiting ? ` ${num(lib.waiting)} pages are still waiting in legal_ingest.py.` : ""}</p>
        <p class="small muted">A newer copy is loaded by the system manager.</p>
      </div>
      <div class="panel"><h3>Meaning search</h3>
        <p>${mean.docs ? `On: ${num(mean.docs)} page pieces and ${num(mean.emails)} email pieces (built ${esc(when(mean.built))}).` : "Off: only keyword search. With it, the AI also finds pages that say the same thing in other words."}</p>
        ${job.running ? `<p>Building… ${num(job.done)} of ${num(job.total)} (${money(job.cost)})</p><div class="progress"><div data-pct="${pct}"></div></div>` : ""}
        ${job.error ? `<p class="warnbox">${esc(job.error)}</p>` : ""}
        <div class="actions"><button class="btn" data-act="meaning-plan" ${set.ai_on && !job.running ? "" : "disabled"}>Check what it costs</button></div>
        <div id="meaningPlan"></div>
      </div>
      <div class="panel"><h3>Legal emails</h3>
        <p>${!mail.configured ? "Not linked: set EMAIL_API_URL and EMAIL_API_KEY in .env."
          : !mail.available ? "Linked, but the email assistant has no archive now."
          : `${num(mail.total)} legal emails in the email assistant's archive (${esc(mail.first)} to ${esc(mail.last)}, ${num(Object.keys(mail.accounts || {}).length)} mailboxes). Scanned pages: ${num(mail.read_by_ai)} read, ${num(mail.waiting_pages)} read when first needed.`}</p>
        ${mail.error ? `<p class="warnbox">${esc(mail.error)}</p>` : ""}
      </div>
      <div class="panel"><h3>AI</h3>
        <p>${set.ai_on ? `${esc(set.model)} from OpenAI, thinking set to ${esc(set.reasoning)}. Web search for laws is ${set.web_search ? "on" : "off"}.` : "Off: OPENAI_API_KEY is not set."}</p>
        <p>Spent ${money(use.today.cost)} today, ${money(use.month.cost)} this month and ${money(use.all.cost)} in all (${num(use.all.requests)} requests).</p>
      </div>
      <div class="panel"><h3>Login</h3>
        <p>Signed in as <b>${esc(S.me.user)}</b>. This device stays logged in for ${set.login_days} days.</p>
        <p class="small muted">To log out every device: change APP_PASSWORD (or SECRET_KEY) in .env / Render and restart.${set.secret_key ? "" : " SECRET_KEY is not set yet: run python app.py new-secret."}</p>
        <div class="actions"><button class="btn" data-act="logout">${icon("logout")} Log out on this device</button></div>
      </div>
    </div>
    <div class="group-title">Activity</div>
    <div class="list"><table class="log">${s.activity.map((a) => `<tr><td>${esc(when(a.at))}</td><td><b>${esc(a.what)}</b></td><td dir="auto">${esc(a.detail)}</td><td class="muted">${esc(a.ip || "")}</td></tr>`).join("") || '<tr><td>Nothing yet.</td></tr>'}</table></div>`;
  const bar = box.querySelector(".progress div[data-pct]");
  if (bar) bar.style.width = bar.dataset.pct + "%";
  clearTimeout(settingsTimer);
  if (job.running) settingsTimer = setTimeout(() => S.view === "settings" && loadSettings(), 2500);
}

async function meaningPlan() {
  const box = $("#meaningPlan");
  box.innerHTML = '<p class="small muted">Counting…</p>';
  try {
    const p = await api("api/meaning/plan");
    if (!p.todo) {
      box.innerHTML = `<p class="small">Up to date: ${num(p.have)} pieces. Nothing to send.</p>`;
      return;
    }
    box.innerHTML = `<p class="small">${num(p.todo)} pieces to make (about ${num(p.tokens)} tokens) = about <b>${money(p.cost)}</b>.
      This sends the English text of the papers and emails to OpenAI once.</p>
      <div class="actions"><button class="btn primary" data-act="meaning-build">Build now</button></div>`;
  } catch (err) {
    box.innerHTML = `<p class="warnbox">${esc(err.message)}</p>`;
  }
}

/* ============================== events ============================== */
function bind() {
  window.addEventListener("hashchange", route);
  $("#newChat").addEventListener("click", newChat);
  $("#menuBtn").addEventListener("click", () => $("#side").classList.toggle("open"));
  $("#sideHide").addEventListener("click", () => setSide(true));
  $("#sideShow").addEventListener("click", () => setSide(false));
  $("#scrim").addEventListener("click", () => { closeDrawer(); $("#side").classList.remove("open"); });
  $("#send").addEventListener("click", () => ask());
  $("#stop").addEventListener("click", () => S.ctrl && S.ctrl.abort());
  $("#webToggle").addEventListener("click", () => {
    S.web = !S.web;
    try { localStorage.setItem("legal-web", S.web ? "1" : "0"); } catch (_) { /* private mode */ }
    renderWeb();
  });
  const box = $("#question");
  box.addEventListener("input", () => { autosize(); box.dir = dirOf(box.value) === "rtl" ? "rtl" : "auto"; });
  box.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(); }
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });

  // attaching files: the 📎 button, or drop them on the question box
  $("#attachBtn").addEventListener("click", () => $("#fileInput").click());
  $("#fileInput").addEventListener("change", (e) => { addFiles(e.target.files); e.target.value = ""; });
  $("#attachList").addEventListener("click", (e) => {
    const x = e.target.closest("button.x");
    if (x) removePending(+x.dataset.key);
  });
  const drop = $("#composerBox");
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("drag"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("drag"));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    drop.classList.remove("drag");
    if (e.dataTransfer && e.dataTransfer.files.length) addFiles(e.dataTransfer.files);
  });

  $("#chatList").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-act]");
    if (!btn) return;
    const id = +btn.closest(".chat-item").dataset.id;
    const chat = S.chats.find((c) => c.id === id);
    if (btn.dataset.act === "open") openChat(id);
    if (btn.dataset.act === "rename") {
      const title = prompt("New name for this chat:", chat ? chat.title : "");
      if (title && title.trim()) {
        await api(`api/chats/${id}`, { method: "PATCH", json: { title: title.trim() } }).catch((err) => toast(err.message));
        loadChats();
      }
    }
    if (btn.dataset.act === "delete") {
      if (!confirm(`Delete the chat "${chat ? chat.title : id}"? This cannot be undone.`)) return;
      try {
        await api(`api/chats/${id}`, { method: "DELETE" });
        if (S.chatId === id) newChat();
        else loadChats();
      } catch (err) { toast(err.message); }
    }
  });

  $("#thread").addEventListener("click", (e) => {
    const chip = e.target.closest(".chip[data-q]");
    if (chip) return ask(chip.dataset.q);
    const ref = e.target.closest("[data-ref]");
    if (ref && ref.tagName === "BUTTON") return openRef(ref.dataset.ref);
    const copy = e.target.closest("[data-act=copy]");
    if (copy) {
      const m = S.messages[+copy.dataset.index];
      navigator.clipboard.writeText(plainCopy(m)).then(() => toast("Copied."), () => toast("Could not copy."));
    }
  });

  $("#drawer").addEventListener("click", (e) => {
    const b = e.target.closest("[data-act], [data-mode]");
    if (!b) return;
    if (b.dataset.mode) {
      S.paneMode = b.dataset.mode;
      if (S.curPart) openPart(S.curPart.fileId, S.curPart.no);
      return;
    }
    if (b.dataset.act === "close") closeDrawer();
    if (b.dataset.act === "part" && b.dataset.no) openPart(+b.dataset.file, +b.dataset.no);
    if (b.dataset.act === "ask-file" || b.dataset.act === "ask-email") askAbout(b.dataset.ref, b.dataset.name);
    if (b.dataset.act === "read-att") readAttachment(b);
  });

  $("#libSearchForm").addEventListener("submit", (e) => { e.preventDefault(); librarySearch($("#libQuery").value); });
  $("#libClear").addEventListener("click", () => { $("#libQuery").value = ""; librarySearch(""); });
  $("#paperFile").addEventListener("change", () => {
    const files = [...$("#paperFile").files];
    $("#paperFile").value = "";
    if (files.length) uploadPapers(files);
  });
  $("#view-library").addEventListener("click", async (e) => {
    const keep = e.target.closest("[data-keep-paper]");
    if (keep) {
      try { await api(`api/papers/${keep.dataset.keepPaper}/keep`, { method: "POST" }); toast("Kept: the AI uses it now."); }
      catch (err) { toast(err.message); }
      return loadPapers();
    }
    const del = e.target.closest("[data-del-paper]");
    if (del) {
      if (!confirm(`Remove "${del.dataset.name}" from the papers? Its text and the file are deleted.`)) return;
      try { await api(`api/papers/${del.dataset.delPaper}`, { method: "DELETE" }); toast("Removed."); }
      catch (err) { toast(err.message); }
      return loadLibrary();
    }
    const folder = e.target.closest("[data-folder]");
    if (folder) return showFolder(folder.dataset.folder);
    if (e.target.closest("[data-act=folders]")) { S.libFolder = null; return loadLibrary(); }
    const file = e.target.closest("[data-file]");
    if (file) return openFile(+file.dataset.file);
    const ref = e.target.closest("[data-ref]");
    if (ref) openRef(ref.dataset.ref);
  });

  $("#mailGroup").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-group]");
    if (!b) return;
    S.mailGroup = b.dataset.group;
    document.querySelectorAll("#mailGroup button").forEach((x) => x.classList.toggle("on", x === b));
    loadEmails(true);
  });
  $("#mailForm").addEventListener("submit", (e) => { e.preventDefault(); loadEmails(true); });
  $("#mailSync").addEventListener("click", async () => {
    $("#mailSync").disabled = true;
    try {
      await api("api/emails/sync", { method: "POST" });
      toast("Newest legal emails added.");
      loadEmails(true);
    } catch (err) { toast(err.message); $("#mailSync").disabled = false; }
  });
  $("#view-emails").addEventListener("click", (e) => {
    if (e.target.closest("[data-act=more-mail]")) { S.mailOffset = S.mailItems.length; return loadEmails(false); }
    const ref = e.target.closest("[data-ref]");
    if (ref) openRef(ref.dataset.ref);
  });

  $("#settingsBody").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    if (b.dataset.act === "logout") {
      await api("api/logout", { method: "POST" }).catch(() => {});
      location.href = "login";
    }
    if (b.dataset.act === "meaning-plan") meaningPlan();
    if (b.dataset.act === "meaning-build") {
      if (!confirm("This sends the English text of his papers and legal emails to OpenAI to build the meaning search. Has Dr. Aziz agreed?")) return;
      try {
        await api("api/meaning/build", { method: "POST" });
        toast("Building the meaning search…");
        loadSettings();
      } catch (err) { toast(err.message); }
    }
  });
}

boot();
