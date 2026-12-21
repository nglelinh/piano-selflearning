function switchPianoVideo(groupId, mode, btn) {
  var container = document.querySelector('[data-video-group="' + groupId + '"]');
  if (!container) return;

  var panes = container.querySelectorAll('.piano-video-pane');
  panes.forEach(function (pane) {
    var vid = pane.querySelector('video');
    if (vid && !vid.paused) vid.pause();
    pane.classList.remove('active');
  });

  var buttons = container.querySelectorAll('.piano-tab-btn');
  buttons.forEach(function (b) {
    b.classList.remove('active');
  });

  var target = document.getElementById(groupId + '-' + mode);
  if (target) target.classList.add('active');
  if (btn) btn.classList.add('active');
}

/* Tables: wrap each Markdown <table> in .table-scroll so wide tables scroll
   horizontally on narrow screens while the table itself stays display: table. */
(function () {
  function wrapTables() {
    var tables = document.querySelectorAll(".content table");
    for (var i = 0; i < tables.length; i++) {
      var t = tables[i];
      var p = t.parentNode;
      if (!p || (p.classList && p.classList.contains("table-scroll"))) continue;
      var w = document.createElement("div");
      w.className = "table-scroll";
      p.insertBefore(w, t);
      w.appendChild(t);
    }
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", wrapTables);
  } else {
    wrapTables();
  }
})();
