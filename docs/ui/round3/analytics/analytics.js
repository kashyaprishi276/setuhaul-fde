// Shared behaviour for the analytics mockups: screen nav, theme toggle, hover tooltips.
// Static mockups: every number is written into the HTML from query-results.txt or eval/results.
(function () {
  const SCREENS = [
    ["index.html", "All screens"],
    ["01-executive.html", "Overview"],
    ["02-docks.html", "Docks"],
    ["03-exceptions.html", "Delays"],
    ["04-conversations.html", "Conversations"],
    ["05-escalations.html", "Hand-offs"],
    ["06-integrity.html", "Integrity"],
    ["07-carriers.html", "Carriers"],
  ];
  const here = location.pathname.split("/").pop() || "index.html";
  const nav = document.querySelector("nav.screens");
  if (nav) {
    nav.innerHTML = SCREENS.map(([href, label]) =>
      `<a href="${href}"${href === here ? ' aria-current="page"' : ""}>${label}</a>`).join("");
  }

  const root = document.documentElement;
  try { const t = localStorage.getItem("sh-theme"); if (t) root.dataset.theme = t; } catch (e) { /* storage blocked */ }
  const btn = document.querySelector(".theme");
  if (btn) {
    btn.addEventListener("click", () => {
      const dark = root.dataset.theme ? root.dataset.theme === "dark"
        : matchMedia("(prefers-color-scheme: dark)").matches;
      root.dataset.theme = dark ? "light" : "dark";
      try { localStorage.setItem("sh-theme", root.dataset.theme); } catch (e) { /* storage blocked */ }
    });
  }

  const tip = document.createElement("div");
  tip.className = "tip";
  document.body.appendChild(tip);
  document.addEventListener("pointerover", (e) => {
    const el = e.target.closest("[data-tip]");
    if (!el) { tip.classList.remove("show"); return; }
    tip.textContent = el.dataset.tip;
    tip.classList.add("show");
  });
  document.addEventListener("pointermove", (e) => {
    const x = Math.min(e.clientX + 12, innerWidth - tip.offsetWidth - 8);
    tip.style.left = x + "px";
    tip.style.top = (e.clientY + 14) + "px";
  });
})();
