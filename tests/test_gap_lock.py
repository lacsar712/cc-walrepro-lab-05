# -*- coding: utf-8 -*-
"""walrepro-05：日志号缺口四面同锁。

覆盖任务里的三类失败测：
- 甲：缺口仍空时反复安装，重放主行条数不得上涨；
- 乙：检查点钉附页/写口不得把缺口安装标成可钉齐套；
- 争用：多人并发抢送同一缺口段，不得双写主行、拧花缺口边。
另覆盖补齐闭合后的齐套放行与 HTTP 写口/权限。
"""
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from auth import login  # noqa: E402
from db import connect  # noqa: E402
from http_core import handle  # noqa: E402
from seed import seed_data  # noqa: E402
from services import gap_ledger as gl  # noqa: E402
from services.wal_core import scenario_gap, scenario_gap_filled  # noqa: E402

GAP_KEY = "GAP-21-23"


@pytest.fixture()
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv("WALREPRO_DATA", str(tmp_path))
    seed_data()
    return gl.board()


def _cookie(username="admin", password="admin123"):
    token = login(username, password)
    assert token
    return {"walrepro_session": token}


def _post(path, body, cookies):
    status, payload, _ctype, _sc, _dc, _redir = handle(
        "POST", path, body, cookies, {}, {}
    )
    import json
    return status, json.loads(payload.decode("utf-8"))


def _get(path, cookies):
    status, payload, _ctype, *_ = handle("GET", path, None, cookies, {}, {})
    import json
    return status, json.loads(payload.decode("utf-8"))


def test_seed_ledger_locks_all_four_surfaces(desk):
    assert desk["locked"] is True
    assert desk["open_count"] == 1
    slot = desk["slots"][0]
    assert slot["gap_key"] == GAP_KEY
    assert slot["missing_lsns"] == [22]
    assert slot["status"] == "缺口"
    surfaces = desk["surfaces"]
    assert set(surfaces) == {"replay", "ledger", "checkpoint", "verify"}
    for name in ("replay", "ledger", "checkpoint", "verify"):
        assert surfaces[name]["locked"] is True
        # 账册面的 canonical 边以槽态“缺口”落账，其余三面记“锁定”；视觉同为锁红
        expected_state = "缺口" if name == "ledger" else "锁定"
        assert any(e["state"] == expected_state for e in slot["edges"] if e["surface"] == name)


def test_failure_a_repeated_install_does_not_raise_replay_count(desk):
    gap_hex = scenario_gap().hex()
    with connect() as conn:
        before = conn.execute("SELECT COUNT(*) AS c FROM crash_replay").fetchone()["c"]
        before_gap = conn.execute(
            "SELECT COUNT(*) AS c FROM crash_replay WHERE replay_no LIKE 'RPL-GAP-%'"
        ).fetchone()["c"]
    for _ in range(4):
        result = gl.install_to_replay({"hex": gap_hex}, "night-a")
        assert result["accepted"] is False
        assert result["http_status"] == 409
        assert result["locked"] is True
        assert "缺口" in result["reason"] and "22" in result["reason"]
        # 影子安装（机械预览）存在但不得变成主行
        assert result["shadow"]["applied_count"] == 1
    with connect() as conn:
        after = conn.execute("SELECT COUNT(*) AS c FROM crash_replay").fetchone()["c"]
        after_gap = conn.execute(
            "SELECT COUNT(*) AS c FROM crash_replay WHERE replay_no LIKE 'RPL-GAP-%'"
        ).fetchone()["c"]
        slots = conn.execute("SELECT COUNT(*) AS c FROM gap_slot").fetchone()["c"]
        edge = conn.execute(
            "SELECT deny_count FROM gap_edge WHERE gap_key=? AND surface='replay'",
            (GAP_KEY,),
        ).fetchone()
    assert after == before
    assert after_gap == before_gap == 0
    assert slots == 1
    assert edge["deny_count"] >= 5  # 播种 1 次锁定边 + 4 次拒绝


