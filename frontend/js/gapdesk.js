/* 预写重放台 · 缺口账册四面同锁共享件。
 * 所有页面只消费 GET /api/gap-board 的同一份锁态；写动作走 gap_ledger 同一服务。
 * 约定：缺口槽行内只允许出现缺口徽（gap-open），缺口未补时绝不渲染可钉/可装徽。
 */
(function () {
  const GAP_BADGE_OPEN = '<span class="gap-badge gap-open" data-gap-state="缺口">缺口·空槽</span>';
  const GAP_BADGE_CLOSED = '<span class="gap-badge gap-closed" data-gap-state="已补">已补·齐套</span>';

  const GapDesk = {
    board: null,
    views: [],
    hooks: [],
    fixturesPromise: null,
    // 卡片内联结果（钉附/放行/评估）在 board 回流重绘后仍需保留，不能被空 <pre> 覆盖。
    cardResults: { pin: null, release: null },

    currentUser() {
      return (window.WR && WR.user) || null;
    },
    isWriter() {
      const u = this.currentUser();
      return !u || u.role === "dispatcher";
    },

    async fetchBoard() {
      const b = await WR.get("/api/gap-board");
      this.setBoard(b);
      return b;
    },
    setBoard(board) {
      this.board = board;
      this.views.forEach((fn) => {
        try { fn(board); } catch (err) { console.error("gap view render failed", err); }
      });
    },
    onChanged(fn) { this.hooks.push(fn); },
    async afterMutation() {
      try { await this.fetchBoard(); } catch (err) { /* 锁态刷新失败由各页刷新兜底 */ }
      for (const fn of this.hooks) {
        try { await fn(); } catch (err) { console.error("gap changed hook failed", err); }
      }
    },
    fixtures() {
      if (!this.fixturesPromise) {
        this.fixturesPromise = WR.get("/api/wal/gap-fixtures").catch((err) => {
          this.fixturesPromise = null;
          throw err;
        });
      }
      return this.fixturesPromise;
    },
    setFixtures(fx) {
      if (fx && fx.gap_hex) this.fixturesPromise = Promise.resolve(fx);
    },

    async call(url, body) {
      const r = await fetch(url, {
        method: "POST",
        credentials: "same-origin",
        headers: WR.headers({ "Content-Type": "application/json" }),
        body: JSON.stringify(body || {})
      });
      const data = await r.json().catch(() => ({}));
      return { status: r.status, data };
    },

    esc(v) {
      return String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
      }[c]));
    },

    slotBadge(slot) {
      if (slot.status === "缺口") {
        return '<span class="gap-badge gap-open" data-gap-state="缺口" data-gap-key="' + this.esc(slot.gap_key) + '">'
          + "缺口·空槽 " + this.esc((slot.missing_lsns || []).join("、")) + "</span>";
      }
      return GAP_BADGE_CLOSED;
    },

    lockBanner(board) {
      if (!board.locked) {
        return '<div class="gap-lock-banner gap-lock-ok" data-gap-lock="open">'
          + '<span class="gap-badge gap-closed">齐套·解锁</span> '
          + "缺口已全部补齐：崩溃重放可安装、检查点可钉附、复原校验可放行。</div>";
      }
      return '<div class="gap-lock-banner gap-lock-bad" data-gap-lock="locked" data-gap-reject>'
        + '<span class="gap-badge gap-open">四面同锁·缺口未补</span> '
        + this.esc(board.reason || "存在日志号缺口") + "</div>";
    },

    edgeChips(slot) {
      const labels = { replay: "重放", ledger: "账册", checkpoint: "检查点", verify: "校验" };
      return (slot.edges || []).map((e) => {
        const isLock = e.state === "锁定" || e.state === "缺口";
        const cls = isLock ? "gap-edge locked" : (e.state === "一致" ? "gap-edge ok" : "gap-edge");
        return '<span class="' + cls + '" data-edge-surface="' + e.surface + '">'
          + (labels[e.surface] || e.surface) + "·" + this.esc(e.state) + "</span>";
      }).join(" ");
    },

    renderLedger(el, board) {
      if (!el) return;
      const b = board || this.board;
      if (!b) { el.innerHTML = '<p class="muted">缺口账册加载中…</p>'; return; }
      const writer = this.isWriter();
      const rows = (b.slots || []).map((s) => {
        const open = s.status === "缺口";
        const missing = (s.missing_lsns || []).join("、");
        const replayEdge = (s.edges || []).find((e) => e.surface === "replay");
        const replayInstalled = replayEdge && replayEdge.state === "一致";
        const installBtn = open
          ? '<button type="button" class="gap-btn gap-btn-deny" data-gap-action="install-row" data-gap-key="' + this.esc(s.gap_key) + '"'
            + (writer ? "" : " disabled") + ' title="把空槽段送进重放（缺口未补会被拒）">送进重放</button>'
          : (replayInstalled
              ? '<span class="gap-done" data-gap-replay-done>重放主行已入账</span>'
              : '<button type="button" class="gap-btn gap-btn-ready" data-gap-action="install-filled-row" data-gap-key="' + this.esc(s.gap_key) + '"'
                + (writer ? "" : " disabled") + ' title="缺口已补齐，安装齐套链到重放">安装齐套链</button>');
        const fillBtn = open
          ? '<button type="button" class="gap-btn gap-btn-fill" data-gap-action="fill-row" data-gap-key="' + this.esc(s.gap_key) + '"'
            + (writer ? "" : " disabled") + '>补齐缺槽</button>'
          : '<span class="muted">已补齐</span>';
        return '<tr class="gap-slot-row ' + (open ? "is-open" : "is-closed") + '" data-gap-slot data-gap-key="' + this.esc(s.gap_key) + '" data-gap-missing="' + this.esc(missing) + '">'
          + "<td>" + this.esc(s.gap_no) + '</td>'
          + "<td>" + this.esc(s.seg_no || "日志链") + "</td>"
          + '<td class="gap-lsn">空槽 ' + this.esc(missing) + "</td>"
          + "<td>" + this.esc(s.prev_lsn) + " → " + this.esc(s.next_lsn) + "</td>"
          + "<td>" + this.slotBadge(s) + '</td>'
          + '<td class="gap-edges">' + this.edgeChips(s) + "</td>"
          + '<td class="gap-actions">' + installBtn + fillBtn + "</td>"
          + "</tr>";
      }).join("");
      el.innerHTML = this.lockBanner(b)
        + '<div class="gap-table-wrap"><table class="gap-table"><thead><tr>'
        + "<th>缺口号</th><th>段</th><th>空槽</th><th>日志号区间</th><th>缺口徽</th><th>账边</th><th>写口</th>"
        + "</tr></thead><tbody>"
        + (rows || '<tr><td colspan="7" class="muted">账册暂无缺口槽</td></tr>')
        + "</tbody></table></div>"
        + '<p class="muted gap-hint">口径：缺口未补前，槽位只标缺口空槽；补齐且链连续后，重放列表与检查点附页才改可安装/可钉。缺口徽与可装徽不会并写。</p>';
    },

    mountLedger(el) {
      const fn = (b) => this.renderLedger(el, b);
      this.views.push(fn);
      if (this.board) fn(this.board);
    },

    /* 崩溃重放页顶部“缺口链安装”卡的页级徽与安装钮：与账册同一份 board 联动，
       缺口未补只显红徽/拒装样式；补齐后翻绿为“齐套·可安装”，不与缺口徽并写。 */
    syncReplayPort(b) {
      const badge = document.getElementById("gap-page-lock");
      const btn = document.getElementById("btn-install-gap");
      if (!badge && !btn) return;
      const board = b || this.board;
      const open = !!(board && board.locked);
      const missing = ((board && board.slots) || [])
        .filter((s) => s.status === "缺口")
        .reduce((acc, s) => acc.concat(s.missing_lsns || []), []);
      const writer = this.isWriter();
      if (badge) {
        badge.className = "gap-badge " + (open ? "gap-open" : "gap-closed");
        badge.setAttribute("data-gap-page-lock", open ? "locked" : "ready");
        badge.textContent = open
          ? "缺口未补·空槽 " + (missing.length ? missing.join("、") : "?")
          : "齐套·可安装";
      }
      if (btn) {
        btn.classList.remove("gap-btn-deny", "gap-btn-ready", "pin-ready-btn", "pin-locked");
        btn.classList.add(open ? "gap-btn-deny" : "gap-btn-ready");
        btn.disabled = !writer;
        btn.textContent = open ? "安装缺口段到重放" : "安装齐套链到重放";
      }
    },
    mountReplayPort() {
      const fn = (b) => this.syncReplayPort(b);
      this.views.push(fn);
      if (this.board) fn(this.board);
    },

    renderPinCard(el, board) {
      if (!el) return;
      const b = board || this.board;
      if (!b) { el.innerHTML = '<p class="muted">缺口锁态加载中…</p>'; return; }
      const writer = this.isWriter();
      const open = b.locked;
      const slots = (b.slots || []).map((s) =>
        '<div class="gap-pin-slot ' + (s.status === "缺口" ? "is-open" : "is-closed") + '" data-gap-key="' + this.esc(s.gap_key) + '">'
        + this.slotBadge(s) + ' <span class="muted">' + this.esc(s.reason || "") + "</span></div>").join("");
      const badge = open
        ? '<span class="gap-badge gap-open" data-gap-pin-state="locked">缺口未补·不可钉</span>'
        : '<span class="gap-badge pin-ready" data-gap-pin-state="ready">齐套·可钉</span>';
      el.innerHTML =
        '<div class="gap-card-head"><h3>缺口钉附锁</h3>' + badge + "</div>"
        + '<p class="muted" data-gap-pin-reason>' + this.esc(open ? b.reason : "缺口已补齐，检查点钉附齐套，可执行钉附。") + "</p>"
        + '<div class="gap-pin-slots">' + slots + "</div>"
        + '<div class="row gap-card-actions">'
        + '<button type="button" class="gap-btn" data-gap-action="pin-assess"' + (writer ? "" : " disabled") + ">齐套检查</button>"
        + '<button type="button" class="gap-btn gap-btn-pin ' + (open ? "pin-locked" : "pin-ready-btn") + '" id="btn-gap-pin" data-gap-action="pin-execute"'
        + (open || !writer ? " disabled" : "") + ">" + (open ? "钉附被缺口锁住" : "执行钉附（齐套可钉）") + "</button>"
        + "</div>"
        + '<pre class="mono gap-result" data-gap-pin-result></pre>';
      const pinOut = el.querySelector("[data-gap-pin-result]");
      if (pinOut && this.cardResults.pin != null) {
        pinOut.textContent = JSON.stringify(this.cardResults.pin, null, 2);
      }
    },
    mountPinCard(el) {
      const fn = (b) => this.renderPinCard(el, b);
      this.views.push(fn);
      if (this.board) fn(this.board);
    },

    renderReleaseCard(el, board) {
      if (!el) return;
      const b = board || this.board;
      if (!b) { el.innerHTML = '<p class="muted">缺口锁态加载中…</p>'; return; }
      const writer = this.isWriter();
      const open = b.locked;
      const badge = open
        ? '<span class="gap-badge gap-open" data-gap-release-state="locked">缺口未补·不放行</span>'
        : '<span class="gap-badge gap-closed" data-gap-release-state="ready">齐套·可放行</span>';
      el.innerHTML =
        '<div class="gap-card-head"><h3>复原校验放行卡</h3>' + badge + "</div>"
        + '<p class="muted" data-gap-release-reason>' + this.esc(open ? b.reason : "日志链齐套，复原校验可以放行安装。") + "</p>"
        + '<div class="row gap-card-actions">'
        + '<button type="button" class="gap-btn gap-btn-release ' + (open ? "release-locked" : "release-ready") + '" id="btn-gap-release" data-gap-action="release"'
        + (open || !writer ? " disabled" : "") + ">放行安装</button>"
        + "</div>"
        + '<pre class="mono gap-result" data-gap-release-result></pre>';
      const relOut = el.querySelector("[data-gap-release-result]");
      if (relOut && this.cardResults.release != null) {
        relOut.textContent = JSON.stringify(this.cardResults.release, null, 2);
      }
    },
    mountReleaseCard(el) {
      const fn = (b) => this.renderReleaseCard(el, b);
      this.views.push(fn);
      if (this.board) fn(this.board);
    },

    showInline(rootSelector, attr, data, ok) {
      const box = document.querySelector(rootSelector);
      if (!box) return;
      box.classList.remove("hidden");
      box.classList.toggle("err", !ok);
      box.textContent = (data && (data.reason || data.error)) || (ok ? "操作完成" : "操作被拒绝");
    },

    async handleAction(action, btn) {
      const key = btn.dataset.gapKey || "";
      try {
        if (action === "install-row") {
          const fx = await this.fixtures();
          const { status, data } = await this.call("/api/replays/install", { hex: fx.gap_hex, gap_key: key });
          this.reportAction("gap-reject-box", data, status);
          WR.flash(data.reason || data.error || (data.accepted ? "已安装" : "安装被缺口锁定"), !data.accepted);
          await this.afterMutation();
        } else if (action === "fill-row") {
          const fx = await this.fixtures();
          const slot = (this.board.slots || []).find((s) => s.gap_key === key) || {};
          const { status, data } = await this.call("/api/gaps/fill", {
            gap_key: key, hex: fx.filled_hex, seg_no: slot.seg_no || "SEG-GAP"
          });
          WR.flash(data.reason || (data.accepted ? "空槽已补齐" : "补齐失败"), !data.accepted);
          await this.afterMutation();
        } else if (action === "install-filled-row") {
          const fx = await this.fixtures();
          const { status, data } = await this.call("/api/replays/install", {
            hex: fx.filled_hex, gap_key: key
          });
          WR.flash(data.reason || (data.accepted ? "齐套链重放主行已写入" : "安装失败"), !data.accepted);
          await this.afterMutation();
        } else if (action === "replay-install") {
          const ta = document.getElementById("gap-install-hex");
          let hex = (ta && ta.value.trim()) || "";
          if (!hex) { const fx = await this.fixtures(); hex = fx.gap_hex; if (ta) ta.value = hex; }
          const { status, data } = await this.call("/api/replays/install", { hex });
          const box = document.getElementById("gap-reject-box");
          if (box) {
            box.classList.remove("hidden");
            box.classList.toggle("err", !data.accepted);
            box.setAttribute("data-gap-reject", "1");
            box.textContent = data.reason || data.error || JSON.stringify(data);
          }
          WR.flash(data.reason || data.error || (data.accepted ? "重放主行已写入" : "安装被缺口锁定"), !data.accepted);
          await this.afterMutation();
        } else if (action === "pin-assess") {
          const { data } = await this.call("/api/checkpoints/assess", {});
          const pinView = { pin_ready: data.pin_ready, status: data.status, reason: data.reason };
          this.cardResults.pin = pinView;
          const out = document.querySelector("[data-gap-pin-result]");
          if (out) out.textContent = JSON.stringify(pinView, null, 2);
          await this.fetchBoard();
          WR.flash(data.pin_ready ? "齐套，可钉附" : "缺口未补，不可钉", !data.pin_ready);
        } else if (action === "pin-execute") {
          const { status, data } = await this.call("/api/checkpoints/pin", { gap_key: key || undefined });
          this.cardResults.pin = data;
          const out = document.querySelector("[data-gap-pin-result]");
          if (out) out.textContent = JSON.stringify(data, null, 2);
          WR.flash(data.reason || (data.accepted ? "检查点已钉附" : "钉附被缺口锁住"), !data.accepted);
          await this.afterMutation();
        } else if (action === "release") {
          const { status, data } = await this.call("/api/verifies/release", {});
          this.cardResults.release = data;
          const out = document.querySelector("[data-gap-release-result]");
          if (out) out.textContent = JSON.stringify(data, null, 2);
          WR.flash(data.reason || (data.accepted ? "已放行安装" : "校验卡片不放行"), !data.accepted);
          await this.afterMutation();
        }
      } catch (err) {
        WR.flash(err && err.message ? err.message : String(err), true);
      }
    }
  };

  window.GapDesk = GapDesk;

  document.addEventListener("click", (e) => {
    const btn = e.target.closest ? e.target.closest("[data-gap-action]") : null;
    if (!btn || btn.disabled) return;
    if (btn.tagName === "BUTTON") e.preventDefault();
    GapDesk.handleAction(btn.dataset.gapAction, btn);
  });
})();
