(function () {
  var lessonsCache = null;
  var loadingPromise = null;
  var activeChapter = 'all';
  var selectedIndex = -1;
  var currentResults = [];

  var CHAPTER_LABELS = {
    '00': 'Ch.0',
    '01': 'Ch.1',
    '02': 'Ch.2',
    '03': 'Ch.3',
    '04': 'Ch.4',
    '05': 'Ch.5'
  };

  function stripDiacritics(str) {
    if (!str) return '';
    return str
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/đ/g, 'd')
      .replace(/♭/g, 'b')
      .replace(/♯/g, '#');
  }

  function escapeHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function highlightText(text, rawQuery) {
    var safe = escapeHtml(text);
    var tokens = rawQuery.trim().split(/\s+/).filter(function (t) { return t.length >= 2; });
    if (!tokens.length) return safe;

    var normText = stripDiacritics(text);
    var ranges = [];
    tokens.forEach(function (tok) {
      var nt = stripDiacritics(tok);
      if (!nt) return;
      var start = 0;
      while (true) {
        var idx = normText.indexOf(nt, start);
        if (idx === -1) break;
        ranges.push([idx, idx + nt.length]);
        start = idx + nt.length;
      }
    });
    if (!ranges.length) return safe;

    ranges.sort(function (a, b) { return a[0] - b[0]; });
    var merged = [ranges[0]];
    for (var i = 1; i < ranges.length; i++) {
      var prev = merged[merged.length - 1];
      if (ranges[i][0] <= prev[1]) {
        prev[1] = Math.max(prev[1], ranges[i][1]);
      } else {
        merged.push(ranges[i]);
      }
    }

    var out = '';
    var cursor = 0;
    merged.forEach(function (r) {
      out += escapeHtml(text.slice(cursor, r[0]));
      out += '<mark>' + escapeHtml(text.slice(r[0], r[1])) + '</mark>';
      cursor = r[1];
    });
    out += escapeHtml(text.slice(cursor));
    return out;
  }

  function loadLessons() {
    if (lessonsCache) return Promise.resolve(lessonsCache);
    if (loadingPromise) return loadingPromise;

    var url = window.PIANO_SEARCH_URL || '/search.json';
    loadingPromise = fetch(url)
      .then(function (res) {
        if (!res.ok) throw new Error('HTTP ' + res.status);
        return res.json();
      })
      .then(function (data) {
        lessonsCache = data
          .map(function (item) {
            var ch = String(item.chapter || '').padStart(2, '0');
            return {
              title: item.title || '',
              url: item.url || '#',
              chapter: ch,
              order: Number(item.order) || 0,
              excerpt: item.excerpt || '',
              content: item.content || '',
              normTitle: stripDiacritics(item.title || ''),
              normAll: stripDiacritics(
                (item.title || '') + ' ' +
                'chuong ' + parseInt(ch, 10) + ' ch' + parseInt(ch, 10) + ' ' +
                (item.excerpt || '') + ' ' +
                (item.content || '')
              )
            };
          })
          .sort(function (a, b) {
            if (a.chapter !== b.chapter) return a.chapter.localeCompare(b.chapter);
            return a.order - b.order;
          });
        return lessonsCache;
      })
      .catch(function () {
        lessonsCache = [];
        return lessonsCache;
      });
    return loadingPromise;
  }

  function searchLessons(query) {
    if (!lessonsCache) return [];
    var tokens = stripDiacritics(query).trim().split(/\s+/).filter(Boolean);

    var filtered = lessonsCache.filter(function (item) {
      if (activeChapter !== 'all' && item.chapter !== activeChapter) return false;
      if (!tokens.length) return true;
      for (var i = 0; i < tokens.length; i++) {
        if (item.normAll.indexOf(tokens[i]) === -1) return false;
      }
      return true;
    });

    if (tokens.length) {
      filtered.sort(function (a, b) {
        var aTitleHits = 0;
        var bTitleHits = 0;
        tokens.forEach(function (t) {
          if (a.normTitle.indexOf(t) !== -1) aTitleHits += 2;
          if (b.normTitle.indexOf(t) !== -1) bTitleHits += 2;
        });
        if (aTitleHits !== bTitleHits) return bTitleHits - aTitleHits;
        if (a.chapter !== b.chapter) return a.chapter.localeCompare(b.chapter);
        return a.order - b.order;
      });
    }
    return filtered;
  }

  function renderResults(query) {
    var container = document.getElementById('piano-search-results');
    if (!container) return;

    currentResults = searchLessons(query);
    selectedIndex = currentResults.length ? 0 : -1;

    if (!currentResults.length) {
      container.innerHTML =
        '<div class="piano-search-empty">Không tìm thấy bài học nào khớp với <strong>"' +
        escapeHtml(query) +
        '"</strong>.<br>Thử tìm theo tên bài không dấu (vd: <em>anh trang</em>, <em>thang tu</em>, <em>autumn</em>, <em>yiruma</em>, <em>lead sheet</em>).</div>';
      return;
    }

    var metaText = query.trim()
      ? 'Tìm thấy ' + currentResults.length + ' bài học'
      : 'Danh sách nhanh (' + currentResults.length + ' bài học)';

    var html = '<div class="piano-search-meta"><span>' + metaText + '</span></div>';
    currentResults.forEach(function (item, idx) {
      var badge = CHAPTER_LABELS[item.chapter] || ('Ch.' + item.chapter);
      var snippet = item.excerpt || item.content.slice(0, 140);
      html +=
        '<a class="piano-search-item' + (idx === selectedIndex ? ' is-selected' : '') + '" href="' +
        escapeHtml(item.url) + '" data-idx="' + idx + '">' +
        '<div class="piano-search-item-top">' +
        '<span class="piano-search-badge">' + escapeHtml(badge) + '</span>' +
        '<span class="piano-search-title">' + highlightText(item.title, query) + '</span>' +
        '</div>' +
        '<div class="piano-search-snippet">' + highlightText(snippet, query) + '</div>' +
        '</a>';
    });
    container.innerHTML = html;
  }

  function updateSelection() {
    var items = document.querySelectorAll('#piano-search-results .piano-search-item');
    items.forEach(function (el, idx) {
      if (idx === selectedIndex) {
        el.classList.add('is-selected');
        el.scrollIntoView({ block: 'nearest' });
      } else {
        el.classList.remove('is-selected');
      }
    });
  }

  function openSearch() {
    var modal = document.getElementById('piano-search-modal');
    var input = document.getElementById('piano-search-input');
    if (!modal || !input) return;

    // Close sidebar if open
    var sidebarCb = document.getElementById('sidebar-checkbox');
    if (sidebarCb && sidebarCb.checked) sidebarCb.checked = false;

    modal.classList.add('is-open');
    document.body.style.overflow = 'hidden';
    input.focus();
    input.select();

    loadLessons().then(function () {
      renderResults(input.value || '');
    });
  }

  function closeSearch() {
    var modal = document.getElementById('piano-search-modal');
    if (!modal) return;
    modal.classList.remove('is-open');
    document.body.style.overflow = '';
  }

  function init() {
    var modal = document.getElementById('piano-search-modal');
    var input = document.getElementById('piano-search-input');
    var clearBtn = document.getElementById('piano-search-clear');
    var closeBtn = document.getElementById('piano-search-close');
    if (!modal || !input) return;

    document.querySelectorAll('[data-open-piano-search]').forEach(function (btn) {
      btn.addEventListener('click', function (e) {
        e.preventDefault();
        openSearch();
      });
    });

    modal.addEventListener('click', function (e) {
      if (e.target === modal) closeSearch();
    });

    if (closeBtn) closeBtn.addEventListener('click', closeSearch);

    if (clearBtn) {
      clearBtn.addEventListener('click', function () {
        input.value = '';
        clearBtn.hidden = true;
        input.focus();
        renderResults('');
      });
    }

    input.addEventListener('input', function () {
      if (clearBtn) clearBtn.hidden = !input.value.length;
      renderResults(input.value);
    });

    document.querySelectorAll('.piano-filter-pill').forEach(function (pill) {
      pill.addEventListener('click', function () {
        activeChapter = pill.getAttribute('data-chapter') || 'all';
        document.querySelectorAll('.piano-filter-pill').forEach(function (p) {
          p.classList.toggle('active', p === pill);
        });
        renderResults(input.value || '');
        input.focus();
      });
    });

    document.addEventListener('keydown', function (e) {
      var isOpen = modal.classList.contains('is-open');

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (isOpen) closeSearch(); else openSearch();
        return;
      }

      if (!isOpen && e.key === '/' && !/INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName)) {
        e.preventDefault();
        openSearch();
        return;
      }

      if (!isOpen) return;

      if (e.key === 'Escape') {
        e.preventDefault();
        closeSearch();
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        if (currentResults.length) {
          selectedIndex = (selectedIndex + 1) % currentResults.length;
          updateSelection();
        }
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (currentResults.length) {
          selectedIndex = (selectedIndex - 1 + currentResults.length) % currentResults.length;
          updateSelection();
        }
      } else if (e.key === 'Enter' && selectedIndex >= 0 && currentResults[selectedIndex]) {
        e.preventDefault();
        window.location.href = currentResults[selectedIndex].url;
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
