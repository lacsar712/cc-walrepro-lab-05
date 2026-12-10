/* 预写重放台 · 崩溃重放（首屏单包 /api/replays/board：列表+汇总+缺口账册+阻断队列） */
(function () {
  const api = "/api/replays";
  const title = "崩溃重放";

  async function refresh() {
    const board = await WR.get(api + "/board");
    if (board.user) WR.applyUser(board.user, title);
    WR.renderTable(document.getElementById("data-table"), board.items || [], ['id', 'status', 'replay_no', 'brief']);
    document.getElementById("summary-box").textContent = JSON.stringify(board.summary, null, 2);
    if (window.GapDesk) {
      GapDesk.setBoard(board.gap);
      // 试档 hex 随首屏单包下发：首屏不再额外请求 /api/wal/gap-fixtures。
      if (board.gap_fixtures) {
        GapDesk.setFixtures(board.gap_fixtures);
        const ta = document.getElementById("gap-install-hex");
        if (ta) {
          const fx = board.gap_fixtures;
          if (board.gap.locked) {
            if (!ta.value.trim()) ta.value = fx.gap_hex;
          } else if (!ta.value.trim() || ta.value.trim() === String(fx.gap_hex).trim()) {
            // 补齐后把仍停留在缺口试档的文本框切换为齐套链，顶部安装口即变为可安装。
            ta.value = fx.filled_hex;
          }
        }
      }
    }
    WR.renderTriage(document.getElementById("triage-hint"), board.triage);
    return board;
  }

  function bind() {
    WR.wireChrome();
    if (window.GapDesk) {
      GapDesk.mountLedger(document.getElementById("gap-ledger-box"));
      GapDesk.mountReplayPort();
      GapDesk.onChanged(refresh);
    }
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => WR.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await WR.post(api, body);
        WR.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) { WR.flash(ex, true); }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await WR.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        WR.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { WR.flash(ex, true); }
    };

    const bp = document.getElementById("btn-probe");
    if (bp) bp.onclick = async () => {
      try {
        const body = { hex: document.getElementById("probe-hex").value.trim() };
        const out = await WR.post("/api/wal/replay", body);
        document.getElementById("probe-out").textContent = JSON.stringify(out, null, 2);
      } catch (ex) { WR.flash(ex, true); }
    };
  }

  function start() {
    bind();
    setTimeout(async () => {
      try { await refresh(); }
      catch (e) { WR.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
