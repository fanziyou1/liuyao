/**
 * 六爻占卜前端交互（原生 JS，无框架）。
 *
 * - 首页：摇卦（服务端随机 → 前端铜钱动画逐爻揭示）、手动录卦；
 * - 卦象页：AI 解读异步加载 + 降级提示 + 重新生成（force）；
 * - 全部 fetch 走 /api/divinations*，统一 {code, data, message} 响应。
 */
(function () {
  'use strict';

  var YAO_LABELS = { 9: '老阳 ○', 7: '少阳 ⚊', 8: '少阴 ⚋', 6: '老阴 ✕' };

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

  function escapeHtml(text) {
    var div = document.createElement('div');
    div.textContent = text == null ? '' : String(text);
    return div.innerHTML;
  }

  function sleep(ms) { return new Promise(function (resolve) { setTimeout(resolve, ms); }); }

  /** 统一 API 调用：解包 {code, data, message}，非 0 code 或非 2xx 抛错 */
  async function api(method, url, body) {
    var options = { method: method, headers: { 'Content-Type': 'application/json' } };
    if (body !== undefined) options.body = JSON.stringify(body);
    var resp = await fetch(url, options);
    var payload = null;
    try { payload = await resp.json(); } catch (e) { payload = null; }
    if (!resp.ok) {
      var msg = payload && payload.detail ? payload.detail : ('HTTP ' + resp.status);
      throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg));
    }
    if (payload && payload.code !== 0) {
      throw new Error(payload.message || '请求失败');
    }
    return payload ? payload.data : null;
  }

  // =====================================================================
  // 首页：起卦
  // =====================================================================
  function initIndexPage() {
    var castPanel = $('#cast-panel');
    var manualPanel = $('#manual-panel');
    if (!castPanel || !manualPanel) return;

    var mode = 'cast';
    var questionInput = $('#question');

    $all('#mode-tabs .tab').forEach(function (tab) {
      tab.addEventListener('click', function () {
        mode = tab.getAttribute('data-mode');
        $all('#mode-tabs .tab').forEach(function (t) { t.classList.remove('active'); });
        tab.classList.add('active');
        castPanel.hidden = mode !== 'cast';
        manualPanel.hidden = mode !== 'manual';
      });
    });

    function showError(message) {
      var box = $('#form-error');
      box.textContent = message;
      box.hidden = false;
    }
    function clearError() { $('#form-error').hidden = true; }

    // ---------------- 摇卦 ----------------
    var coins = $all('#coins .coin');
    var progress = $('#cast-progress');
    var btnCast = $('#btn-cast');
    var casting = false;

    function resetSlots() {
      $all('#yao-slots .yao-result').forEach(function (el) { el.innerHTML = ''; });
      progress.textContent = '';
    }

    async function animateRound(round) {
      // 掷一次三枚铜钱：翻转动画 + 随机字/面
      coins.forEach(function (coin) { coin.classList.add('flipping'); });
      progress.textContent = '第 ' + round + ' 次摇卦中…';
      await sleep(700);
      coins.forEach(function (coin) { coin.classList.remove('flipping'); });
      // 动画面为装饰，真实爻值以服务端返回为准
      coins.forEach(function (coin) {
        $('.coin-face', coin).textContent = Math.random() < 0.5 ? '背' : '字';
      });
    }

    function fillSlot(index, value) {
      var slot = $('#yao-slots .yao-result[data-index="' + index + '"]');
      if (slot) {
        slot.innerHTML =
          '<span class="tag">' + escapeHtml(YAO_LABELS[value] || value) + '</span>';
      }
    }

    btnCast.addEventListener('click', async function () {
      if (casting) return;
      casting = true;
      btnCast.disabled = true;
      clearError();
      resetSlots();
      try {
        // 1. 服务端摇卦（随机在服务端生成，动画为揭示式）
        var data = await api('POST', '/api/divinations', {
          method: 'cast',
          question: questionInput.value.trim()
        });
        var rawYaos = data.chart.raw_yaos; // index0 = 初爻
        // 2. 从初爻到上爻逐爻动画揭示（自下而上）
        for (var i = 0; i < 6; i++) {
          await animateRound(i + 1);
          fillSlot(i, rawYaos[i]);
          progress.textContent = '第 ' + (i + 1) + ' 爻：' + (YAO_LABELS[rawYaos[i]] || rawYaos[i]);
          await sleep(220);
        }
        progress.textContent = '成卦：' + data.chart.original.name +
          (data.chart.changed ? ' → ' + data.chart.changed.name : '（静卦）');
        await sleep(900);
        window.location.href = '/divinations/' + data.id;
      } catch (err) {
        showError('摇卦失败：' + err.message);
        casting = false;
        btnCast.disabled = false;
      }
    });

    // ---------------- 手动录卦 ----------------
    $('#btn-manual').addEventListener('click', async function () {
      clearError();
      var selects = $all('#manual-yaos select');
      var yaos = [0, 0, 0, 0, 0, 0];
      selects.forEach(function (sel) {
        yaos[parseInt(sel.getAttribute('data-index'), 10)] = parseInt(sel.value, 10);
      });
      try {
        var data = await api('POST', '/api/divinations', {
          method: 'manual',
          question: questionInput.value.trim(),
          yaos: yaos
        });
        window.location.href = '/divinations/' + data.id;
      } catch (err) {
        showError('提交失败：' + err.message);
      }
    });
  }

  // =====================================================================
  // 卦象页：AI 解读
  // =====================================================================
  function renderInterpretation(container, interp) {
    var html = '';
    if (interp.degraded) {
      html += '<div class="degraded-banner">⚠ 当前为降级解读（AI 服务不可用或输出异常），仅供参考。</div>';
    }
    html += '<div class="interp-section"><h4>卦象总述</h4><p>' +
      escapeHtml(interp.summary) + '</p></div>';
    html += '<div class="interp-section"><h4>用神分析</h4><p>' +
      escapeHtml(interp.yongshen_analysis) + '</p></div>';
    html += '<div class="interp-section"><h4>旺衰判断</h4><p>' +
      escapeHtml(interp.wangshuai) + '</p></div>';
    if (interp.dimensions && interp.dimensions.length) {
      html += '<div class="interp-section"><h4>分维度断语</h4><ul class="dimension-list">';
      interp.dimensions.forEach(function (d) {
        html += '<li><span class="dim-name">[' + escapeHtml(d.dimension) + ']</span>' +
          escapeHtml(d.verdict) + '</li>';
      });
      html += '</ul></div>';
    }
    if (interp.advice && interp.advice.length) {
      html += '<div class="interp-section"><h4>建议</h4><ol class="advice-list">';
      interp.advice.forEach(function (a) {
        html += '<li>' + escapeHtml(a) + '</li>';
      });
      html += '</ol></div>';
    }
    html += '<div class="interp-source">来源：' +
      escapeHtml(interp.source === 'ai' ? 'AI 模型 ' + (interp.model || '') : '规则引擎降级（' + (interp.model || '') + '）') +
      '</div>';
    container.innerHTML = html;
  }

  function initChartPage() {
    var btnInterpret = $('#btn-interpret');
    if (!btnInterpret) return;

    var divinationId = parseInt(btnInterpret.getAttribute('data-divination-id'), 10);
    var btnRegenerate = $('#btn-regenerate');
    var busy = false;

    function ensureBody() {
      var placeholder = $('#interpretation-placeholder');
      if (placeholder) placeholder.remove();
      var body = $('#interpretation-body');
      if (!body) {
        body = document.createElement('div');
        body.id = 'interpretation-body';
        $('#interpretation-area').appendChild(body);
      }
      return body;
    }

    async function runInterpret(force) {
      if (busy) return;
      busy = true;
      btnInterpret.disabled = true;
      btnRegenerate.disabled = true;
      var body = ensureBody();
      body.innerHTML = '<p class="loading">正在生成解读，请稍候（最长约 90 秒）…</p>';
      try {
        var data = await api('POST',
          '/api/divinations/' + divinationId + '/interpret?force=' + (force ? 'true' : 'false'));
        renderInterpretation(body, data.interpretation);
        btnRegenerate.hidden = false;
        if (force) {
          // 重新生成后旧解读已归档，拉取最新详情刷新历史版本区
          try {
            var latest = await api('GET', '/api/divinations/' + divinationId);
            renderInterpretationHistory(latest.interpretation_history || []);
          } catch (e) { /* 刷新失败不影响主流程 */ }
        }
      } catch (err) {
        body.innerHTML = '<div class="degraded-banner">解读请求失败：' +
          escapeHtml(err.message) + '</div>' +
          '<p class="hint">可稍后重试；排盘数据不受影响。</p>';
      } finally {
        busy = false;
        btnInterpret.disabled = false;
        btnRegenerate.disabled = false;
        btnInterpret.textContent = 'AI 解读';
      }
    }

    btnInterpret.addEventListener('click', function () { runInterpret(false); });
    if (btnRegenerate) {
      btnRegenerate.addEventListener('click', function () { runInterpret(true); });
    }

    // 已有解读：直接由嵌入的 chart-data 渲染（无需再次请求）
    var dataEl = $('#chart-data');
    if (dataEl) {
      try {
        var detail = JSON.parse(dataEl.textContent);
        if (detail && detail.interpretation) {
          var body = ensureBody();
          renderInterpretation(body, detail.interpretation);
          btnRegenerate.hidden = false;
          btnInterpret.textContent = '查看解读';
        }
        renderInterpretationHistory(detail && detail.interpretation_history || []);
      } catch (e) { /* 嵌入数据异常时忽略，等用户手动点击 */ }
    }
  }

  // 渲染历次归档的旧解读（重新生成前的版本），折叠展示
  function renderInterpretationHistory(history) {
    var container = $('#interpretation-history');
    if (!container || !history || !history.length) return;
    var html = '<h4>历史版本（' + history.length + '）</h4>';
    history.forEach(function (item, idx) {
      var interp = item.interpretation;
      if (!interp) return;
      var when = (item.archived_at || '').slice(0, 19).replace('T', ' ');
      var label = item.source === 'ai' ? 'AI 解读' : '降级解读';
      html += '<details class="interp-history-item"><summary>第 ' +
        (history.length - idx) + ' 版 · ' + label +
        (when ? ' · ' + when : '') + '（点击展开）</summary>' +
        '<div class="interp-history-body"></div></details>';
    });
    container.innerHTML = html;
    var bodies = container.querySelectorAll('.interp-history-body');
    history.forEach(function (item, idx) {
      if (bodies[idx] && item.interpretation) {
        renderInterpretation(bodies[idx], item.interpretation);
      }
    });
  }

  // =====================================================================
  // 六十四卦查询页：卦名搜索 + 手画六爻查询
  // =====================================================================
  function yaoSymbolHtml(isYin) {
    return isYin
      ? '<span class="yin-line"><i></i><i></i></span>'
      : '<span class="yang-line"></span>';
  }

  function renderHexagramDetail(detail) {
    var card = $('#hexa-detail-card');
    card.hidden = false;
    $('#hexa-detail-title').textContent = detail.name + '（第 ' + detail.kingwen_no + ' 卦）';
    var meta = detail.upper_trigram + '上 ' + detail.lower_trigram + '下 · ' +
      detail.palace + '宫（' + detail.palace_element + '） · 世爻' + detail.shi_pos + ' 应爻' + detail.ying_pos;
    $('#hexa-detail-meta').textContent = meta;
    $('#hexa-detail-guaci').textContent = detail.guaci
      ? '《周易》卦辞：' + detail.guaci : '';
    var html = '';
    for (var i = 5; i >= 0; i--) {  // 上爻在最上
      var yao = detail.yaos[i];
      html += '<div class="yao-row' + (yao.is_shi ? ' shi' : '') + (yao.is_ying ? ' ying' : '') + '">' +
        '<span class="liushen"></span>' +
        '<span class="liuqin">' + escapeHtml(yao.liuqin) + '</span>' +
        '<span class="ganzhi">' + escapeHtml(yao.stem + yao.branch) + '</span>' +
        '<span class="mark">' + (yao.is_shi ? '世' : (yao.is_ying ? '应' : '&nbsp;')) + '</span>' +
        '<span class="yao-symbol">' + yaoSymbolHtml(yao.yao_type === 8 || yao.yao_type === 6) + '</span>' +
        '<span class="moving-mark">&nbsp;</span>' +
        '</div>';
    }
    $('#hexa-detail-lines').innerHTML = html;
    card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }

  function initHexagramsPage() {
    var searchPanel = $('#hexa-search-panel');
    var drawPanel = $('#hexa-draw-panel');
    if (!searchPanel || !drawPanel) return;

    function showError(message) {
      var box = $('#hexa-error');
      box.textContent = message;
      box.hidden = false;
    }
    function clearError() { $('#hexa-error').hidden = true; }

    // ---------------- Tab 切换 ----------------
    $all('#hexa-tabs .tab').forEach(function (tab) {
      tab.addEventListener('click', function () {
        $all('#hexa-tabs .tab').forEach(function (t) { t.classList.remove('active'); });
        tab.classList.add('active');
        searchPanel.hidden = tab.getAttribute('data-mode') !== 'search';
        drawPanel.hidden = tab.getAttribute('data-mode') !== 'draw';
      });
    });

    // ---------------- 卦名搜索 ----------------
    async function runSearch() {
      clearError();
      var box = $('#hexa-results');
      box.innerHTML = '<p class="hint">查询中…</p>';
      try {
        var data = await api('GET', '/api/hexagrams?q=' +
          encodeURIComponent($('#hexa-query').value.trim()));
        if (!data.total) {
          box.innerHTML = '<p class="hint">没有找到匹配的卦，换个关键词试试（如「天」「泽」「既济」）。</p>';
          return;
        }
        var html = '<p class="hint">共 ' + data.total + ' 卦：</p><div class="hexa-grid">';
        data.items.forEach(function (item) {
          var mini = '';
          for (var i = 5; i >= 0; i--) { mini += yaoSymbolHtml(!item.lines[i]); }
          html += '<button type="button" class="hexa-card" data-no="' + item.kingwen_no + '">' +
            '<span class="hexa-name">' + escapeHtml(item.name) + '</span>' +
            '<span class="hexa-mini">' + mini + '</span>' +
            '<span class="hexa-palace">' + escapeHtml(item.palace + '宫·' + item.palace_element) + '</span>' +
            '</button>';
        });
        box.innerHTML = html + '</div>';
        // 点击卡片加载详情
        $all('.hexa-card', box).forEach(function (cardEl) {
          cardEl.addEventListener('click', async function () {
            try {
              var detail = await api('GET', '/api/hexagrams/' + cardEl.getAttribute('data-no'));
              renderHexagramDetail(detail);
            } catch (err) { showError('加载卦象失败：' + err.message); }
          });
        });
      } catch (err) {
        box.innerHTML = '';
        showError('搜索失败：' + err.message);
      }
    }

    $('#btn-hexa-search').addEventListener('click', runSearch);
    $('#hexa-query').addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); runSearch(); }
    });

    // ---------------- 画爻查询 ----------------
    var drawLines = [1, 1, 1, 1, 1, 1];  // index0=初爻，默认全阳

    function paintDrawRows() {
      $all('#draw-yaos .draw-row').forEach(function (row) {
        var idx = parseInt(row.getAttribute('data-index'), 10);
        $('.draw-symbol', row).innerHTML = yaoSymbolHtml(!drawLines[idx]);
        row.classList.toggle('is-yin', !drawLines[idx]);
      });
    }

    $all('#draw-yaos .draw-row').forEach(function (row) {
      row.addEventListener('click', function () {
        var idx = parseInt(row.getAttribute('data-index'), 10);
        drawLines[idx] = drawLines[idx] ? 0 : 1;
        paintDrawRows();
      });
    });

    $('#btn-draw-lookup').addEventListener('click', async function () {
      clearError();
      try {
        var detail = await api('GET', '/api/hexagrams/lookup?lines=' + drawLines.join(','));
        renderHexagramDetail(detail);
      } catch (err) {
        showError('查询失败：' + err.message);
      }
    });

    $('#btn-draw-reset').addEventListener('click', function () {
      drawLines = [1, 1, 1, 1, 1, 1];
      paintDrawRows();
      clearError();
    });

    paintDrawRows();
    // 进入页面默认列出全部六十四卦
    runSearch();
  }

  // =====================================================================
  // 登录/注册页 & 顶栏登出
  // =====================================================================
  function initAuthPage() {
    var form = $('#auth-form');
    if (!form) return;

    var mode = 'login';
    var tabs = $all('#auth-tabs .tab');
    var submitBtn = $('#btn-auth-submit');

    tabs.forEach(function (tab) {
      tab.addEventListener('click', function () {
        mode = tab.getAttribute('data-mode');
        tabs.forEach(function (t) { t.classList.remove('active'); });
        tab.classList.add('active');
        submitBtn.textContent = mode === 'login' ? '登录' : '注册并登录';
        $('#auth-error').hidden = true;
      });
    });

    form.addEventListener('submit', async function (event) {
      event.preventDefault();
      var errorBox = $('#auth-error');
      errorBox.hidden = true;
      submitBtn.disabled = true;
      try {
        var body = {
          username: $('#auth-username').value.trim(),
          password: $('#auth-password').value
        };
        // 统一 API 响应包裹外，认证失败为 4xx + detail
        var resp = await fetch('/api/auth/' + mode, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body)
        });
        var payload = null;
        try { payload = await resp.json(); } catch (e) { payload = null; }
        if (!resp.ok) {
          var msg = payload && payload.detail ? payload.detail : ('HTTP ' + resp.status);
          throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg));
        }
        // 登录成功：回跳记住的地址，否则进首页
        var next = '/';
        var match = document.cookie.match(/(?:^|;\s*)login_next=([^;]+)/);
        if (match) {
          try { next = decodeURIComponent(match[1]); } catch (e) { next = '/'; }
          document.cookie = 'login_next=; Max-Age=0; path=/';
        }
        window.location.href = next;
      } catch (err) {
        errorBox.textContent = err.message;
        errorBox.hidden = false;
        submitBtn.disabled = false;
      }
    });
  }

  function initLogout() {
    var btn = $('#btn-logout');
    if (!btn) return;
    btn.addEventListener('click', async function () {
      try {
        await fetch('/api/auth/logout', { method: 'POST' });
      } catch (e) { /* 网络异常也照样跳登录页 */ }
      window.location.href = '/login';
    });
  }

  // =====================================================================
  // 启动
  // =====================================================================
  document.addEventListener('DOMContentLoaded', function () {
    initIndexPage();
    initChartPage();
    initHexagramsPage();
    initAuthPage();
    initLogout();
  });
})();
