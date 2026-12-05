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
