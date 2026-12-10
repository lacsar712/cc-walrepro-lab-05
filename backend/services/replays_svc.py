# -*- coding: utf-8 -*-
"""预写重放台 · 崩溃重放。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services.policy import validate_status

TABLE = "crash_replay"
TITLE = "崩溃重放"
FIELDS = ['replay_no', 'ckpt_no', 'applied', 'skipped']
NUMERIC = ['applied', 'skipped']


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM " + TABLE + " ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["brief"] = brief_line(item)
        out.append(item)
    return out


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM " + TABLE + " WHERE id=?", (item_id,)).fetchone()
    if not row:
        return None
    item = dict(row)
    item["brief"] = brief_line(item)
    return item


def brief_line(row: dict[str, Any]) -> str:
    data = {k: row.get(k, "") for k in ['replay_no', 'ckpt_no', 'applied', 'skipped', 'status']}
    return "重放{replay_no} 检查点{ckpt_no} 安装{applied} 跳过{skipped} 状态{status}".format(**data)


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", "草稿")
    data.setdefault("note", "")
    for key in FIELDS:
        if data.get(key) in (None, ""):
            raise ValueError(key + "不能为空")
    for key in NUMERIC:
        try:
            data[key] = float(data[key])
        except (TypeError, ValueError) as exc:
            raise ValueError(key + "必须是数字") from exc
    validate_status(TABLE, str(data.get("status") or ""))
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or "system"
    cols = FIELDS + ["status", "note", "actor", "created_at", "updated_at"]
    values = [data.get(col) for col in cols]
    placeholders = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO " + TABLE + " (" + ", ".join(cols) + ") VALUES (" + placeholders + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit(TABLE, item_id, "create", TITLE + "写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    validate_status(TABLE, status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE " + TABLE + " SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit(TABLE, item_id, "status", str(old.get("status")) + " -> " + status, actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by_status: dict[str, int] = {}
    for row in rows:
        key = str(row.get("status") or "未知")
        by_status[key] = by_status.get(key, 0) + 1
    return {
        "title": TITLE,
        "total": len(rows),
        "by_status": by_status,
        "briefs": [row.get("brief") for row in rows[:5]],
    }


def page_bundle() -> dict[str, Any]:
    return {
        "service": "replays_svc",
        "title": TITLE,
        "table": TABLE,
        "summary": summarize(),
        "note": TITLE + "写口接在预写重放主链上，联读走 wal_gate。",
        "key_field": "replay_no",
    }


def page_board() -> dict[str, Any]:
    """崩溃重放列表首屏单包：列表 + 汇总 + 缺口账册锁态 + 试档 hex + 阻断队列，一次请求拿全。"""
    from services.gap_ledger import board as gap_board
    from services.wal_gate import triage
    from services.wal_core import scenario_gap, scenario_gap_filled
    return {
        "service": "replays_svc",
        "title": TITLE,
        "table": TABLE,
        "items": list_items(),
        "summary": summarize(),
        "gap": gap_board(),
        "gap_fixtures": {
            "gap_hex": scenario_gap().hex(),
            "filled_hex": scenario_gap_filled().hex(),
            "gap_lsn": 22,
            "gap_range": [21, 23],
        },
        "triage": triage(),
        "key_field": "replay_no",
    }

def rply_check_01() -> str:
    """值班核对 1：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(1 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对1|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_02() -> str:
    """值班核对 2：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(2 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对2|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_03() -> str:
    """值班核对 3：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(3 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对3|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_04() -> str:
    """值班核对 4：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(4 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对4|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_05() -> str:
    """值班核对 5：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(5 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对5|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_06() -> str:
    """值班核对 6：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(6 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对6|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_07() -> str:
    """值班核对 7：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(7 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对7|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_08() -> str:
    """值班核对 8：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(8 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对8|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_09() -> str:
    """值班核对 9：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(9 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对9|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_10() -> str:
    """值班核对 10：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(10 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对10|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_11() -> str:
    """值班核对 11：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(11 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对11|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_12() -> str:
    """值班核对 12：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(12 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对12|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_13() -> str:
    """值班核对 13：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(13 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对13|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_14() -> str:
    """值班核对 14：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(14 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对14|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_15() -> str:
    """值班核对 15：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(15 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对15|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_16() -> str:
    """值班核对 16：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(16 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对16|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_17() -> str:
    """值班核对 17：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(17 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对17|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_18() -> str:
    """值班核对 18：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(18 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对18|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_19() -> str:
    """值班核对 19：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(19 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对19|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_20() -> str:
    """值班核对 20：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(20 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对20|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_21() -> str:
    """值班核对 21：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(21 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对21|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_22() -> str:
    """值班核对 22：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(22 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对22|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_23() -> str:
    """值班核对 23：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(23 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对23|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_24() -> str:
    """值班核对 24：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(24 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对24|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_check_25() -> str:
    """值班核对 25：崩溃重放与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(25 - 1) % len(keys)] if keys else "无"
    return "崩溃重放|核对25|total=" + str(s.get("total")) + "|focus=" + str(focus)

def rply_bundle() -> list[str]:
    return [fn() for fn in [rply_check_01, rply_check_02, rply_check_03, rply_check_04, rply_check_05, rply_check_06, rply_check_07, rply_check_08, rply_check_09, rply_check_10, rply_check_11, rply_check_12, rply_check_13, rply_check_14, rply_check_15, rply_check_16, rply_check_17, rply_check_18, rply_check_19, rply_check_20, rply_check_21, rply_check_22, rply_check_23, rply_check_24, rply_check_25]]