def test_contention_two_workers_race_same_gap_segment(desk):
    gap_hex = scenario_gap().hex()

    def send(i):
        return gl.install_to_replay({"hex": gap_hex}, "racer-%d" % i)

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(send, range(12)))
    assert all(r["accepted"] is False and r["http_status"] == 409 for r in results)
    with connect() as conn:
        gap_rows = conn.execute(
            "SELECT COUNT(*) AS c FROM crash_replay WHERE replay_no LIKE 'RPL-GAP-%'"
        ).fetchone()["c"]
        slots = conn.execute("SELECT COUNT(*) AS c FROM gap_slot").fetchone()["c"]
        edges = conn.execute(
            "SELECT COUNT(*) AS c FROM gap_edge WHERE gap_key=?", (GAP_KEY,)
        ).fetchone()["c"]
        denied = conn.execute(
            "SELECT COUNT(*) AS c FROM gap_event WHERE action='install_denied'"
        ).fetchone()["c"]
    assert gap_rows == 0
    assert slots == 1
    assert edges == 4  # 每面一条 canonical 边，不拧花
    assert denied == 12


def test_failure_b_checkpoint_pin_not_ready_while_gap_open(desk):
    assess = gl.pin_assess({})
    assert assess["pin_ready"] is False
    assert assess["status"] == "缺口"
    result = gl.pin_execute({"ckpt_no": "CKPT-SHOULD-NOT-EXIST"}, "night-b")
    assert result["accepted"] is False
    assert result["http_status"] == 409
    assert "缺口" in result["reason"]
    with connect() as conn:
        created = conn.execute(
            "SELECT COUNT(*) AS c FROM wal_checkpoint WHERE ckpt_no=?",
            ("CKPT-SHOULD-NOT-EXIST",),
        ).fetchone()["c"]
        edge = conn.execute(
            "SELECT state FROM gap_edge WHERE gap_key=? AND surface='checkpoint'",
            (GAP_KEY,),
        ).fetchone()
    assert created == 0
    assert edge["state"] == "锁定"


def test_fill_unlocks_all_surfaces_and_install_lands(desk):
    filled_hex = scenario_gap_filled().hex()
    fill = gl.fill_slot(
        {"gap_key": GAP_KEY, "hex": filled_hex, "seg_no": "SEG-GAP"}, "night-b"
    )
    assert fill["accepted"] is True
    assert fill["closed_keys"] == [GAP_KEY]
    board = gl.board()
    assert board["locked"] is False and board["open_count"] == 0
    with connect() as conn:
        seg_status = conn.execute(
            "SELECT status FROM wal_segment WHERE seg_no='SEG-GAP'"
        ).fetchone()["status"]
        slot_status = conn.execute(
            "SELECT status FROM gap_slot WHERE gap_key=?", (GAP_KEY,)
        ).fetchone()["status"]
    assert seg_status == "已装载"
    assert slot_status == "已补"

    # 补齐闭合：账册边一致，下游三面解除锁定转“待办”（各自主行尚未落账）
    after_fill = gl.board()
    edges_after_fill = {e["surface"]: e["state"] for e in after_fill["slots"][0]["edges"]}
    assert edges_after_fill["ledger"] == "一致"
    assert edges_after_fill["replay"] == "待办"
    assert edges_after_fill["checkpoint"] == "待办"
    assert edges_after_fill["verify"] == "待办"

    install = gl.install_to_replay({"hex": filled_hex}, "night-a")
    assert install["accepted"] is True
    assert install["item"]["applied"] == 2
    assert install["item"]["status"] == "已重放"
    # 重放主行落账后，重放缺口边必须改判一致（即使槽位是 fill 先行闭合的）
    after_install = gl.board()
    edges_after_install = {e["surface"]: e["state"] for e in after_install["slots"][0]["edges"]}
    assert edges_after_install["replay"] == "一致"
    assert after_install["surfaces"]["replay"]["state"] == "一致"
    # 同一条齐套链重复安装按指纹幂等，主行不双写
    again = gl.install_to_replay({"hex": filled_hex}, "night-a")
    assert again["accepted"] is True and again.get("idempotent") is True
    # 幂等路径也要把重放边维持在一致
    assert gl.board()["surfaces"]["replay"]["state"] == "一致"
    with connect() as conn:
        rows = conn.execute(
            "SELECT COUNT(*) AS c FROM crash_replay WHERE replay_no LIKE 'RPL-GAP-%'"
        ).fetchone()["c"]
        claim_key = conn.execute(
            "SELECT gap_key FROM gap_claim WHERE claim_key LIKE 'replay:%' LIMIT 1"
        ).fetchone()
    assert rows == 1
    assert claim_key["gap_key"] == GAP_KEY

    pin = gl.pin_execute({"gap_key": GAP_KEY, "redo_lsn": 21}, "night-b")
    assert pin["accepted"] is True and pin["item"]["status"] == "已钉"
    release = gl.release_install({"verify_no": "VER-GAP-1"}, "night-a")
    assert release["accepted"] is True and release["released"] is True
    final = gl.board()
    assert final["surfaces"]["checkpoint"]["state"] == "一致"
    assert final["surfaces"]["verify"]["state"] == "一致"
    assert final["counts"]["replay_gap_aware"] == 1


