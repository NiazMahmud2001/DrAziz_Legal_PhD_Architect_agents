"use strict";
/* PhD Advisor - the page. Plain JavaScript, no outside libraries (everything stays on this server). */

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
  tree: '<path d="M12 3v5M12 8H6v5M12 8h6v5M6 13v3M18 13v3"/><circle cx="12" cy="3.5" r="1.5"/><rect x="3.5" y="16" width="5" height="4" rx="1"/><rect x="15.5" y="16" width="5" height="4" rx="1"/>',
  lecture: '<path d="M3 5h18v11H3z"/><path d="M8 20h8M12 16v4"/><path d="M7 9h6M7 12h9"/>',
  book: '<path d="M4 4.5A2.5 2.5 0 0 1 6.5 2H20v17H6.5A2.5 2.5 0 0 0 4 21.5z"/><path d="M4 21.5V4.5M8 7h8"/>',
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
  const o = { method: opts.method || "GET", headers: { "X-Requested-With": "phd-advisor" }, credentials: "same-origin" };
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
const CITE = /\[((?:\s*[DA]\d+(?:\.\d+)?\s*[,;]?)+)\]/g;
const REF = /[DA]\d+(?:\.\d+)?/g;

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
    if (s.kind === "file") {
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
  paneMode: "both", libFolder: null };

/* Examples on the first screen. mode research = 🔬 Research; attach = the text goes in the box and the file
   picker opens (the question is about a file he attaches). */
const EXAMPLES = [
  ["Lectures and courses", [
    { q: "Plan a 45-minute lecture for the diplomatic academy on defending a country's reputation in a crisis, with slides and speaker notes" },
    { q: "Design a 6-week course on marketing a country's economy to investors (nation branding): a syllabus, then each week" },
    { q: "Prepare a one-hour lecture on humanising politics (Ansana), with slides and speaker notes" },
  ]],
  ["Research", [
    { q: "How do Gulf states answer international human-rights reports? Compare cases and link them to my PhD", mode: "research" },
    { q: "What do my PhD files and books say about soft power, and what does recent research add?", mode: "research" },
  ]],
  ["Books, files and his PhD", [
    { q: "Compare my newspaper article on leadership in anxious times with my PhD notes on leadership theories and my book on employees, in a table with sources" },
    { q: "Which of my books help most with defending a country's reputation? Use the book cards, with pages to cite" },
    { q: "Check the attached summary against my PhD frame: where does it mix defending and marketing, and what does it leave out?", attach: true },
    { q: "Make a knowledge card of the attached text, as in my guide", attach: true },
    { q: "Propose my themes from all my papers, articles and posts" },
  ]],
  ["Writing in his voice", [
    { q: "Draft an \"I Write to Breathe\" post about humanising the economy, in Arabic with an English translation" },
    { q: "Find today's trending topic in the Gulf that fits me and draft an X post in Arabic and English" },
  ]],
];

function setupStatic() {
  const labels = { ask: ["ask", "Ask"], library: ["library", "Library"], themes: ["tree", "Themes"],
    lectures: ["lecture", "Work"], settings: ["gear", "Settings"] };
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
  $("#attachBtn").innerHTML = icon("clip");
}

/* The chats panel: slid away (more room for the answer) or shown. Remembered on this device. */
function setSide(closed, save = true) {
  document.body.classList.toggle("side-closed", !!closed);
  if (save) { try { localStorage.setItem("phd-side", closed ? "closed" : "open"); } catch (_) { /* private mode */ } }
}

function renderResearch() {
  const b = $("#researchToggle");
  b.classList.toggle("on", !!S.research);
  b.textContent = `🔬 Research: ${S.research ? "on" : "off"}`;
}

function renderWeb() {
  const b = $("#webToggle");
  b.classList.toggle("on", S.web);
  b.innerHTML = `${icon("globe")} Web: ${S.web ? "on" : "off"}`;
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
  try { const saved = localStorage.getItem("phd-web"); if (saved !== null) S.web = saved === "1"; } catch (_) { /* private mode */ }
  renderWeb();
  renderResearch();
  try { setSide(localStorage.getItem("phd-side") === "closed", false); } catch (_) { /* private mode */ }
  $("#ownerLine").textContent = `for ${S.me.owner}`;
  if (S.me.hub) { $("#hubLink").href = S.me.hub + "/"; $("#hubLink").classList.remove("hidden"); }
  await loadChats();
  bind();
  route();
}

