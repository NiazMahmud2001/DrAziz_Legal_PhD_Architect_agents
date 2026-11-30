"use strict";
/* Legal Advisor - system manager page: upload a newer legal.db, and how much of the disk this agent uses. */
(function () {
  const $ = (id) => document.getElementById(id);
  const H = { "Content-Type": "application/json", "X-Requested-With": "legal-advisor" };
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
    const lib = s.library || {};
    $("dbInfo").textContent = lib.files
      ? `Now: ${lib.files} files, ${lib.parts} readable pages${lib.waiting ? `, ${lib.waiting} still waiting in legal_ingest.py` : ""}. Loaded ${lib.copied || "?"}.`
      : "No legal.db here yet: upload it below.";
    $("disk").innerHTML = `
      <div class="big-num">${size(s.disk_free)} <span class="small muted">free of ${size(s.disk_total)}</span></div>
      <p>${bar(s.disk_used, s.disk_total, true)} ${size(s.disk_used)} used on the disk (${Math.round((s.disk_used / s.disk_total) * 100)}%).
        This agent uses <b>${size(s.agent_total)}</b> of it.</p>
      ${s.disk_free < 200 * 1048576 ? '<p class="warnbox">Less than 200 MB left: make the Render disk bigger (Render → the service → Disks).</p>' : ""}`;
    $("rows").innerHTML = s.rows.map((r) => `<tr><td>${esc(r.what)}</td><td class="nowrap">${bar(r.bytes, s.agent_total)} ${size(r.bytes)}</td><td class="muted">${esc(r.detail || "")}</td></tr>`).join("");
    sizeBars();
    $("where").textContent = `Data folder: ${s.data_dir}${s.on_render ? " (the Render disk)" : " (this PC)"} · biggest upload ${s.max_mb} MB.`;
  }

  function uploadDb(file) {
    if (!file) return;
    if (!confirm(`Replace the legal database with "${file.name}" (${size(file.size)})? Chats, emails and his uploaded papers stay.`)) return;
    const prog = $("dbProg"), msg = $("dbMsg");
    prog.classList.remove("hidden");
    msg.textContent = "Uploading…";
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", "api/admin/legal-db");
    xhr.setRequestHeader("X-Requested-With", "legal-advisor");
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.onprogress = (e) => {
      if (!e.lengthComputable) return;
      prog.firstElementChild.style.width = Math.round((e.loaded / e.total) * 100) + "%";
      if (e.loaded === e.total) msg.textContent = "Checking and loading it…";
    };
    xhr.onload = () => {
      let d = {};
      try { d = JSON.parse(xhr.responseText); } catch (_) { /* not JSON */ }
      prog.classList.add("hidden");
      $("dbFile").value = "";
      if (xhr.status === 200) {
        msg.textContent = `Loaded: ${d.counts.files} files, ${d.counts.parts} readable pages.`;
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
  $("dbFile").addEventListener("change", (e) => uploadDb(e.target.files[0]));
  $("logout").addEventListener("click", async () => {
    await fetch("api/admin/logout", { method: "POST", headers: H, credentials: "same-origin" });
    location.reload();
  });
  load();
})();
