# -*- coding: utf-8 -*-
"""Framework-agnostic handlers for the WAL replay desk."""
from __future__ import annotations

import json
import os
from importlib import import_module
from pathlib import Path

from auth import ensure_users, login, user_of
from db import ensure_db
from seed import seed_data
from session_util import COOKIE, current_user, require_login, require_write
from services.policy import policy_bundle
from services import GATE_MOD, gap_ledger

FRONTEND = Path(os.environ.get("LAB_FRONTEND") or str(Path(__file__).resolve().parents[1] / "frontend"))


def boot() -> None:
    ensure_users()
    ensure_db()
    seed_data()


def json_bytes(data, status: int = 200):
    return status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8"


def html_bytes(name: str):
    path = FRONTEND / name
    if not path.is_file():
        return 404, "not found".encode("utf-8"), "text/plain"
    return 200, path.read_text(encoding="utf-8").encode("utf-8"), "text/html; charset=utf-8"


def static_bytes(rel: str):
    base = FRONTEND.resolve()
    target = (FRONTEND / rel).resolve()
    if not str(target).startswith(str(base)) or not target.is_file():
        return 404, b"not found", "text/plain"
    ctype = "application/octet-stream"
    if target.suffix == ".css":
        ctype = "text/css; charset=utf-8"
    elif target.suffix == ".js":
        ctype = "application/javascript; charset=utf-8"
    return 200, target.read_bytes(), ctype


def _expect_lsn(body: dict | None):
    raw = (body or {}).get("expect_lsn")
    if raw in (None, ""):
        return None, None
    try:
        return int(float(raw)), None
    except (TypeError, ValueError):
        return None, "期望日志号不是整数"


def _is_gap_install_body(body: dict | None) -> bool:
    data = body or {}
    # 普通在册表单带 replay_no；缺口安装请求带段内容或空槽键。
    return not data.get("replay_no") and any(
        key in data for key in ("hex", "segments", "gap_key", "gap_no")
    )


def _blobs_from_body(body: dict | None):
    from services.wal_core import decode_hex
    parts = (body or {}).get("segments")
    blobs = []
    if isinstance(parts, list) and parts:
        for item in parts:
            decoded = decode_hex(str(item))
            if decoded.get("status") != "成功":
                return None, decoded.get("reason") or "段十六进制无法解码"
            blobs.append(decoded["data"])
        return blobs, None
    decoded = decode_hex(str((body or {}).get("hex") or ""))
    if decoded.get("status") != "成功":
        return None, decoded.get("reason") or "十六进制无法解码"
    return [decoded["data"]], None