function route() {
  const view = (location.hash || "#ask").slice(1).split("/")[0];
  S.view = ["ask", "library", "themes", "lectures", "settings"].includes(view) ? view : "ask";
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("hidden", v.id !== "view-" + S.view));
  document.querySelectorAll("#tabs a").forEach((a) => a.classList.toggle("on", a.dataset.view === S.view));
  $("#menuBtn").classList.toggle("hidden", S.view !== "ask");
  $("#sideShow").classList.toggle("hidden", S.view !== "ask");
  $("#side").classList.remove("open");
  if (S.view === "ask") renderThread();
  if (S.view === "library") loadLibrary();
  if (S.view === "settings") loadSettings();
  if (S.view === "themes") loadThemes();
  if (S.view === "lectures") loadLectures();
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
  const stats = `${num(lib.files)} files and ${num(lib.parts)} pages (PhD files, books and uploads).`;
  const warn = !S.me.ai_on ? '<p class="warnbox">AI is off: put OPENAI_API_KEY in .env and restart the app.</p>' : "";
  return `<div class="welcome">
    <svg class="mark" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12 16 6l13 6-13 6z"/><path d="M8 14.5V21c0 2 3.6 4 8 4s8-2 8-4v-6.5M29 12v7"/></svg>
    <h2>What would you like to know?</h2>
    <p>His research partner: answers come from his PhD files and books, and name the page each fact is on.</p>
    ${warn}
    ${EXAMPLES.map(([title, list]) => `<div class="ex-title">${esc(title)}</div><div class="chips">${list.map((x) =>
      `<button class="chip${x.mode ? " research" : ""}" data-q="${esc(x.q)}" data-mode="${x.mode || ""}" data-attach="${x.attach ? 1 : ""}" dir="${dirOf(x.q)}">${x.mode ? "🔬 " : ""}${x.attach ? "📎 " : ""}${esc(x.q)}</button>`).join("")}</div>`).join("")}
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
  const note = a.status === "ignored" ? `Set aside: ${a.reason || "not research material"}`
    : a.status === "used" ? `Used${a.reason ? ": " + a.reason : ""}` : "Sent with the question";
  return `<a class="file-chip${state}" href="api/uploads/${a.id}" target="_blank" rel="noopener" title="${esc(note)}">
    ${icon(a.kind === "image" ? "image" : "clip")}<span class="nm"><bdi>${esc(a.name)}</bdi></span>
    ${a.status === "ignored" ? `<span class="why">set aside</span>` : ""}</a>`;
}

function userHtml(m, index) {
  const files = (m.attachments || []).length ? `<div class="att-chips">${m.attachments.map(fileChip).join("")}</div>` : "";
  const ignored = (m.attachments || []).filter((a) => a.status === "ignored");
  const why = ignored.length ? `<div class="att-note">${ignored.map((a) =>
    `<div><bdi>${esc(a.name)}</bdi>: ${esc(a.reason || "not research material")}. Not used.</div>`).join("")}</div>` : "";
  return `<div class="msg user" data-index="${index}"><div class="user-wrap"><div class="bubble" dir="${dirOf(m.content)}">${esc(m.content)}</div>${files}${why}</div></div>`;
}

/* ---------- files waiting to go with the next question ---------- */
const ACCEPT = /\.(pdf|docx|pptx|xlsx|xlsm|png|jpe?g|webp|gif|txt|md|csv|eml)$/i;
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
    if (!ACCEPT.test(file.name)) p.error = "This file type cannot be read: PDF, Word (.docx), PowerPoint (.pptx), Excel (.xlsx), pictures or text only.";
    else if (file.size > 20 * 1024 * 1024) p.error = "Too big: the most is 20 MB.";
    else uploadOne(p, file);
  }
  renderPending();
}

function uploadOne(p, file) {
  const xhr = new XMLHttpRequest();
  p.xhr = xhr;
  xhr.open("POST", "api/uploads");
  xhr.setRequestHeader("X-Requested-With", "phd-advisor");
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

async function ask(text, mode) {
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
      json: { question, chat_id: S.chatId, web: S.web, attachments: ready.map((p) => p.id),
        mode: mode || (S.research ? "research" : "") } });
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

/* ============================== the drawer: one page ============================== */
function openDrawer() {
  $("#drawer").classList.remove("hidden");
  $("#scrim").classList.add("show");
}

function closeDrawer() {
  $("#drawer").classList.add("hidden");
  $("#scrim").classList.remove("show");
}

function openRef(ref) {
  const m = String(ref).match(/^([DA])(\d+)(?:\.(\d+))?$/);
  if (!m) return;
  if (m[1] === "A") window.open(`api/uploads/${m[2]}`, "_blank", "noopener");
  else if (m[3]) openPart(+m[2], +m[3]);
  else openFile(+m[2]);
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
  if (p.url) body += `<p class="small"><a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">${icon("ext")} Where it was published</a></p>`;
  $("#drawerBody").innerHTML = body;
  $("#drawerBody").scrollTop = 0;
  openDrawer();
  relatedFor(p.file_id, p.no);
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
    : "No PhD database yet. Copy it with python app.py copy-db, upload phd.db in Settings, or upload papers below.";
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

