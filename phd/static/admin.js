"use strict";
/* PhD Advisor - system manager page: how much of the disk this agent uses, and what is left. */
(function () {
  const $ = (id) => document.getElementById(id);
  const H = { "Content-Type": "application/json", "X-Requested-With": "phd-advisor" };
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const size = (b) => {
    b = Number(b || 0);
    if (b >= 1073741824) return (b / 1073741824).toFixed(2) + " GB";
    if (b >= 1048576) return (b / 1048576).toFixed(1) + " MB";
    if (b >= 1024) return Math.round(b / 1024) + " KB";
    return b + " B";
  };
  // the width is set from JS after drawing (the page's security rules do not allow style="..." in the HTML)
  const bar = (part, whole, warn) => {
    const p = whole ? Math.min(100, (part / whole) * 100) : 0;
    return `<span class="meter${warn && p > 90 ? " full" : ""}"><i data-pct="${p.toFixed(1)}"></i></span>`;
  };
  const sizeBars = () => document.querySelectorAll(".meter i[data-pct]").forEach((i) => { i.style.width = i.dataset.pct + "%"; });

  async function load() {
    const res = await fetch("api/admin/space", { credentials: "same-origin" });
    if (res.status === 401 || res.status === 503) {
      const d = await res.json().catch(() => ({}));
      $("adminBox").classList.add("hidden");
      $("loginBox").classList.remove("hidden");
      if (res.status === 503) $("error").textContent = d.detail || "";
      return;
    }
    const s = await res.json();
    $("loginBox").classList.add("hidden");
    $("adminBox").classList.remove("hidden");
    $("disk").innerHTML = `
      <div class="big-num">${size(s.disk_free)} <span class="small muted">free of ${size(s.disk_total)}</span></div>
      <p>${bar(s.disk_used, s.disk_total, true)} ${size(s.disk_used)} used on the disk (${Math.round((s.disk_used / s.disk_total) * 100)}%).
        This agent uses <b>${size(s.agent_total)}</b> of it.</p>
      ${s.disk_free < 200 * 1048576 ? '<p class="warnbox">Less than 200 MB left: make the Render disk bigger (Render → the service → Disks).</p>' : ""}
      ${s.papers_reading ? `<p class="small muted">${s.papers_reading} uploaded paper(s) are being read now.</p>` : ""}`;
    $("rows").innerHTML = s.rows.map((r) => `<tr><td>${esc(r.what)}</td><td style="white-space:nowrap">${bar(r.bytes, s.agent_total)} ${size(r.bytes)}</td><td class="muted">${esc(r.detail || "")}</td></tr>`).join("");
    sizeBars();
    $("where").textContent = `Data folder: ${s.data_dir}${s.on_render ? " (the Render disk)" : " (this PC)"} · ${s.library.files} files, ${s.library.parts} readable pages.`;
    loadDbs();
  }

  // ---- the PhD databases: one row each; upload a new part (merged) or replace the whole one ----
  let target = null;
  async function loadDbs() {
    const res = await fetch("api/admin/databases", { credentials: "same-origin" });
    if (!res.ok) return;
    const d = await res.json();
    $("dbRows").innerHTML = d.databases.map((r) => `<tr>
      <td><b>${esc(r.label)}</b><div class="small muted">${esc(r.key)}.db · ids ${esc(r.ids)}</div></td>
      <td>${r.exists ? r.files : "-"}</td><td>${r.exists ? r.parts : "-"}${r.waiting ? ` <span class="small muted">(${r.waiting} waiting)</span>` : ""}</td>
      <td>${r.exists ? size(r.bytes) : "-"}</td><td class="small">${esc(r.changed || "never")}</td>
      <td class="nowrap"><button class="btn" data-key="${esc(r.key)}" data-mode="new" type="button">Upload new part</button>
        <button class="btn" data-key="${esc(r.key)}" data-mode="whole" type="button">Replace whole</button></td></tr>`).join("") +
      `<tr><td><b>Uploaded in the app</b><div class="small muted">papers.db · ids 100,001-199,999</div></td><td>${d.uploaded}</td><td colspan="4" class="small muted">Dr. Aziz's own uploads (Library). They are in the download; never replaced from here.</td></tr>`;
  }
  $("dbRows").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-key]");
    if (!b) return;
    target = { key: b.dataset.key, mode: b.dataset.mode, label: b.closest("tr").querySelector("b").textContent };
    $("dbFile").value = "";
    $("dbFile").click();
  });
  $("dbFile").addEventListener("change", (e) => uploadDb(e.target.files[0]));

  function uploadDb(file) {
    if (!file || !target) return;
    const what = target.mode === "new" ? `Add the new part "${file.name}" to ${target.label}?` :
      `REPLACE the whole ${target.label} database with "${file.name}" (${size(file.size)})?`;
    if (!confirm(what + " Chats and the papers uploaded in the app stay.")) return;
    const prog = $("dbProg"), msg = $("dbMsg");
    prog.classList.remove("hidden");
    msg.textContent = "Uploading…";
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", `api/admin/db/${encodeURIComponent(target.key)}?mode=${target.mode}`);
    xhr.setRequestHeader("X-Requested-With", "phd-advisor");
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.onprogress = (ev) => {
      if (!ev.lengthComputable) return;
      prog.firstElementChild.style.width = Math.round((ev.loaded / ev.total) * 100) + "%";
      if (ev.loaded === ev.total) msg.textContent = "Checking and adding it…";
    };
    xhr.onload = () => {
      let d = {};
      try { d = JSON.parse(xhr.responseText); } catch (_) { /* not JSON */ }
      prog.classList.add("hidden");
      if (xhr.status === 200) {
        const c = d.counts;
        msg.textContent = d.mode === "new"
          ? `${target.label}: ${c.added} added, ${c.replaced} updated, ${c.removed} taken off. Now ${c.files_now} files.`
          : `${target.label} replaced: ${c.files} files, ${c.parts} readable pages.`;
        load();
      } else msg.textContent = d.detail || `Upload failed (${xhr.status}).`;
    };
    xhr.onerror = () => { prog.classList.add("hidden"); msg.textContent = "Upload failed: the connection broke off."; };
    xhr.send(file);
  }

  $("form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("error").textContent = "";
    $("go").disabled = true;
    try {
      const res = await fetch("api/admin/login", { method: "POST", headers: H, credentials: "same-origin",
        body: JSON.stringify({ username: $("username").value, password: $("password").value }) });
      const d = await res.json().catch(() => ({}));
      if (!res.ok) { $("error").textContent = d.detail || "Could not log in."; return; }
      $("password").value = "";
      load();
    } catch (err) {
      $("error").textContent = "The app could not be reached. Is it running?";
    } finally {
      $("go").disabled = false;
    }
  });
  $("reload").addEventListener("click", load);
  $("logout").addEventListener("click", async () => {
    await fetch("api/admin/logout", { method: "POST", headers: H, credentials: "same-origin" });
    location.reload();
  });
  load();
})();
