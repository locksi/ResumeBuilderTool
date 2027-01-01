(function () {
  const root = document.documentElement;
  const stored = localStorage.getItem("theme");
  if (stored ? stored === "dark" : matchMedia("(prefers-color-scheme: dark)").matches) root.classList.add("dark");
  document.addEventListener("DOMContentLoaded", function () {
    document.getElementById("theme")?.addEventListener("click", function () {
      localStorage.setItem("theme", root.classList.toggle("dark") ? "dark" : "light");
    });
    document.getElementById("menu")?.addEventListener("click", function () {
      document.getElementById("sidebar").classList.toggle("hidden");
    });
    // Loading state: uploads, AI calls and syncs take a while. The page stays usable, so downloads are unaffected.
    const busy = document.getElementById("busy");
    document.addEventListener("submit", function (event) {
      if (event.submitter?.name === "export") return;
      busy?.classList.remove("hidden");
    });
    addEventListener("pageshow", () => busy?.classList.add("hidden"));
    document.body.addEventListener("htmx:afterSwap", function (event) {
      if (event.target.id === "save-status") {
        const frame = document.getElementById("preview");
        if (frame) frame.src = frame.src;
      }
    });
    document.querySelectorAll("canvas[data-chart]").forEach(function (canvas) {
      const points = JSON.parse(document.getElementById(canvas.dataset.chart).textContent);
      new Chart(canvas, {
        type: "bar",
        data: { labels: points.map((p) => p[0]), datasets: [{ label: canvas.dataset.label, data: points.map((p) => p[1]), backgroundColor: "#0f766e" }] },
        options: { scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } },
      });
    });
  });
})();