/* ---- papers uploaded here: kept and read on this server (text by code, scans by OCR) ---- */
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
  const aside = (d) => d.related === false && !d.kept;  // the AI thinks it is not research material, not kept
  for (const d of docs) {  // say it once, when the reading finds it
    if (aside(d) && !S.warnedPapers.has(d.id)) {
      S.warnedPapers.add(d.id);
      toast(`⚠️ "${d.name}" does not look related to his PhD or research (${d.reason || "unrelated"}). Keep it or remove it.`, 8000);
    }
  }
  const line = (d) => d.status === "reading"
    ? `Reading… ${num(d.read)} of ${num(d.parts || 0)} parts ready`
    : d.status === "error" ? `Problem: ${esc(d.error || d.note || "could not be read")}`
    : `Ready · ${num(d.read)} part${d.read === 1 ? "" : "s"}${d.skipped ? ` · ${d.skipped} not kept (ID)` : ""}` +
      (d.related && d.reason ? ` · ${esc(d.reason)}` : "");
  $("#paperList").innerHTML = `<div class="group-title">Uploaded files</div><div class="list">` + docs.map((d) => `
    <div class="item paper${aside(d) ? " aside" : ""}">
      <button class="open" type="button" ${d.read ? `data-file="${d.id}"` : "disabled"}>
        <div class="t" dir="auto">${icon("file")} ${esc(d.name)}</div>
        <div class="m"><span dir="auto">${esc(d.folder)}</span><span class="${d.status === "error" ? "bad" : ""}">${line(d)}</span><span class="muted">D${d.id}</span></div>
        ${aside(d) ? `<div class="warn-line">⚠️ This does not look related to his PhD or research: <b dir="auto">${esc(d.reason || "unrelated")}</b>. It is set aside: the AI does not use it until you keep it.</div>` : ""}
      </button>
      ${aside(d) ? `<button class="btn" type="button" data-keep-paper="${d.id}">Keep it</button>` : ""}
      <button class="btn ghost icon-only" type="button" data-del-paper="${d.id}" data-name="${esc(d.name)}" title="Remove this file" aria-label="Remove">${icon("close")}</button>
    </div>`).join("") + "</div>";
  const reading = docs.some((d) => d.status === "reading");
  if (S.papersReading && !reading && S.view === "library") { S.papersReading = false; loadLibrary(); return; }
  S.papersReading = reading;  // when the last one is read, the folders (page counts) are loaded again
  if (reading && S.view === "library") paperTimer = setTimeout(loadPapers, 4000);
}

