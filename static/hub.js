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
      const links = (a.links || []).filter((l) => /^https:\/\//i.test(l.url || "")).map((l) => {
        const chrome = l.browser === "chrome";
        return `<a class="ext" href="${esc(l.url)}" target="_blank" rel="noopener noreferrer" data-window="${esc(l.label)}"
            data-chrome="${chrome ? "1" : ""}" title="Opens ${esc(l.label)} ${chrome ? "in Google Chrome" : "in a new window"}"
            >${esc(l.label)} <span aria-hidden="true">↗</span></a>`;
      }).join("");
      if (!links) {
        return a.ready ? `<a class="card" href="/go/${esc(a.key)}">${inner}</a>`
                       : `<div class="card soon" aria-disabled="true">${inner}</div>`;
      }
      const row = `<div class="links">${links}</div><div class="ext-note hidden" role="status"></div>`;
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
  function openWindow(href, label) {
    const name = "dr-aziz-" + (label || "site").toLowerCase().replace(/[^a-z0-9]+/g, "-");
    const w = Math.min(1500, screen.availWidth || 1500), h = Math.min(950, screen.availHeight || 950);
    const win = window.open(href, name, `popup=yes,width=${w},height=${h},left=${Math.max(0, ((screen.availWidth || w) - w) / 2)},top=40`);
    if (win) {
      try { win.opener = null; } catch (err) { /* the other website cannot reach the hub */ }
      win.focus();
    } else {
      window.open(href, "_blank", "noopener,noreferrer");
    }
  }

  // A link set to GOOGLE CHROME (Planner 5D), whatever browser the hub is open in:
  //  - already in Chrome: a new window, like any outside website;
  //  - iPhone / iPad: Chrome's own address googlechromes://... (Safari asks "Open in Chrome?"). If Chrome is not
  //    installed nothing opens, so after a moment a note offers the App Store or opening it here;
  //  - Android: an intent:// address for the Chrome app; without Chrome the phone's own browser opens the link;
  //  - Windows / Mac in another browser (Safari, Edge, Firefox): a website cannot start Chrome, so a note offers
  //    "Copy the link" (to paste into Chrome) or opening it here.
  const CHROME_APP_STORE = "https://apps.apple.com/app/google-chrome/id535886823";
  let iosWait = 0, iosLeft = false;   // iosLeft: the page went to the background (Chrome opened) after the click

  function device() {
    const ua = navigator.userAgent || "";
    const data = navigator.userAgentData;
    if (/\bCriOS\//.test(ua)) return "chrome";                                     // Chrome on iPhone / iPad
    if (data && (data.brands || []).some((b) => b.brand === "Google Chrome")) return "chrome";
    if (!data && /\bChrome\//.test(ua) && !/\b(Edg|EdgA|OPR|SamsungBrowser|YaBrowser|Vivaldi)\//.test(ua)) return "chrome";
    if (/iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1)) return "ios";  // iPad = "Macintosh"
    if (/Android/i.test(ua)) return "android";
    return "desktop";
  }

  function showNote(a, kind) {
    const note = a.closest(".card").querySelector(".ext-note");
    const label = esc(a.dataset.window), href = esc(a.href);
    note.dataset.href = a.href;
    note.dataset.label = a.dataset.window || "";
    note.dataset.kind = kind;
    note.innerHTML = kind === "ios"
      ? `<div>Chrome did not open? It may not be on this device.</div>
         <div class="row"><a class="btn" href="${CHROME_APP_STORE}" target="_blank" rel="noopener noreferrer">Get Chrome</a>
         <button class="btn" type="button" data-do="here">Open ${label} here</button></div>`
      : `<div>${label} opens in Google Chrome, but this browser cannot start Chrome. Open Chrome and paste the link:
         <span class="url">${href}</span></div>
         <div class="row"><button class="btn primary" type="button" data-do="copy">Copy the link</button>
         <button class="btn" type="button" data-do="here">Open it here instead</button></div>`;
    note.classList.remove("hidden");
  }

  function hideNote(note) {
    note.classList.add("hidden");
    note.innerHTML = "";
  }

  function openInChrome(a) {
    const kind = device();
    if (kind === "chrome") { openWindow(a.href, a.dataset.window); return; }
    const rest = a.href.replace(/^https:\/\//i, "");
    if (kind === "android") {
      location.href = `intent://${rest.split("#")[0]}#Intent;scheme=https;package=com.android.chrome;`
                    + `S.browser_fallback_url=${encodeURIComponent(a.href)};end`;
      return;
    }
    if (kind === "ios") {
      clearTimeout(iosWait);
      iosLeft = false;
      location.href = "googlechromes://" + rest;
      // Chrome opened = this page went to the background; still here after 2.5 s = most likely no Chrome
      iosWait = setTimeout(() => { if (!iosLeft && document.visibilityState === "visible") showNote(a, "ios"); }, 2500);
      return;
    }
    showNote(a, "desktop");
  }

  // back from Chrome: the "did not open?" note is not needed
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "hidden") return;
    iosLeft = true;
    clearTimeout(iosWait);
    document.querySelectorAll('.ext-note[data-kind="ios"]').forEach(hideNote);
  });

  async function copyLink(button, href) {
    try {
      await navigator.clipboard.writeText(href);
      button.textContent = "Copied ✓";
    } catch (err) {
      window.prompt("Copy this link, then paste it into Chrome:", href);
    }
  }

  $("cards").addEventListener("click", (e) => {
    const todo = e.target.closest(".ext-note [data-do]");
    if (todo) {
      const note = todo.closest(".ext-note");
      if (todo.dataset.do === "copy") { copyLink(todo, note.dataset.href); return; }
      openWindow(note.dataset.href, note.dataset.label);
      hideNote(note);
      return;
    }
    const a = e.target.closest("a.ext");
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;  // Ctrl / Shift-click: the browser's own way
    e.preventDefault();
    if (a.dataset.chrome) openInChrome(a);
    else openWindow(a.href, a.dataset.window);
  });

  $("logout").addEventListener("click", async () => {
    await fetch("/api/logout", { method: "POST", headers: { "X-Requested-With": "dr-aziz-agents" }, credentials: "same-origin" });
    location.replace("/login");
  });
  load();
})();