def handle(method: str, path: str, body: dict | None, cookies: dict, headers: dict, path_params: dict | None = None):
    class Req:
        pass

    req = Req()
    req.cookies = cookies or {}
    req.headers = headers or {}
    req.json_body = body or {}
    req.query = {}
    if "?" in path:
        path, query = path.split("?", 1)
        for part in query.split("&"):
            if "=" in part:
                key, value = part.split("=", 1)
                req.query[key] = value

    def _user():
        return current_user(req)

    if method == "GET" and path == "/login":
        return html_bytes("login.html") + (None, None, None)
    if method == "GET" and path in ("/", ""):
        if not _user():
            return 302, b"", "text/plain", None, None, "/login"
        from services import FIRST_PAGE
        return html_bytes(FIRST_PAGE + ".html") + (None, None, None)
    if method == "GET" and path.endswith(".html"):
        if not _user():
            return 302, b"", "text/plain", None, None, "/login"
        return html_bytes(path.lstrip("/")) + (None, None, None)
    if method == "GET" and path.startswith("/static/"):
        return static_bytes(path[len("/static/"):]) + (None, None, None)
    if method == "POST" and path == "/api/login":
        token = login(str((body or {}).get("username") or ""), str((body or {}).get("password") or ""))
        if not token:
            return json_bytes({"error": "用户名或密码错误"}, 401) + (None, None, None)
        status, payload, ctype = json_bytes({"ok": True, "user": user_of(token), "token": token})
        return status, payload, ctype, (COOKIE, token), None, None
    if method == "POST" and path == "/api/logout":
        return json_bytes({"ok": True}) + (None, COOKIE, None)
    if method == "GET" and path == "/api/me":
        try:
            user = require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes({"user": user}) + (None, None, None)
    if method == "GET" and path == "/api/policy":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(policy_bundle()) + (None, None, None)

    gate = import_module("services." + GATE_MOD)
    if method == "GET" and path.startswith("/api/gate/snapshot"):
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.snapshot(req.query.get("ref") or "")) + (None, None, None)
    if method == "GET" and path == "/api/gate/triage":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.triage()) + (None, None, None)
    if method == "GET" and path == "/api/gate/board":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.board()) + (None, None, None)
    if method == "POST" and path == "/api/gate/promote-check":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gate.promote_check(str((body or {}).get("verify_no") or ""))) + (None, None, None)
    if method == "GET" and path == "/api/wal/layout":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        from services.wal_core import layout_notes
        return json_bytes({"notes": layout_notes()}) + (None, None, None)
    if method == "GET" and path == "/api/wal/gap-fixtures":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        from services.wal_core import scenario_gap, scenario_gap_filled
        return json_bytes({
            "gap_hex": scenario_gap().hex(),
            "filled_hex": scenario_gap_filled().hex(),
            "gap_lsn": 22,
            "gap_range": [21, 23],
        }) + (None, None, None)
    if path.startswith("/api/wal/") and method == "POST":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        from services import wal_core
        action = path.rsplit("/", 1)[-1]
        if action in {"replay", "verify", "parse", "checkpoint", "torn"}:
            blobs, err = _blobs_from_body(body)
            if err:
                return json_bytes({"status": "失败", "reason": err}, 400) + (None, None, None)
            if action == "parse":
                result = wal_core.parse_segment_public(blobs[0])
            elif action == "checkpoint":
                result = wal_core.checkpoint_view(blobs[0])
            elif action == "torn":
                result = wal_core.torn_view(blobs[0])
            elif action == "replay":
                result = wal_core.replay_segments(blobs)
            else:
                expect, expect_err = _expect_lsn(body)
                if expect_err:
                    return json_bytes({"status": "失败", "reason": expect_err}, 400) + (None, None, None)
                result = wal_core.replay_and_verify(blobs, expect)
            return json_bytes(result) + (None, None, None)
        return json_bytes({"error": "未知预写动作"}, 404) + (None, None, None)

    # ---- 缺口四面同锁：首屏单包 / 缺口账册 / 重放安装 / 补齐 / 检查点钉附 / 校验放行 ----
    if method == "GET" and path == "/api/replays/board":
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        from services import replays_svc
        board_payload = replays_svc.page_board()
        board_payload["user"] = _user()
        return json_bytes(board_payload) + (None, None, None)

    if method == "GET" and path in ("/api/gap-board",):
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gap_ledger.board()) + (None, None, None)

    if method == "GET" and path in ("/api/gap-ledger", "/api/gap_ledger", "/api/gaps"):
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        gap_board = gap_ledger.board()
        return json_bytes({
            **gap_board,
            "items": gap_board["slots"],
            "lock": {"locked": gap_board["locked"], "reason": gap_board["reason"]},
        }) + (None, None, None)

    gap_get_assess = ("/api/checkpoints/assess", "/api/gaps/assess")
    if method == "POST" and path in gap_get_assess:
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        return json_bytes(gap_ledger.pin_assess(body or {})) + (None, None, None)

    gap_write_routes = {
        "/api/replays/install": gap_ledger.install_to_replay,
        "/api/replays/install-gap": gap_ledger.install_to_replay,
        "/api/gaps/install": gap_ledger.install_to_replay,
        "/api/gap-ledger/install": gap_ledger.install_to_replay,
        "/api/gap_ledger/install": gap_ledger.install_to_replay,
        "/api/gaps/fill": gap_ledger.fill_slot,
        "/api/gap-ledger/fill": gap_ledger.fill_slot,
        "/api/gap_ledger/fill": gap_ledger.fill_slot,
        "/api/checkpoints/pin": gap_ledger.pin_execute,
        "/api/checkpoints/pin-ready": gap_ledger.pin_execute,
        "/api/gaps/pin": gap_ledger.pin_execute,
        "/api/verifies/release": gap_ledger.release_install,
        "/api/gaps/release": gap_ledger.release_install,
    }
    if method == "POST" and path in gap_write_routes:
        try:
            require_login(req)
        except PermissionError:
            return json_bytes({"error": "未登录"}, 401) + (None, None, None)
        user = _user()
        if user.get("role") != "dispatcher":
            return json_bytes({"error": "只读账号不可写"}, 403) + (None, None, None)
        try:
            result = gap_write_routes[path](body or {}, user["username"])
        except ValueError as exc:
            return json_bytes({"error": str(exc)}, 400) + (None, None, None)
        http_status = int(result.pop("http_status", 200) or 200)
        return json_bytes(result, http_status) + (None, None, None)

    from services import API_MAP
    for slug, mod_name in API_MAP.items():
        base = "/api/" + slug
        if path == base and method == "GET":
            try:
                require_login(req)
            except PermissionError:
                return json_bytes({"error": "未登录"}, 401) + (None, None, None)
            svc = import_module("services." + mod_name)
            return json_bytes({"items": svc.list_items()}) + (None, None, None)
        if path == base + "/summary" and method == "GET":
            try:
                require_login(req)
            except PermissionError:
                return json_bytes({"error": "未登录"}, 401) + (None, None, None)
            svc = import_module("services." + mod_name)
            return json_bytes(svc.summarize()) + (None, None, None)
        if path == base and method == "POST":
            try:
                user = require_write(req)
            except PermissionError as exc:
                return json_bytes({"error": str(exc)}, 403) + (None, None, None)
            svc = import_module("services." + mod_name)
            if slug == "replays" and _is_gap_install_body(body or {}):
                gap_result = gap_ledger.install_to_replay(body or {}, user["username"])
                gap_status = int(gap_result.pop("http_status", 200) or 200)
                return json_bytes(gap_result, gap_status) + (None, None, None)
            try:
                item = svc.create_item(body or {}, user["username"])
            except ValueError as exc:
                return json_bytes({"error": str(exc)}, 400) + (None, None, None)
            return json_bytes({"item": item}) + (None, None, None)
        if path.startswith(base + "/") and path.endswith("/status") and method == "POST":
            try:
                user = require_write(req)
            except PermissionError as exc:
                return json_bytes({"error": str(exc)}, 403) + (None, None, None)
            parts = path.strip("/").split("/")
            try:
                item_id = int(parts[2])
            except (IndexError, ValueError):
                return json_bytes({"error": "bad id"}, 400) + (None, None, None)
            svc = import_module("services." + mod_name)
            try:
                item = svc.update_status(item_id, str((body or {}).get("status") or ""), user["username"])
            except ValueError as exc:
                return json_bytes({"error": str(exc)}, 400) + (None, None, None)
            return json_bytes({"item": item}) + (None, None, None)
    return 404, b"not found", "text/plain", None, None, None