async function uploadPapers(files) {
  const folder = $("#paperFolder").value.trim();
  const collection = $("#paperCollection").value;
  for (const f of files) {
    toast(`Uploading ${f.name}…`);
    try {
      const res = await fetch("api/papers", { method: "POST", body: f, credentials: "same-origin",
        headers: { "X-Requested-With": "phd-advisor", "X-File-Name": encodeURIComponent(f.name), "X-Folder": encodeURIComponent(folder), "X-Collection": encodeURIComponent(collection) } });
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
      : `<button class="item" data-file="${f.id}"><div class="t" dir="auto">${icon("file")} ${esc(f.title || f.name)}${f.title ? ` <span class="muted small">(${esc(f.name)})</span>` : ""}</div><div class="m"><span>${f.parts} part${f.parts > 1 ? "s" : ""}</span><span>${esc(f.languages || "")}</span><span class="muted">D${f.id}</span></div></button>`).join("") || '<div class="empty">No files.</div>'}</div>`;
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
  const lib = s.library, mean = s.meaning, use = s.usage, set = s.setup;
  const job = mean.job || {};
  const pct = job.total ? Math.round((job.done / job.total) * 100) : 0;
  box.innerHTML = `
    <h2>Settings</h2>
    <p class="lead">What is loaded, what it costs, and who did what.</p>
    <div class="cards">
      <div class="panel"><h3>PhD files and books</h3>
        <div class="big-num">${num(lib.files)} <span class="small muted">files</span></div>
        <p>${num(lib.parts)} readable pages; ${num(lib.uploaded || 0)} of the files were uploaded here. phd.db copied ${esc(lib.copied || "never")}.${lib.waiting ? ` ${num(lib.waiting)} pages are still waiting to be read.` : ""}</p>
      </div>
      <div class="panel"><h3>Meaning search</h3>
        <p>${mean.docs ? `On: ${num(mean.docs)} page pieces (built ${esc(when(mean.built))}).` : "Off: only keyword search. With it, the AI also finds pages that say the same thing in other words."}</p>
        ${job.running ? `<p>Building… ${num(job.done)} of ${num(job.total)} (${money(job.cost)})</p><div class="progress"><div data-pct="${pct}"></div></div>` : ""}
        ${job.error ? `<p class="warnbox">${esc(job.error)}</p>` : ""}
        <div class="actions"><button class="btn" data-act="meaning-plan" ${set.ai_on && !job.running ? "" : "disabled"}>Check what it costs</button></div>
        <div id="meaningPlan"></div>
      </div>
      <div class="panel"><h3>AI</h3>
        <p>${set.ai_on ? `${esc(set.model)} from OpenAI, thinking set to ${esc(set.reasoning)}. Web search (public knowledge only) is ${set.web_search ? "on" : "off"}.` : "Off: OPENAI_API_KEY is not set."}</p>
        <p>Spent ${money(use.today.cost)} today, ${money(use.month.cost)} this month and ${money(use.all.cost)} in all (${num(use.all.requests)} requests).</p>
      </div>
      <div class="panel"><h3>Login</h3>
        ${S.me.login === false ? '<p>No login on this app (LOGIN_REQUIRED=false in .env).</p>' : `<p>Signed in as <b>${esc(S.me.user)}</b>. This device stays logged in for ${set.login_days} days.</p>`}
        <p class="small muted">To log out every device: change APP_PASSWORD (or SECRET_KEY) in .env / Render and restart.${set.secret_key ? "" : " SECRET_KEY is not set yet: run python app.py new-secret."}</p>
        ${S.me.login === false ? "" : `<div class="actions"><button class="btn" data-act="logout">${icon("logout")} Log out on this device</button></div>`}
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
      This sends the English text of the papers to OpenAI once.</p>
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
  $("#researchToggle").addEventListener("click", () => {
    S.research = !S.research;
    if (S.research && !S.web) {
      S.web = true;
      renderWeb();
      toast("Research mode: the web is on too (you can turn it off).");
    }
    renderResearch();
  });
  $("#webToggle").addEventListener("click", () => {
    S.web = !S.web;
    try { localStorage.setItem("phd-web", S.web ? "1" : "0"); } catch (_) { /* private mode */ }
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
    if (chip && chip.dataset.attach) {
      const box = $("#question");
      box.value = chip.dataset.q;
      autosize();
      box.focus();
      toast("Attach the file (📎), then press Ask.");
      return $("#fileInput").click();
    }
    if (chip) return ask(chip.dataset.q, chip.dataset.mode);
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
    if (b.dataset.act === "ask-file") askAbout(b.dataset.ref, b.dataset.name);
    if (b.dataset.act === "open-ref") openRef(b.dataset.ref);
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


  bindThemes();
  $("#settingsBody").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-act]");
    if (!b) return;
    if (b.dataset.act === "logout") {
      await api("api/logout", { method: "POST" }).catch(() => {});
      location.href = "login";
    }
    if (b.dataset.act === "meaning-plan") meaningPlan();
    if (b.dataset.act === "meaning-build") {
      if (!confirm("This sends the English text of his papers to OpenAI to build the meaning search. Has Dr. Aziz agreed?")) return;
      try {
        await api("api/meaning/build", { method: "POST" });
        toast("Building the meaning search…");
        loadSettings();
      } catch (err) { toast(err.message); }
    }
  });
}

/* ============================== Themes (built with him in the chat) ============================== */
const JOB_INFO = {
  map: ["1. The map", "A short summary of every page, article and post, so the AI can see everything before it proposes themes."],
  tag: ["2. Tag the pages", "Every page gets the themes of the current version it belongs to (after each new version)."],
  links: ["3. Link articles to the PhD", "Each of his articles and posts is linked to the PhD and book pages closest to it."],
  voice: ["4. His voice", "A profile of how he writes, from his own articles and posts, for drafts in his voice."],
  cards: ["5. Book cards", "For every book: its real name (title, author, year) and reference, a summary of about a quarter of the book, what in it matches him and his PhD (to know by heart), key points with the pages to cite, and the knowledge card of his guide. Only books without a card (or whose text changed). They appear on the Work page, and the AI uses them."],
};
let themesTimer = 0;

function themeTree(nodes, depth = 0) {
  if (!nodes || !nodes.length) return "";
  return `<ul class="tree${depth ? "" : " top"}">` + nodes.map((n) => `<li>
    <button class="tnode" type="button" data-theme="${esc(n.id)}" data-name="${esc(n.name)}">
      <span class="tid">${esc(n.id)}</span> <b>${esc(n.name)}</b>${n.name_ar ? ` <span class="ar" dir="rtl">${esc(n.name_ar)}</span>` : ""}
      <span class="count">${num(n.parts)} pages</span></button>
    ${n.about ? `<div class="about" dir="auto">${esc(n.about)}</div>` : ""}
    ${themeTree(n.children, depth + 1)}</li>`).join("") + "</ul>";
}

