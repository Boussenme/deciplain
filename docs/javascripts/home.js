// The home page's install tabs, copy button and download label. Runs in the page only; sends nothing.
// document$ is the theme's signal for "a page is shown", including pages loaded without a full reload.
document$.subscribe(function () {
  var home = document.querySelector(".dp-home");
  if (!home) return;
  var ua = navigator.userAgent;
  var system = /Windows/.test(ua) ? "windows" : /Mac OS|Macintosh/.test(ua) ? "mac" : "linux";

  var tabs = home.querySelectorAll("[data-tab]");
  var copy = home.querySelector(".dp-copy");
  function show(name) {
    tabs.forEach(function (t) { t.setAttribute("aria-selected", String(t.dataset.tab === name)); });
    home.querySelectorAll("[data-pane]").forEach(function (p) { p.hidden = p.dataset.pane !== name; });
    copy.hidden = name !== "linux";
  }
  tabs.forEach(function (t) { t.addEventListener("click", function () { show(t.dataset.tab); }); });
  show(system);

  copy.addEventListener("click", function () {
    var text = home.querySelector('[data-pane="linux"]').textContent.split("\n")
      .filter(function (l) { return l.indexOf("$") === 0; }).map(function (l) { return l.slice(1).trim(); }).join("\n");
    navigator.clipboard.writeText(text).then(function () {
      copy.textContent = "copied";
      setTimeout(function () { copy.textContent = "copy"; }, 1500);
    }, function () {});
  });

  // The theme adds stars and forks to the GitHub boxes on a full load only. After moving between pages without a
  // reload, copy them from the header's box, which stays.
  function stars() {
    var facts = document.querySelector(".md-header .md-source__facts");
    if (!facts) return;
    home.querySelectorAll(".md-source__repository").forEach(function (box) {
      if (!box.querySelector(".md-source__facts")) box.appendChild(facts.cloneNode(true));
    });
  }
  setTimeout(stars, 300);
  setTimeout(stars, 2500);

  if (!/Android|iPhone|iPad/.test(ua)) {
    var label = { windows: "Windows", mac: "macOS", linux: "Linux" }[system];
    home.querySelectorAll("[data-os]").forEach(function (a) {
      a.textContent = "Download for " + label;
      a.href = a.dataset[system];  // the page with the steps for this system, which start with the download
    });
  }
});
