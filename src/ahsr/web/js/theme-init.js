// Runs before first paint (classic script, allowed by the CSP) so an explicit dark/light choice never flashes.
try {
  var t = JSON.parse(localStorage.getItem("hs.theme") || '"system"');
  if (t === "light" || t === "dark") document.documentElement.setAttribute("data-theme", t);
  var d = { glass: "frosted", accent: "retrievix", motion: "full", text: "normal" };
  for (var k in d) document.documentElement.setAttribute("data-" + k, JSON.parse(localStorage.getItem("hs." + k) || JSON.stringify(d[k])));
} catch (e) { /* storage blocked: follow the system setting */ }