async function loadThemes() {
  const box = $("#themesBody");
  let d;
  try {
    d = await api("api/themes");
  } catch (err) {
    box.innerHTML = `<p class="warnbox">${esc(err.message)}</p>`;
    return;
  }
  const jobs = d.jobs || {};
  const running = Object.values(jobs).some((j) => j.running);
  const jobCard = (k) => {
    const j = jobs[k] || {};
    const [title, what] = JOB_INFO[k];
    const state = j.running ? `<p><b>Running…</b> ${num(j.done)} of ${num(j.total)} (${money(j.cost)})</p>`
      : j.error ? `<p class="warnbox">${esc(j.error)}</p>`
      : j.finished ? `<p class="small muted">Last done ${esc(when(j.finished))}: ${num(j.done)} of ${num(j.total)}, ${money(j.cost)}${j.note ? " · " + esc(j.note) : ""}</p>` : "";
    return `<div class="panel"><h3>${title}</h3><p class="small">${what}</p>${state}
      <div class="actions"><button class="btn" data-job-plan="${k}" ${j.running ? "disabled" : ""}>Check what it costs</button></div>
      <div id="jobPlan-${k}"></div></div>`;
  };
  box.innerHTML = `
    <h2>His themes</h2>
    <p class="lead">The themes come from his own papers and writing. Ask the AI in the chat to propose them, then change them in plain words ("merge 1 and 2", "make Africa its own theme"). Every change is kept as a version.</p>
    <div class="actions">
      <button class="btn primary" data-act="ask-themes">${icon("ask")} Ask the AI to propose his themes</button>
      <button class="btn" data-act="ask-lecture">${icon("ask")} Plan a lecture</button>
      <button class="btn" data-act="ask-draft">${icon("ask")} Draft an X post in his voice</button>
    </div>
    <div class="group-title">Version ${d.version} · ${esc(when(d.created))}${d.note ? " · " + esc(d.note) : ""} · ${num(d.tagged_parts)} of ${num(d.map_parts)} mapped pages tagged</div>
    <div class="list tree-box">${themeTree(d.tree)}</div>
    <div id="themePages"></div>
    <div class="group-title">Getting ready (each costs a little; it shows the cost first)</div>
    <div class="cards">${["map", "tag", "links", "voice", "cards"].map(jobCard).join("")}</div>
    <div class="group-title">His own guide (written by him)</div>
    <div class="panel" id="guideBox"><p class="small muted">Loading…</p></div>
    <details class="group" id="voiceBox"><summary class="group-title">His voice (AI-made style profile, from his texts)</summary><div id="voiceText" class="small muted">Loading…</div></details>
    <div class="group-title">Versions</div>
    <div class="list"><table class="log">${d.versions.map((v) => `<tr><td>v${v.id}</td><td>${esc(when(v.created))}</td><td dir="auto">${esc(v.note || "")}</td><td class="muted small">${esc(v.made_by || "")}${v.tagged ? " · tagged" : ""}</td><td>${v.id === d.version ? '<span class="badge">current</span>' : `<button class="btn" data-restore="${v.id}">Bring back</button>`}</td></tr>`).join("")}</table></div>`;
  clearTimeout(themesTimer);
  if (running) themesTimer = setTimeout(() => S.view === "themes" && loadThemes(), 3000);
  api("api/voice").then((v) => {
    const t = $("#voiceText");
    if (t) t.innerHTML = v.profile ? `<div class="md">${md(v.profile)}</div><p class="small muted">Made ${esc(when(v.made))}.</p>` : "Not made yet (step 4).";
  }).catch(() => {});
  loadGuide();
}

async function loadGuide() {
  const box = $("#guideBox");
  if (!box) return;
  let g;
  try {
    g = await api("api/guide");
  } catch (err) {
    box.innerHTML = `<p class="warnbox">${esc(err.message)}</p>`;
    return;
  }
  const cur = g.guide;
  const vers = (g.versions || []).filter((v) => v.words);
  box.innerHTML = `${cur ? `<p><b dir="auto">${esc(cur.name)}</b> · ${num(cur.words)} words · loaded ${esc(when(cur.created))}</p>
      <p class="small">The AI follows it in every question, and it comes first for drafts in his voice (before the AI-made profile below).</p>
      <details><summary class="small">Show the text</summary><div class="guide-text" dir="auto">${esc(g.text)}</div></details>`
    : `<p class="small">${vers.length ? "Turned off: the AI does not use it now." : "No guide yet."} Upload the guide Dr. Aziz wrote himself (PDF, Word or text). The AI then follows it in every question, and it comes first for his voice.</p>`}
    <div class="actions"><label class="btn">${icon("plus")} Upload ${cur ? "a new version" : "his guide"}<input type="file" id="guideFile" accept=".pdf,.docx,.txt,.md" hidden></label>
      ${cur ? '<button class="btn" type="button" data-guide-off="1">Turn it off</button>' : ""}</div>
    ${vers.length > (cur ? 1 : 0) ? `<details><summary class="small muted">All versions (${vers.length})</summary><table class="log">${vers.map((v) => `<tr><td>v${v.id}</td><td>${esc(when(v.created))}</td><td dir="auto">${esc(v.name)}</td><td>${num(v.words)} words</td><td>${cur && v.id === cur.id ? '<span class="badge">in use</span>' : `<button class="btn" type="button" data-guide-use="${v.id}">Use this one</button>`}</td></tr>`).join("")}</table></details>` : ""}`;
}

