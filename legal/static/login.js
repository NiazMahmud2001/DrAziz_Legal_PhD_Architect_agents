"use strict";
(function () {
  const form = document.getElementById("form");
  const error = document.getElementById("error");
  const go = document.getElementById("go");
  document.getElementById("username").focus();
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    error.textContent = "";
    go.disabled = true;
    try {
      const res = await fetch("api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Requested-With": "legal-advisor" },
        body: JSON.stringify({ username: form.username.value, password: form.password.value }),
      });
      if (res.ok) { location.replace("./"); return; }
      const data = await res.json().catch(() => ({}));
      error.textContent = data.detail || "Could not log in.";
      form.password.select();
    } catch (err) {
      error.textContent = "The app could not be reached. Is it running?";
    } finally {
      go.disabled = false;
    }
  });
})();
