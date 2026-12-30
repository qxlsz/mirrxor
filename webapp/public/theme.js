// Runs before first paint. Obsidian by default, alabaster when chosen.
(function () {
  var theme;
  try {
    theme = localStorage.getItem("mx-theme");
  } catch (e) {}
  document.documentElement.dataset.theme = theme === "light" ? "light" : "dark";
})();