async function uploadGuide(file) {
  toast(`Reading ${file.name}…`);
  try {
    const res = await fetch("api/guide", { method: "PUT", body: file, credentials: "same-origin",
      headers: { "X-Requested-With": "phd-advisor", "X-File-Name": encodeURIComponent(file.name) } });
    if (res.status === 401) { location.href = "login"; return; }
    const d = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof d.detail === "string" ? d.detail : `Error ${res.status}`);
    toast(`His guide is loaded (${num(d.guide.words)} words). The AI follows it from the next question.`, 6000);
  } catch (err) {
    toast(`${file.name}: ${err.message}`, 7000);
  }
  loadGuide();
}

async function themePages(id, name) {
  const holder = $("#themePages");
  holder.innerHTML = '<p class="small muted">Loading…</p>';
  try {
    const d = await api(`api/themes/${encodeURIComponent(id)}/pages`);
    holder.innerHTML = `<div class="group-title">${esc(id)} ${esc(name)}: ${d.pages.length} pages${d.pages.length >= 80 ? " (first 80)" : ""}</div>
      <div class="list">${d.pages.map((p) => `<button class="item" data-ref="${esc(p.ref)}"><div class="t">${icon("file")} <span dir="auto">${esc(p.file)}</span> <span class="muted small">${esc(p.label || "")}</span></div><div class="s" dir="auto">${esc(p.summary)}</div><div class="m">${esc(p.ref)} · ${esc(p.source)}</div></button>`).join("") || '<div class="empty">No pages tagged with it yet (step 2).</div>'}</div>`;
    holder.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    holder.innerHTML = `<p class="warnbox">${esc(err.message)}</p>`;
  }
}

async function jobPlan(job) {
  const box = $(`#jobPlan-${job}`);
  box.innerHTML = '<p class="small muted">Counting…</p>';
  try {
    const p = await api(`api/jobs/${job}/plan`);
    if (!p.todo) {
      const warn = /first|yet/i.test(p.note || "");
      box.innerHTML = `<p class="small">${warn ? esc(p.note) : "Up to date: nothing to do."}</p>`;
      return;
    }
    box.innerHTML = `<p class="small">${num(p.todo)} to do, about <b>${money(p.cost)}</b>.${p.note ? " " + esc(p.note) : ""}</p>
      <div class="actions"><button class="btn primary" data-job-start="${job}">Start</button></div>`;
  } catch (err) {
    box.innerHTML = `<p class="warnbox">${esc(err.message)}</p>`;
  }
}

function askWith(text, send = true) {
  location.hash = "#ask";
  newChat();
  setTimeout(() => {
    if (send) return ask(text);
    const box = $("#question");
    box.value = text;
    autosize();
    box.focus();
  }, 50);
}

/* ============================== His work (lectures, courses, research ...) + book cards ============================== */
const WORK_KINDS = { lecture: "Lecture", course: "Course", research: "Research brief", review: "Review", article: "Article draft",
  posts: "Posts", speech: "Speech", knowledge_card: "Knowledge card", summary: "Summary", other: "Work" };
const WORK_ASKS = {
  "ask-lecture": "Plan a 45-minute lecture for the diplomatic academy on one of my themes, with slides and speaker notes. Ask me which theme and audience first if you need to.",
  "ask-course": "Design a course on protecting a country's reputation (defending and marketing): a syllabus first, then each session with goals, readings, an activity and an assessment.",
  "ask-research": "",
  "ask-review": "Review the attached material against my PhD frame (defending vs marketing; economy, security, society / social media, politics; inside / outside) and my papers: what is right, what is missing, what is wrong.",
};

