/* 网盘资源库 · 留言板前端
 * 依赖 window.GB_CONFIG = { url, key }（Supabase 项目地址 + anon key）
 * 未配置时只显示「留言板待启用」，不报错。
 */
(function () {
  var CFG = window.GB_CONFIG || {};
  var root = document.getElementById('gb');
  if (!root) return;

  var enabled = !!(CFG.url && CFG.key);
  var state = { list: [], replyTo: null, busy: false };

  // ---------- 客户端预检（服务端还有 SQL 触发器兜底） ----------
  var BAD_PATTERNS = [
    /https?:\/\//i, /www\./i, /\b[a-z0-9-]+\.(com|cn|net|org|xyz|top|icu|cc)\b/i,
    /pan\.(quark|baidu|xunlei)\.cn/i, /t\.me\//i,
    /(加(我|群|微信|vx|v信)|微信号|公众号|qq群|扣扣群|私聊|引流|代理|返利|刷单|代刷)/i
  ];

  function checkText(text) {
    var t = (text || '').trim();
    if (t.length < 2) return '内容太短';
    if (t.length > 500) return '最多 500 字';
    for (var i = 0; i < BAD_PATTERNS.length; i++) if (BAD_PATTERNS[i].test(t)) return '不能包含链接、联系方式或引流内容';
    var uniq = {};
    t.replace(/\s/g, '').split('').forEach(function (c) { uniq[c] = 1; });
    if (Object.keys(uniq).length < 4) return '内容过于重复';
    var digits = (t.match(/\d{5,}/g) || []);
    if (digits.length) return '不能包含长串数字/联系方式';
    return null;
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function api(path, opts) {
    return fetch(CFG.url.replace(/\/$/, '') + '/rest/v1/' + path, Object.assign({
      headers: {
        apikey: CFG.key,
        Authorization: 'Bearer ' + CFG.key,
        'Content-Type': 'application/json',
        Prefer: 'return=minimal'
      }
    }, opts || {}));
  }

  // ---------- 渲染 ----------
  function render() {
    var html = [];
    html.push(
      '<div class="gb-head"><b>留言板</b>' +
      '<span class="gb-note">留言经审核后显示 · 禁止广告/引流/重复内容</span></div>'
    );
    if (!enabled) {
      html.push('<div class="gb-off">留言板待启用：管理员填入 Supabase 配置后自动开启。</div>');
      root.innerHTML = html.join('');
      return;
    }
    html.push(
      '<form id="gb-form" class="gb-form">' +
      '  <div class="gb-row">' +
      '    <input id="gb-name" maxlength="20" placeholder="昵称（1-20 字）" autocomplete="off">' +
      '    <input id="gb-contact" maxlength="60" placeholder="联系方式（选填，不公开）" autocomplete="off">' +
      '  </div>' +
      '  <textarea id="gb-text" maxlength="500" rows="3" placeholder="说点什么…（2-500 字，不能带链接/联系方式）"></textarea>' +
      '  <div class="gb-actions"><span id="gb-tip" class="gb-tip"></span>' +
      '  <button type="submit" id="gb-send">提交审核</button></div>' +
      '</form>'
    );
    if (!state.list.length) {
      html.push('<div class="gb-empty">还没有留言，来抢个沙发。</div>');
    } else {
      html.push('<div class="gb-list">');
      state.list.forEach(function (c) {
        html.push('<div class="gb-item"><div class="gb-nick">' + esc(c.nickname) +
          '<span class="gb-time">' + esc((c.created_at || '').slice(0, 10)) + '</span></div>' +
          '<div class="gb-body">' + esc(c.content) + '</div>' +
          '<a class="gb-reply" data-id="' + c.id + '" data-nick="' + esc(c.nickname) + '" href="javascript:void(0)">回复</a>');
        (c.replies || []).forEach(function (r) {
          html.push('<div class="gb-sub"><b>' + esc(r.nickname) + '</b>：' + esc(r.content) + '</div>');
        });
        html.push('</div>');
      });
      html.push('</div>');
    }
    root.innerHTML = html.join('');

    var form = document.getElementById('gb-form');
    form.addEventListener('submit', onSubmit);
    root.querySelectorAll('.gb-reply').forEach(function (a) {
      a.addEventListener('click', function () {
        state.replyTo = { id: Number(a.dataset.id), nick: a.dataset.nick };
        var ta = document.getElementById('gb-text');
        ta.focus();
        document.getElementById('gb-tip').textContent = '回复 @' + a.dataset.nick + '（点「取消回复」可退出）';
      });
    });
  }

  function onSubmit(e) {
    e.preventDefault();
    if (state.busy) return;
    var name = document.getElementById('gb-name').value.trim();
    var text = document.getElementById('gb-text').value.trim();
    var contact = document.getElementById('gb-contact').value.trim();
    var tip = document.getElementById('gb-tip');

    if (name.length < 1) { tip.textContent = '请填昵称'; return; }
    var err = checkText(text);
    if (err) { tip.textContent = err; return; }

    state.busy = true;
    tip.textContent = '提交中…';
    api('guestbook', {
      method: 'POST',
      body: JSON.stringify({
        nickname: name,
        content: state.replyTo ? ('回复 @' + state.replyTo.nick + '：' + text) : text,
        contact: contact || null,
        parent_id: state.replyTo ? state.replyTo.id : null
      })
    }).then(function (r) {
      state.busy = false;
      if (r.ok) {
        tip.textContent = '已提交，审核通过后会显示';
        document.getElementById('gb-text').value = '';
        state.replyTo = null;
      } else {
        return r.text().then(function (t) {
          var msg = '提交失败';
          try { var j = JSON.parse(t); msg = j.message || j.hint || msg; } catch (e2) {}
          tip.textContent = msg;
        });
      }
    }).catch(function () {
      state.busy = false;
      tip.textContent = '网络错误，稍后再试';
    });
  }

  function load() {
    if (!enabled) { render(); return; }
    api('guestbook?select=id,nickname,content,parent_id,created_at&approved=eq.true&deleted=eq.false&order=created_at.desc&limit=100')
      .then(function (r) { return r.ok ? r.json() : []; })
      .then(function (rows) {
        var tops = [], byId = {};
        rows.forEach(function (r) { if (!r.parent_id) { r.replies = []; tops.push(r); byId[r.id] = r; } });
        rows.forEach(function (r) { if (r.parent_id && byId[r.parent_id]) byId[r.parent_id].replies.push(r); });
        state.list = tops;
        render();
      })
      .catch(function () { state.list = []; render(); });
  }

  load();
})();
