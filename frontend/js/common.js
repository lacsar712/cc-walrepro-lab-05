window.WR = {
  tokenKey: "walrepro_token",
  user: null,
  getToken() { try { return sessionStorage.getItem(this.tokenKey) || ""; } catch (err) { return ""; } },
  setToken(token) {
    try {
      if (token) sessionStorage.setItem(this.tokenKey, token);
      else sessionStorage.removeItem(this.tokenKey);
    } catch (err) { /* 会话存储不可用时仍依赖登录接口返回 */ }
  },
  headers(extra) {
    const h = Object.assign({}, extra || {});
    const token = this.getToken();
    if (token) h["X-Walrepro-Token"] = token;
    return h;
  },
  wireChrome() {
    const btn = document.getElementById("btn-logout");
    if (btn && !btn.dataset.bound) {
      btn.dataset.bound = "1";
      btn.onclick = async () => {
        try { await this.post("/api/logout", {}); } catch (err) { /* 退出失败也回登录页 */ }
        this.setToken("");
        location.href = "/login";
      };
    }
    document.querySelectorAll("aside.wr-drawer a").forEach((a) => {
      const href = a.getAttribute("href") || "";
      if (href && location.pathname.endsWith(href)) a.classList.add("active");
    });
  },
  chipForStatus(st) {
    const s = String(st || "");
    const bad = ["撕裂", "截断", "校验坏", "缺口", "未过", "阻塞", "失败"];
    const good = ["通过", "已升正", "完好", "已重放", "已钉", "已装载", "在册"];
    if (bad.some((x) => s.indexOf(x) >= 0)) return '<span class="chip warn">' + s + "</span>";
    if (good.some((x) => s.indexOf(x) >= 0)) return '<span class="chip ok">' + s + "</span>";
    return '<span class="chip">' + s + "</span>";
  },
  applyUser(user, title) {
    if (!user) return;
    this.user = user;
    const banner = document.getElementById("session-banner");
    if (banner) banner.textContent = user.username + " · " + user.role + (title ? " · " + title : "");
    if (user.role !== "dispatcher") {
      document.querySelectorAll("[data-write-only]").forEach((el) => {
        el.style.opacity = 0.55;
        el.querySelectorAll("input,button,select,textarea").forEach((node) => { node.disabled = true; });
      });
      document.querySelectorAll("[data-gap-action]").forEach((btn) => { btn.disabled = true; });
    }
  },
  async boot(title, opts) {
    this.wireChrome();
    let user = null;
    if (opts && opts.user) {
      user = opts.user;
    } else {
      let me = null;
      try { me = await this.get("/api/me"); } catch (err) { me = null; }
      if (me && me.user) user = me.user;
    }
    if (!user) { location.href = "/login"; return; }
    this.applyUser(user, title);
    this.renderChainHint();
  },
  renderTriage(box, data) {
    if (!box) return;
    if (!data || !data.items || !data.items.length) {
      box.innerHTML = '<span class="chip ok">当前没有阻断提示</span>';
      return;
    }
    box.innerHTML = "<p class=\"muted\">共 " + data.count + " 条</p><ul>" +
      data.items.slice(0, 12).map((item) => "<li>" + this.chipForStatus(item.kind) + " " + item.ref + " · " + item.text + "</li>").join("") +
      "</ul>";
  },
  renderChainHint() {
    const box = document.getElementById("triage-hint");
    if (!box) return;
    this.get("/api/gate/triage").then((data) => this.renderTriage(box, data))
      .catch((err) => { box.textContent = err.message || String(err); });
  },
  renderReadiness(el, readiness) {
    if (!el || !readiness) return;
    el.innerHTML = "<p>" + (readiness.summary_zh || "") + "</p>" + (readiness.checks || []).map((c) =>
      '<div class="chip ' + (c.ok ? "ok" : "warn") + '">' + c.title + "：" + (c.ok ? "可继续" : "阻断") + '</div> <span class="muted">' + c.detail + "</span><br/>"
    ).join("");
  },
  async get(url) {
    const r = await fetch(url, { credentials: "same-origin", headers: this.headers() });
    if (r.status === 401) { this.setToken(""); location.href = "/login"; throw new Error("未登录"); }
    return r.json();
  },
  async post(url, body) {
    const r = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(body || {})
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || data.reason || ("HTTP " + r.status));
    return data;
  },
  async api(method, url, body) {
    if (method === "GET") return this.get(url);
    const data = await this.post(url, body);
    if (data.token) this.setToken(data.token);
    return data;
  },
  renderTable(el, rows, prefer) {
    if (!el) return;
    if (!rows || !rows.length) { el.innerHTML = "<p class=\"muted\">暂无数据</p>"; return; }
    const keys = prefer && prefer.length ? [...new Set(prefer.concat(Object.keys(rows[0])))] : Object.keys(rows[0]);
    el.innerHTML = "<table><thead><tr>" + keys.map((k) => "<th>" + k + "</th>").join("") + "</tr></thead><tbody>" +
      rows.map((row) => "<tr>" + keys.map((k) => {
        if (k === "status") return "<td>" + WR.chipForStatus(row[k]) + "</td>";
        const val = row[k];
        return "<td>" + (val === undefined || val === null ? "" : val) + "</td>";
      }).join("") + "</tr>").join("") + "</tbody></table>";
  },
  flash(msg, err) {
    const bar = document.getElementById("flash-bar");
    const text = String(msg && msg.message ? msg.message : msg);
    if (!bar) { alert(text); return; }
    bar.classList.remove("hidden");
    bar.classList.toggle("err", !!err);
    bar.textContent = text;
  }
};
WR.wireChrome();
