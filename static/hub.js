"use strict";
(function () {
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const ICONS = {
    legal: '<path d="M12 3v18M5 21h14M6 7h12M6 7l-3 7a3 3 0 0 0 6 0zM18 7l-3 7a3 3 0 0 0 6 0z"/>',
    phd: '<path d="M2 9l10-5 10 5-10 5z"/><path d="M6 11v5c0 1.7 2.7 3 6 3s6-1.3 6-3v-5M22 9v6"/>',
    architect: '<path d="M3 21h18M5 21V9l7-5 7 5v12M9 21v-6h6v6M9 11h6"/>',
  };
  const icon = (k) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[k] || ""}</svg>`;

  async function load() {
    const res = await fetch("/api/me", { credentials: "same-origin" });
    if (res.status === 401) { location.replace("/login"); return; }
    const me = await res.json();
    $("title").textContent = `${me.owner} Agents`;
    $("who").textContent = me.owner;
    $("cards").innerHTML = me.agents.map((a) => {
      const inner = `<div class="ic">${icon(a.icon)}</div>
        <h2>${esc(a.name)}</h2><div class="ar" dir="rtl">${esc(a.name_ar)}</div>
        <p>${esc(a.about)}</p>
        <div class="open">${a.ready ? "Open →" : "Coming soon"}</div>`;
      // outside websites on the card (Planner 5D on the Architect's): each opens in its own window, never in this one
      const links = (a.links || []).filter((l) => /^https:\/\//i.test(l.url || "")).map((l) =>
        `<a class="ext" href="${esc(l.url)}" target="_blank" rel="noopener noreferrer" data-window="${esc(l.label)}"
            title="Opens ${esc(l.label)} in a new window">${esc(l.label)} <span aria-hidden="true">↗</span></a>`).join("");
      if (!links) {
        return a.ready ? `<a class="card" href="/go/${esc(a.key)}">${inner}</a>`
                       : `<div class="card soon" aria-disabled="true">${inner}</div>`;
      }
      const row = `<div class="links">${links}</div>`;
      return a.ready ? `<div class="card has-links"><a class="card-main" href="/go/${esc(a.key)}">${inner}</a>${row}</div>`
                     : `<div class="card soon has-links">${inner}${row}</div>`;
    }).join("");
    const soon = new URLSearchParams(location.search).get("soon");
    if (soon) {
      const a = me.agents.find((x) => x.key === soon);
      $("note").textContent = `${a ? a.name : "This agent"} is not ready yet.`;
      $("note").classList.remove("hidden");
    }
  }

  // an outside website: in a NEW WINDOW of its own (the hub stays where it is); clicking it again brings that window
  // back. If the browser blocks new windows, it opens as a new tab instead (the link's target="_blank").
  $("cards").addEventListener("click", (e) => {
    const a = e.target.closest("a.ext");
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;  // Ctrl / Shift-click: the browser's own way
    e.preventDefault();
    const name = "dr-aziz-" + (a.dataset.window || "site").toLowerCase().replace(/[^a-z0-9]+/g, "-");
    const w = Math.min(1500, screen.availWidth || 1500), h = Math.min(950, screen.availHeight || 950);
    const win = window.open(a.href, name, `popup=yes,width=${w},height=${h},left=${Math.max(0, ((screen.availWidth || w) - w) / 2)},top=40`);
    if (win) {
      try { win.opener = null; } catch (err) { /* the other website cannot reach the hub */ }
      win.focus();
    } else {
      window.open(a.href, "_blank", "noopener,noreferrer");
    }
  });

  $("logout").addEventListener("click", async () => {
    await fetch("/api/logout", { method: "POST", headers: { "X-Requested-With": "dr-aziz-agents" }, credentials: "same-origin" });
    location.replace("/login");
  });
  load();
})();