async function loadLectures(openId) {
  const box = $("#lecturesBody");
  let d, b = { books: [] };
  try {
    d = await api("api/lectures");
  } catch (err) {
    box.innerHTML = `<p class="warnbox">${esc(err.message)}</p>`;
    return;
  }
  try { b = await api("api/bookcards"); } catch (_) { /* no books yet */ }
  const made = b.books.filter((x) => x.card === "made").length;
  box.innerHTML = `<h2>His work</h2>
    <p class="lead">Lectures (with slides), courses, research briefs, reviews, drafts and knowledge cards made with the AI, kept here when he is happy with them. Download them as Word, PowerPoint or Markdown. Each is a draft for him to make his own.</p>
    <div class="actions">
      <button class="btn primary" data-act="ask-lecture">${icon("ask")} Plan a lecture with slides</button>
      <button class="btn" data-act="ask-course">${icon("ask")} Design a course</button>
      <button class="btn" data-act="ask-research">${icon("ask")} 🔬 Research a question</button>
      <button class="btn" data-act="ask-review">${icon("ask")} Review a file</button>
    </div>
    <div class="list">${d.lectures.map((l) => `<button class="item" data-lecture="${l.id}"><div class="t">${icon("file")} <span class="kind-tag">${esc(WORK_KINDS[l.kind] || "Lecture")}</span> <span dir="auto">${esc(l.title)}</span></div><div class="m">${esc([l.audience, l.minutes ? l.minutes + " min" : "", l.language, l.has_slides ? "slides" : "", when(l.updated)].filter(Boolean).join(" · "))}</div></button>`).join("") || '<div class="empty">None yet. Ask the AI for a lecture, a course or a research brief, then say "save it".</div>'}</div>
    ${b.books.length ? `<div class="group-title">Book cards · ${made} of ${b.books.length} books have one</div>
    <p class="small muted">Themes page → 5. Book cards makes the missing ones (the cost is shown first).</p>
    <div class="list">${b.books.map((x) => x.card === "made"
      ? `<button class="item" data-bookcard="${x.file_id}"><div class="t">${icon("book")} <span dir="auto">${esc(x.title || x.file)}</span></div><div class="m"><span dir="auto">${esc([x.authors, x.year].filter(Boolean).join(", "))}</span><span class="muted">${esc(x.file)} · D${x.file_id}</span></div></button>`
      : `<div class="item"><div class="t">${icon("book")} <span dir="auto">${esc(x.title || x.file)}</span></div><div class="m"><span class="muted">${esc(x.card)} · D${x.file_id}</span></div></div>`).join("")}</div>` : ""}
    <div id="lectureView"></div>`;
  if (openId) showLecture(openId);
}

async function showBookCard(id) {
  const holder = $("#lectureView");
  try {
    const c = await api(`api/bookcards/${id}`);
    holder.innerHTML = `<div class="panel lecture">
      <div class="actions"><a class="btn" href="api/bookcards/${id}/download?fmt=docx">${icon("download")} Word</a>
        <a class="btn" href="api/bookcards/${id}/download">${icon("download")} Markdown</a>
        <button class="btn" data-act="ask-about-book" data-title="${esc(c.title)}">${icon("ask")} Ask about this book</button></div>
      <p class="small muted" dir="auto">${esc(c.reference || "")}</p>
      <div class="md" dir="auto">${md(c.card || "")}</div></div>`;
    holder.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    toast(err.message);
  }
}

/* The slides of a work (title, bullets, speaker notes), under its text. */
function slidesHtml(raw) {
  let list = [];
  try { list = JSON.parse(raw || "[]"); } catch (_) { return ""; }
  if (!Array.isArray(list) || !list.length) return "";
  return `<div class="group-title">Slides (${list.length})</div><div class="slides">${list.map((s, i) => `
    <div class="slide" dir="auto"><b>${i + 1}. ${esc(s.title || "")}</b>
      ${(s.bullets || []).length ? `<ul>${s.bullets.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>` : ""}
      ${s.notes ? `<p class="small muted">Speaker notes: ${esc(s.notes)}</p>` : ""}</div>`).join("")}</div>`;
}

async function showLecture(id) {
  const holder = $("#lectureView");
  try {
    const l = await api(`api/lectures/${id}`);
    const deck = l.slides || ["lecture", "course", "speech"].includes(l.kind || "lecture");
    holder.innerHTML = `<div class="panel lecture">
      <div class="actions"><a class="btn" href="api/lectures/${l.id}/download?fmt=docx">${icon("download")} Word</a>
        ${deck ? `<a class="btn" href="api/lectures/${l.id}/download?fmt=pptx">${icon("download")} PowerPoint</a>` : ""}
        <a class="btn" href="api/lectures/${l.id}/download">${icon("download")} Markdown</a>
        <button class="btn" data-act="ask-about-lecture" data-title="${esc(l.title)}" data-id="${l.id}">${icon("ask")} Work on it with the AI</button>
        <button class="btn danger" data-del-lecture="${l.id}">${icon("trash")} Delete</button></div>
      <h3 dir="auto">${esc(l.title)}</h3>
      <p class="small muted">${esc([WORK_KINDS[l.kind] || "Lecture", l.audience, l.minutes ? l.minutes + " minutes" : "", l.language].filter(Boolean).join(" · "))}</p>
      <div class="md" dir="auto">${md(l.outline || "")}</div>${slidesHtml(l.slides)}</div>`;
    holder.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    toast(err.message);
  }
}

