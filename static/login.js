"use strict";
(function () {
  const form = document.getElementById("form");
  const error = document.getElementById("error");
  const go = document.getElementById("go");
  const next = new URLSearchParams(location.search).get("next") || "";
  document.getElementById("username").focus();
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    error.textContent = "";
    go.disabled = true;
    try {
      const res = await fetch("/api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Requested-With": "dr-aziz-agents" },
        body: JSON.stringify({ username: form.username.value, password: form.password.value }),
      });
      if (res.ok) { location.replace(/^\/(hub\/)?go\/[a-z]+$/.test(next) ? next : "/"); return; }
      const data = await res.json().catch(() => ({}));
      error.textContent = data.detail || "Could not log in.";
      form.password.select();
    } catch (err) {
      error.textContent = "The page could not be reached. Is it running?";
    } finally {
      go.disabled = false;
    }
  });
})();
