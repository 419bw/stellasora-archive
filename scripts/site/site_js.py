# -*- coding: utf-8 -*-
"""Client-side interactions and search engine script for StellaSora story knowledge base."""

JS = """(function() {
  document.querySelectorAll('.text-variants').forEach(function(variants) {
    var controls = variants.querySelector('.text-variant-controls');
    var card = variants.closest('.line, .player-reply');
    if (card) {
      var heading = card.querySelector('.who, .reply-who');
      var header = document.createElement('span');
      header.className = 'line-header';
      heading.before(header);
      header.append(heading, controls);
    }
    controls.addEventListener('click', function(event) {
      event.preventDefault();
      event.stopPropagation();
      var button = event.target.closest('button[data-version]');
      if (!button) return;
      var key = button.getAttribute('data-version');
      controls.querySelectorAll('button').forEach(function(item) {
        item.setAttribute('aria-pressed', item === button ? 'true' : 'false');
      });
      variants.querySelectorAll('[data-text-version]').forEach(function(text) {
        text.hidden = text.getAttribute('data-text-version') !== key;
      });
    });
  });

  // Theme management
  var themeToggle = document.getElementById('themeToggle');
  function setTheme(t) {
    document.documentElement.setAttribute('data-theme', t);
    localStorage.setItem('stellasora-theme', t);
  }
  if (themeToggle) {
    themeToggle.addEventListener('click', function() {
      var cur = document.documentElement.getAttribute('data-theme') || 'light';
      setTheme(cur === 'dark' ? 'light' : 'dark');
    });
  }

  // Back to top button
  var btt = document.getElementById('backToTop');
  if (btt) {
    window.addEventListener('scroll', function() {
      if (window.scrollY > 300) btt.classList.add('visible');
      else btt.classList.remove('visible');
    }, { passive: true });
    btt.addEventListener('click', function() {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    });
  }

  // Search Engine
  var IDX = null, indexPromise = null;
  var FAM = { npc: 'npc_bonds', battles: 'battles_unmounted' };
  function norm(s) { return (s || '').toLowerCase(); }
  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function score(e, q) {
    var h = norm(e.hay), t = norm(e.title + ' ' + e.code + ' ' + e.group),
        sp = norm(e.speakers.join(' '));
    var cover = 0;
    if (q.length >= 2) {
      var hit = 0, total = q.length - 1;
      for (var i = 0; i + 2 <= q.length; i++) if (h.indexOf(q.substr(i, 2)) >= 0) hit++;
      var ratio = hit / total;
      // 阈值 0.5：实测 10 字台词查询下，非真命页二元组覆盖率 ≤0.33、真命页 1.0
      if (ratio >= 0.5) cover = ratio * 10 + (h.indexOf(q) >= 0 ? 2 : 0);
    } else if (h.indexOf(q) >= 0) {
      cover = 1;
    }
    // 分层：标题/组名命中=页面主题（角色个人剧情的组名就是角色名，人名查询时应置顶）
    //       > 说话人命中=角色在场 > 仅全文提及；档内用覆盖率微调
    if (t.indexOf(q) >= 0) return 100 + cover;
    if (sp.indexOf(q) >= 0) return 50 + cover;
    return cover;
  }
  function wrapMatches(text, q, tag, cls) {
    var lower = text.toLowerCase(), lq = q.toLowerCase(), out = '', pos = 0, at;
    while ((at = lower.indexOf(lq, pos)) >= 0) {
      out += escapeHtml(text.slice(pos, at)) + '<' + tag + ' class="' + cls + '">'
           + escapeHtml(text.slice(at, at + lq.length)) + '</' + tag + '>';
      pos = at + lq.length;
    }
    return out + escapeHtml(text.slice(pos));
  }
  function snippet(hay, q) {
    var lh = hay.toLowerCase(), lq = q.toLowerCase();
    var at = lh.indexOf(lq);
    if (at < 0 && lq.length >= 2) {
      // 整句不在 hay（错字查询靠覆盖率命中）：退回首个命中的二元组位置
      for (var i = 0; i + 2 <= lq.length; i++) {
        var p = lh.indexOf(lq.substr(i, 2));
        if (p >= 0) { at = p; break; }
      }
    }
    if (at < 0) return '';
    var from = Math.max(0, at - 40), to = Math.min(hay.length, at + lq.length + 40);
    return (from > 0 ? '…' : '') + hay.slice(from, to) + (to < hay.length ? '…' : '');
  }
  function run(pane, scope, root, q) {
    var hits = [];
    for (var i = 0; i < IDX.length; i++) {
      var e = IDX[i];
      if (scope !== '_all' && (e.family !== (FAM[scope] || scope))) continue;
      var s = score(e, q);
      if (s > 0) hits.push([s, e]);
    }
    hits.sort(function (a, b) { return b[0] - a[0] || String(a[1].title).localeCompare(b[1].title); });
    pane.hidden = false;
    if (!hits.length) {
      pane.innerHTML = '<p class="aside" style="padding:10px 0;">未检索到匹配的剧情档案。</p>';
      return;
    }
    var out = ['<div class="results-header"><span>匹配到 ' + hits.length
      + ' 篇档案（含全文检索，最多显示 40 篇）</span></div><ul class="hits">'];
    hits.slice(0, 40).forEach(function (h) {
      var e = h[1];
      var displayTitle = (e.code && e.title && e.title.indexOf(e.code) === 0) ? e.title : [e.code, e.title].filter(Boolean).join(' ');
      var snip = snippet(e.hay, q);
      out.push('<li><a class="hit-link" href="' + root + e.page + '?q=' + encodeURIComponent(q) + '">'
        + '<div class="hit-top"><b class="hit-title">' + escapeHtml(displayTitle) + '</b>'
        + '<span class="hit-group">' + escapeHtml(e.group) + '</span></div>'
        + '<div class="hit-speakers">' + escapeHtml(e.speakers.slice(0, 5).join('、') || (e.family === 'anecdotes' ? '逸闻笔记' : '旁白')) + '</div>'
        + (snip ? '<div class="hit-snippet">' + wrapMatches(snip, q, 'em', 'hit-mark') + '</div>' : '')
        + '</a></li>');
    });
    pane.innerHTML = out.join('') + '</ul>';
  }

  // 动态注入而非 fetch：file:// 下 fetch 被 CORS 拦，classic script 不受限
  function loadIndex(root) {
    if (IDX) return Promise.resolve(IDX);
    if (indexPromise) return indexPromise;
    indexPromise = new Promise(function (resolve, reject) {
      var s = document.createElement('script');
      s.src = root + 'data/search.js';
      s.onload = function () {
        IDX = (window.STORY_INDEX || { entries: [] }).entries;
        if (IDX.length) resolve(IDX); else reject(new Error('empty index'));
      };
      s.onerror = function () { indexPromise = null; reject(new Error('index load failed')); };
      document.head.appendChild(s);
    });
    return indexPromise;
  }

  // Multi-column Masonry for Group Grid (.grp-grid)
  function setupMasonry() {
    var grids = document.querySelectorAll('.grp-grid');
    grids.forEach(function(grid) {
      var rawItems = [].slice.call(grid.querySelectorAll(':scope > details.grp, :scope > .grp-col > details.grp'));
      if (!rawItems.length) return;

      var currentCols = 0;

      function relayout() {
        var w = grid.parentElement ? grid.parentElement.clientWidth : grid.clientWidth;
        var colsCount = w >= 980 ? 3 : (w >= 600 ? 2 : 1);
        if (colsCount === currentCols) return;
        currentCols = colsCount;

        grid.classList.add('has-masonry');
        grid.innerHTML = '';
        if (colsCount === 1) {
          grid.classList.add('masonry-1col');
          rawItems.forEach(function(it) { grid.appendChild(it); });
        } else {
          grid.classList.remove('masonry-1col');
          var colDivs = [];
          for (var i = 0; i < colsCount; i++) {
            var col = document.createElement('div');
            col.className = 'grp-col';
            grid.appendChild(col);
            colDivs.push(col);
          }
          rawItems.forEach(function(it, idx) {
            colDivs[idx % colsCount].appendChild(it);
          });
        }
      }

      relayout();
      window.addEventListener('resize', function() {
        clearTimeout(grid._rzt);
        grid._rzt = setTimeout(relayout, 60);
      });
    });
  }
  setupMasonry();

  [].slice.call(document.querySelectorAll('.searchbox input')).forEach(function(box) {
    var pane = box.closest('.searchbox').querySelector('.results');
    var scope = box.getAttribute('data-scope'), root = box.getAttribute('data-root') || '';
    var groups = [].slice.call(document.querySelectorAll('.grp, .chaplist li, .bento-item, .tiles li'));
    var armed = false;
    // 加载态做在搜索框内联（spinner + 小字 + 置灰），不弹结果面板
    var hint = document.createElement('span');
    hint.className = 'index-hint';
    hint.hidden = true;
    box.closest('.search-input-wrap').appendChild(hint);
    function state(cls, text) {
      var sb = box.closest('.searchbox');
      sb.classList.remove('index-loading', 'index-error');
      if (cls) sb.classList.add(cls);
      hint.textContent = text || '';
      hint.hidden = !cls;
    }
    function kick() {
      if (IDX) {
        state(null);
        var v = box.value.trim().toLowerCase();
        if (v.length >= 1) run(pane, scope, root, v); else pane.hidden = true;
        return;
      }
      state('index-loading', '索引加载中…');
      armed = true;
      loadIndex(root).then(function() {
        armed = false;
        kick();
      }).catch(function() {
        armed = false;
        state('index-error', '索引加载失败，点击重试');
      });
    }
    function ensure() { if (!armed) kick(); }
    box.addEventListener('pointerdown', ensure);
    box.addEventListener('focus', ensure);
    box.addEventListener('input', function() {
      var q = box.value.trim().toLowerCase();
      groups.forEach(function(g) {
        var match = !q || g.textContent.toLowerCase().indexOf(q) >= 0;
        g.style.display = match ? '' : 'none';
      });
      if (IDX) {
        if (q.length >= 1) run(pane, scope, root, q); else pane.hidden = true;
      } else ensure();
    });
  });

  // Expand / Collapse all groups
  var expBtn = document.getElementById('expandAllBtn');
  var colBtn = document.getElementById('collapseAllBtn');
  if (expBtn && colBtn) {
    expBtn.addEventListener('click', function() {
      document.querySelectorAll('.grp-grid details.grp').forEach(function(d) { d.open = true; });
    });
    colBtn.addEventListener('click', function() {
      document.querySelectorAll('.grp-grid details.grp').forEach(function(d) { d.open = false; });
    });
  }

  // Global Ctrl+K / Cmd+K to focus search
  window.addEventListener('keydown', function(e) {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
      var box = document.querySelector('.searchbox input');
      if (box) {
        e.preventDefault();
        box.focus();
        box.select();
      }
    }
  });

  // Interactive Drag-to-Scroll on Node Map
  var map = document.querySelector('.map');
  if (map) {
    var isDown = false, startX, scrollLeft;
    map.addEventListener('mousedown', function(e) {
      if (e.target.closest('a')) return;
      isDown = true;
      startX = e.pageX - map.offsetLeft;
      scrollLeft = map.scrollLeft;
    });
    window.addEventListener('mouseup', function() { isDown = false; });
    map.addEventListener('mousemove', function(e) {
      if (!isDown) return;
      e.preventDefault();
      var x = e.pageX - map.offsetLeft;
      var walk = (x - startX) * 1.5;
      map.scrollLeft = scrollLeft - walk;
    });
  }

  // Smooth jump to anchor in map
  [].slice.call(document.querySelectorAll('[data-scroll-to]')).forEach(function(a) {
    a.addEventListener('click', function(e) {
      if (!map || window.innerWidth <= 900) return;
      e.preventDefault();
      map.scrollTo({ left: parseInt(a.getAttribute('data-scroll-to'), 10) - 40, behavior: 'smooth' });
    });
  });

  // Choice & Branch smooth scroll jump with highlight pulse
  document.addEventListener('click', function(e) {
    var link = e.target.closest('.opt-link, .branch-nav-btn, .anecdote-tab');
    if (!link) return;
    var href = link.getAttribute('href');
    if (!href || href.charAt(0) !== '#') return;
    var target = document.querySelector(href);
    if (!target) return;
    e.preventDefault();
    target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    if (history.pushState) {
      history.pushState(null, '', href);
    } else {
      location.hash = href;
    }
    target.classList.remove('target-flash');
    void target.offsetWidth;
    target.classList.add('target-flash');
  });

  // ?q= 落地高亮：从检索结果跳进正文时标出匹配位置并滚动到首处
  (function() {
    var q = new URLSearchParams(location.search).get('q');
    if (!q || q.length < 2) return;
    var lq = q.toLowerCase(), root = document.querySelector('main') || document.body;
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: function(node) {
        if (!node.parentElement || node.parentElement.closest('script, style')) return NodeFilter.FILTER_REJECT;
        return node.nodeValue.toLowerCase().indexOf(lq) >= 0 ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
      }
    });
    var nodes = [];
    while (walker.nextNode() && nodes.length < 200) nodes.push(walker.currentNode);
    nodes.forEach(function(node) {
      var text = node.nodeValue, lower = text.toLowerCase();
      var frag = document.createDocumentFragment(), pos = 0, at;
      while ((at = lower.indexOf(lq, pos)) >= 0) {
        frag.appendChild(document.createTextNode(text.slice(pos, at)));
        var mark = document.createElement('mark');
        mark.className = 'q-hit';
        mark.textContent = text.slice(at, at + lq.length);
        frag.appendChild(mark);
        pos = at + lq.length;
      }
      frag.appendChild(document.createTextNode(text.slice(pos)));
      node.parentNode.replaceChild(frag, node);
    });
    var first = document.querySelector('mark.q-hit');
    if (first) first.scrollIntoView({ behavior: 'smooth', block: 'center' });
  })();

  // 时间线滚轮（主线索引页）：wheel picker。
  // 唯一状态源是"滚轮里居中的那一项"——点击只负责把该项滚到居中
  // （scrollIntoView），由滚动触发 Observer 切面板，避免"点击改状态"和
  // "滚动改状态"两条路径互相打架。无 IntersectionObserver 时退回点击直改。
  (function() {
    var wheel = document.getElementById('linewheel');
    if (!wheel) return;
    var items = [].slice.call(wheel.querySelectorAll('.linewheel-item'));
    var panes = [].slice.call(document.querySelectorAll('.linepane'));
    if (!items.length || !panes.length) return;

    function activate(key, pushHash) {
      items.forEach(function(item) {
        var on = item.getAttribute('data-line') === key;
        item.classList.toggle('is-active', on);
        // ARIA 选中态与视觉状态同步（读屏器播报用，零视觉影响）
        item.setAttribute('aria-selected', on ? 'true' : 'false');
      });
      panes.forEach(function(pane) {
        pane.classList.toggle('is-active', pane.getAttribute('data-line') === key);
      });
      if (pushHash && history.replaceState) {
        history.replaceState(null, '', '#line-' + key);
      }
    }

    items.forEach(function(item) {
      item.addEventListener('click', function(e) {
        e.preventDefault();
        // 先落 hash（无 Observer 的浏览器也能分享/刷新），再驱动滚动。
        activate(item.getAttribute('data-line'), true);
        if (typeof item.scrollIntoView === 'function') {
          item.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
      });
    });

    if (typeof IntersectionObserver === 'function') {
      var observer = new IntersectionObserver(function(entries) {
        // 只认真正穿过居中观测线的那一项；阈值 0.6 防止边缘项误触发。
        var hit = entries.filter(function(en) {
          return en.isIntersecting && en.intersectionRatio >= 0.6;
        });
        if (!hit.length) return;
        hit.sort(function(a, b) { return b.intersectionRatio - a.intersectionRatio; });
        var key = hit[0].target.getAttribute('data-line');
        if (key) activate(key, true);
      }, { root: wheel, threshold: [0.6], rootMargin: '0px' });
      items.forEach(function(item) { observer.observe(item); });
    }

    // 落地状态：URL hash 指定哪条线就把那一项滚到居中（瞬时，不触发平滑动画）。
    var wanted = (location.hash || '').replace('#line-', '');
    if (wanted) {
      var target = items.filter(function(i) { return i.getAttribute('data-line') === wanted; })[0];
      if (target && typeof target.scrollIntoView === 'function') {
        target.scrollIntoView({ block: 'center' });
        activate(wanted, false);
      }
    }
  })();

  // 20105 族级组件：案板动态红线 + 已查印章
  (function() {
    var boards = [].slice.call(document.querySelectorAll('.ev-board'));
    if (!boards.length) return;
    var edges = [[1, 4], [4, 2], [2, 3], [4, 3], [4, 5]];
    boards.forEach(function(board) {
      var svg = board.querySelector('.ev-threads');
      var slips = [].slice.call(board.querySelectorAll('.ev-slip'));
      var key = 'ev-visited:' + location.pathname + '#' + (board.id || '0');
      var visited = {};
      try { visited = JSON.parse(sessionStorage.getItem(key) || '{}') || {}; } catch (e) {}

      function applyVisited() {
        slips.forEach(function(el) {
          var pos = el.getAttribute('data-pos');
          var done = Boolean(visited[pos]);
          el.classList.toggle('is-done', done);
          var stamp = el.querySelector('.ev-stamp');
          if (done && !stamp) {
            stamp = document.createElement('span');
            stamp.className = 'ev-stamp';
            stamp.textContent = '已查';
            el.appendChild(stamp);
          }
        });
      }

      function draw() {
        if (!svg) return;
        var br = board.getBoundingClientRect();
        var pts = {};
        slips.forEach(function(el) {
          var pin = el.querySelector('.ev-pin');
          if (!pin) return;
          var r = pin.getBoundingClientRect();
          pts[el.getAttribute('data-pos')] = {
            x: r.left + r.width / 2 - br.left,
            y: r.top + r.height / 2 - br.top
          };
        });
        svg.setAttribute('viewBox', '0 0 ' + br.width + ' ' + br.height);
        var html = '';
        edges.forEach(function(pair) {
          var a = pts[pair[0]], b = pts[pair[1]];
          if (a && b) {
            html += '<line x1="' + a.x.toFixed(1) + '" y1="' + a.y.toFixed(1)
              + '" x2="' + b.x.toFixed(1) + '" y2="' + b.y.toFixed(1)
              + '" stroke="var(--ev-thread)" stroke-width="1.35" stroke-linecap="round"/>';
          }
        });
        svg.innerHTML = html;
      }

      slips.forEach(function(el) {
        el.addEventListener('click', function() {
          visited[el.getAttribute('data-pos')] = 1;
          try { sessionStorage.setItem(key, JSON.stringify(visited)); } catch (e) {}
          applyVisited();
        });
      });

      applyVisited();
      requestAnimationFrame(draw);
      window.addEventListener('resize', draw);
    });
  })();

  // 20105 族级组件：线索一览模态框（滑动绿四角取景框 + 双向扫描揭秘动画）
  (function() {
    var dataEl = document.getElementById('evClueData');
    var fab = document.getElementById('evClueFab');
    var drawer = document.getElementById('evClueDrawer');
    if (!dataEl || !fab || !drawer) return;
    var clues = [];
    try { clues = JSON.parse(dataEl.textContent || '[]'); } catch (e) { return; }
    if (!clues.length) return;

    var closeBtn = document.getElementById('evClueClose');
    var tray = document.getElementById('evClueTray');
    var pane = document.getElementById('evCluePane');
    var inner = document.getElementById('evCluePaneInner');
    var cEv = document.getElementById('evClueEv');
    var cTitle = document.getElementById('evClueTitle');
    var cDesc = document.getElementById('evClueDesc');
    var cSrc = document.getElementById('evClueSrc');
    var cModes = document.getElementById('evClueModes');

    var cur = 0, mode = 'base', built = false;
    var reticle = document.createElement('div');
    reticle.className = 'ev-clue-reticle';

    function moveReticle(instant) {
      var active = tray.querySelector('.ev-clue-card[aria-current="true"]');
      if (!active) return;
      var pad = 4;
      if (instant) reticle.classList.add('no-anim');
      reticle.style.width = (active.offsetWidth + pad * 2) + 'px';
      reticle.style.height = (active.offsetHeight + pad * 2) + 'px';
      reticle.style.transform = 'translate3d(' + (active.offsetLeft - pad) + 'px,' + (active.offsetTop - pad) + 'px,0)';
      reticle.style.opacity = '1';
      if (instant) {
        void reticle.offsetWidth;
        reticle.classList.remove('no-anim');
      }
    }

    function buildTray() {
      if (built) return;
      built = true;
      tray.innerHTML = clues.map(function(c, i) {
        var num = (i + 1 < 10 ? '0' : '') + (i + 1);
        return '<button class="ev-clue-card" type="button" aria-current="' + (i === cur) + '" data-ci="' + i + '">'
          + '<span class="ev-clue-card-num">' + num + '</span>'
          + '<span class="ev-clue-card-name">' + escapeHtml(c.name) + '</span></button>';
      }).join('');
      tray.appendChild(reticle);
      tray.querySelectorAll('[data-ci]').forEach(function(b) {
        b.addEventListener('click', function() {
          var next = parseInt(b.getAttribute('data-ci'), 10);
          if (next === cur) return;
          cur = next;
          mode = 'base';
          renderClue({ switchClue: true });
        });
      });
    }

    function refLink(label, ref) {
      if (!ref || !ref.url) return '';
      var t = [ref.code, ref.title].filter(Boolean).join(' ');
      return '<span>' + escapeHtml(label) + '：<a href="' + escapeHtml(ref.url) + '">' + escapeHtml(t) + '</a></span>';
    }

    function renderClue(opts) {
      opts = opts || {};
      buildTray();
      tray.querySelectorAll('[data-ci]').forEach(function(b) {
        b.setAttribute('aria-current', String(parseInt(b.getAttribute('data-ci'), 10) === cur));
      });
      moveReticle(Boolean(opts.instant));

      var it = clues[cur];
      cEv.textContent = it.ev || '';
      cTitle.textContent = it.name || '';
      cSrc.innerHTML = refLink('获得', it.obtained) + refLink('揭秘', it.unlocked_in);
      cModes.hidden = !it.unlock;
      cModes.querySelectorAll('button').forEach(function(b) {
        var m = b.getAttribute('data-clue-mode');
        b.setAttribute('aria-pressed', String(m === mode));
        b.onclick = function() {
          if (m === mode) return;
          mode = m;
          renderClue({ scanMode: mode });
        };
      });

      if (opts.switchClue) {
        pane.scrollTop = 0;
        inner.classList.remove('is-switching');
        void inner.offsetWidth;
        inner.classList.add('is-switching');
      }

      cDesc.innerHTML = '';
      if (it.unlock && (opts.scanMode === 'unlock' || opts.scanMode === 'base')) {
        var baseEl = document.createElement('div');
        baseEl.className = 'ev-clue-layer-base';
        baseEl.textContent = it.desc || '';
        var unlockEl = document.createElement('div');
        unlockEl.className = 'ev-clue-layer-unlock ' + (opts.scanMode === 'unlock' ? 'is-reveal' : 'is-conceal');
        unlockEl.textContent = it.unlock;
        var bar = document.createElement('div');
        bar.className = 'ev-clue-scan-bar' + (opts.scanMode === 'base' ? ' is-up' : '');
        cDesc.append(baseEl, unlockEl, bar);
        bar.addEventListener('animationend', function() { bar.remove(); }, { once: true });
        if (opts.scanMode === 'base') {
          unlockEl.addEventListener('animationend', function() { unlockEl.remove(); }, { once: true });
        }
      } else {
        var single = document.createElement('div');
        single.className = 'ev-clue-layer-base';
        single.textContent = (it.unlock && mode === 'unlock') ? it.unlock : (it.desc || '');
        cDesc.appendChild(single);
      }
    }

    function openModal(targetEv) {
      var targetIdx = -1;
      if (targetEv) {
        for (var i = 0; i < clues.length; i++) {
          if (clues[i].ev === targetEv) { targetIdx = i; break; }
        }
      }
      var wasBuilt = built;
      if (targetIdx >= 0) { cur = targetIdx; mode = 'base'; }
      drawer.classList.add('is-open');
      drawer.setAttribute('aria-hidden', 'false');
      fab.setAttribute('aria-expanded', 'true');
      renderClue({ instant: !wasBuilt || targetIdx >= 0, switchClue: targetIdx >= 0 && wasBuilt });
      requestAnimationFrame(function() {
        moveReticle(!wasBuilt || targetIdx >= 0);
        if (targetIdx >= 0) {
          var active = tray.querySelector('.ev-clue-card[aria-current="true"]');
          if (active && typeof active.scrollIntoView === 'function') {
            active.scrollIntoView({ block: 'nearest' });
          }
        }
      });
    }
    function closeModal() {
      drawer.classList.remove('is-open');
      drawer.setAttribute('aria-hidden', 'true');
      fab.setAttribute('aria-expanded', 'false');
    }

    fab.addEventListener('click', function() {
      if (drawer.classList.contains('is-open')) closeModal(); else openModal();
    });
    document.addEventListener('click', function(e) {
      var btn = e.target.closest('.ev-got-link[data-ev]');
      if (!btn) return;
      openModal(btn.getAttribute('data-ev'));
    });
    if (closeBtn) closeBtn.addEventListener('click', closeModal);
    drawer.addEventListener('click', function(e) { if (e.target === drawer) closeModal(); });
    window.addEventListener('keydown', function(e) {
      if (e.key === 'Escape' && drawer.classList.contains('is-open')) closeModal();
    });
    window.addEventListener('resize', function() {
      if (drawer.classList.contains('is-open')) moveReticle(true);
    });
  })();
})();
"""