def test_http_install_route_and_permissions(desk):
    admin = _cookie("admin")
    status, body = _post(
        "/api/replays/install", {"hex": scenario_gap().hex()}, admin
    )
    assert status == 409
    assert body["accepted"] is False and body["locked"] is True
    assert "22" in body["reason"]

    # 规范写口 /api/replays 带段内容时同样被缺口锁接管
    status2, body2 = _post(
        "/api/replays", {"hex": scenario_gap().hex()}, admin
    )
    assert status2 == 409 and body2["locked"] is True

    # 首屏单包：一次请求拿全列表/汇总/缺口锁/阻断队列/用户
    status3, board = _get("/api/replays/board", admin)
    assert status3 == 200
    assert board["user"]["username"] == "admin"
    assert board["gap"]["locked"] is True
    assert "items" in board and "summary" in board and "triage" in board

    # 缺口账册别名读口（平铺板型 + items 槽位 + lock 摘要三种取法都要成立）
    for path in ("/api/gap-board", "/api/gap-ledger", "/api/gap_ledger", "/api/gaps"):
        st, payload = _get(path, admin)
        assert st == 200 and payload["locked"] is True
        assert any(s["gap_key"] == GAP_KEY for s in payload["slots"])
    st_ledger, ledger = _get("/api/gap-ledger", admin)
    assert st_ledger == 200 and ledger["items"][0]["gap_key"] == GAP_KEY
    assert ledger["lock"]["locked"] is True

    # 只读账号不能写
    observer = _cookie("observer")
    st4, body4 = _post(
        "/api/gaps/fill", {"gap_key": GAP_KEY, "hex": scenario_gap_filled().hex()},
        observer,
    )
    assert st4 == 403
    st5, _ = _post("/api/checkpoints/pin", {}, observer)
    assert st5 == 403

    # 未登录 401（读口与缺口写口一致）
    st6, _ = _get("/api/gap-board", {})
    assert st6 == 401
    st7, _ = _post("/api/replays/install", {"hex": scenario_gap().hex()}, {})
    assert st7 == 401


def test_http_fill_then_pin_via_routes(desk):
    admin = _cookie("admin")
    st, body = _post(
        "/api/gaps/fill",
        {"gap_key": GAP_KEY, "hex": scenario_gap_filled().hex(), "seg_no": "SEG-GAP"},
        admin,
    )
    assert st == 200 and body["accepted"] is True
    st2, assess = _post("/api/checkpoints/assess", {}, admin)
    assert st2 == 200 and assess["pin_ready"] is True
    st3, pin = _post("/api/checkpoints/pin", {"gap_key": GAP_KEY}, admin)
    assert st3 == 200 and pin["accepted"] is True
    st4, release = _post("/api/verifies/release", {}, admin)
    assert st4 == 200 and release["accepted"] is True