async function relatedFor(fileId, no) {
  if (fileId < 300001) return;  // only his articles and posts
  try {
    const r = await api(`api/related/D${fileId}.${no}`);
    if (!r.related || !r.related.length) return;
    const html = `<div class="pane-title">Close to his PhD</div><div class="list">${r.related.map((x) => `<button class="item" data-act="open-ref" data-ref="${esc(x.ref)}"><div class="t">${icon("file")} <span dir="auto">${esc(x.file)}</span> <span class="muted small">${esc(x.label || "")}</span></div><div class="s" dir="auto">${esc(x.summary)}</div></button>`).join("")}</div>`;
    if (S.curPart && S.curPart.fileId === fileId) $("#drawerBody").insertAdjacentHTML("beforeend", html);
  } catch (_) { /* no links yet */ }
}

function bindThemes() {
  $("#view-themes").addEventListener("click", async (e) => {
    const t = e.target.closest("[data-theme]");
    if (t) return themePages(t.dataset.theme, t.dataset.name);
    const plan = e.target.closest("[data-job-plan]");
    if (plan) return jobPlan(plan.dataset.jobPlan);
    const go = e.target.closest("[data-job-start]");
    if (go) {
      const job = go.dataset.jobStart;
      if (!confirm(`Start "${JOB_INFO[job][0]}"? It sends text of his papers to OpenAI (GPT-6 Luna) and costs the amount shown. Has Dr. Aziz agreed?`)) return;
      try { await api(`api/jobs/${job}/start`, { method: "POST" }); toast("Started."); }
      catch (err) { toast(err.message); }
      return loadThemes();
    }
    const gUse = e.target.closest("[data-guide-use]");
    if (gUse) {
      try { await api(`api/guide/use/${gUse.dataset.guideUse}`, { method: "POST" }); toast("That version is in use now."); }
      catch (err) { toast(err.message); }
      return loadGuide();
    }
    if (e.target.closest("[data-guide-off]")) {
      try { await api("api/guide/off", { method: "POST" }); toast("His guide is off. Any version can be used again."); }
      catch (err) { toast(err.message); }
      return loadGuide();
    }
    const back = e.target.closest("[data-restore]");
    if (back) {
      if (!confirm(`Bring back version ${back.dataset.restore}? The current one stays in the list.`)) return;
      try { await api(`api/themes/restore/${back.dataset.restore}`, { method: "POST" }); toast("Brought back."); }
      catch (err) { toast(err.message); }
      return loadThemes();
    }
    const ref = e.target.closest("[data-ref]");
    if (ref) return openRef(ref.dataset.ref);
    const act = e.target.closest("[data-act]");
    if (!act) return;
    if (act.dataset.act === "ask-themes") askWith("Read the map of all my papers and writing (PhD files, books, articles, X posts, Instagram) and propose my themes: a tree of 5-12 themes with an Arabic name, one line each, how many pages and 2-3 examples. Keep my two aims (defending a country's reputation, nation branding) and Ansana central.");
    if (act.dataset.act === "ask-lecture") askWith("Plan a 45-minute lecture for the diplomatic academy on one of my themes. Ask me which theme and audience first if you need to.");
    if (act.dataset.act === "ask-draft") askWith("Draft an X post in my voice (Arabic) on a topic from my themes. Read my voice first. Mark it as a draft.");
  });
  $("#view-themes").addEventListener("change", (e) => {
    if (e.target.id === "guideFile" && e.target.files.length) uploadGuide(e.target.files[0]);
  });
  $("#view-lectures").addEventListener("click", async (e) => {
    const l = e.target.closest("[data-lecture]");
    if (l) return showLecture(+l.dataset.lecture);
    const bc = e.target.closest("[data-bookcard]");
    if (bc) return showBookCard(+bc.dataset.bookcard);
    const del = e.target.closest("[data-del-lecture]");
    if (del) {
      if (!confirm("Delete this lecture outline?")) return;
      try { await api(`api/lectures/${del.dataset.delLecture}`, { method: "DELETE" }); toast("Deleted."); }
      catch (err) { toast(err.message); }
      return loadLectures();
    }
    const ref = e.target.closest("[data-ref]");
    if (ref) return openRef(ref.dataset.ref);
    const act = e.target.closest("[data-act]");
    if (!act) return;
    const a = act.dataset.act;
    if (a === "ask-lecture" || a === "ask-course") askWith(WORK_ASKS[a]);
    if (a === "ask-research") { S.research = true; renderResearch(); askWith("", false); }
    if (a === "ask-review") { askWith(WORK_ASKS[a], false); setTimeout(() => $("#fileInput").click(), 80); }
    if (a === "ask-about-lecture") askWith(`Let's work on my saved work "${act.dataset.title}" (work_id ${act.dataset.id}): `, false);
    if (a === "ask-about-book") askWith(`About the book "${act.dataset.title}": `, false);
  });
}

boot();
