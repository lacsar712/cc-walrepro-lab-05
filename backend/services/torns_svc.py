# -*- coding: utf-8 -*-
"""预写重放台 · 撕裂页探测。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services.policy import validate_status

TABLE = "torn_page"
TITLE = "撕裂页探测"
FIELDS = ['torn_no', 'seg_no', 'page_no', 'half_gap']
NUMERIC = ['page_no', 'half_gap']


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
    data = {k: row.get(k, "") for k in ['torn_no', 'seg_no', 'page_no', 'half_gap', 'status']}
    return "探测{torn_no} 段{seg_no} 页{page_no} 落差{half_gap} 状态{status}".format(**data)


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
        "service": "torns_svc",
        "title": TITLE,
        "table": TABLE,
        "summary": summarize(),
        "note": TITLE + "写口接在预写重放主链上，联读走 wal_gate。",
        "key_field": "torn_no",
    }

def torn_check_01() -> str:
    """值班核对 1：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(1 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对1|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_02() -> str:
    """值班核对 2：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(2 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对2|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_03() -> str:
    """值班核对 3：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(3 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对3|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_04() -> str:
    """值班核对 4：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(4 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对4|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_05() -> str:
    """值班核对 5：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(5 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对5|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_06() -> str:
    """值班核对 6：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(6 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对6|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_07() -> str:
    """值班核对 7：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(7 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对7|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_08() -> str:
    """值班核对 8：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(8 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对8|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_09() -> str:
    """值班核对 9：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(9 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对9|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_10() -> str:
    """值班核对 10：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(10 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对10|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_11() -> str:
    """值班核对 11：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(11 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对11|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_12() -> str:
    """值班核对 12：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(12 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对12|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_13() -> str:
    """值班核对 13：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(13 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对13|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_14() -> str:
    """值班核对 14：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(14 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对14|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_15() -> str:
    """值班核对 15：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(15 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对15|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_16() -> str:
    """值班核对 16：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(16 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对16|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_17() -> str:
    """值班核对 17：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(17 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对17|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_18() -> str:
    """值班核对 18：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(18 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对18|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_19() -> str:
    """值班核对 19：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(19 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对19|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_20() -> str:
    """值班核对 20：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(20 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对20|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_21() -> str:
    """值班核对 21：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(21 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对21|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_22() -> str:
    """值班核对 22：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(22 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对22|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_23() -> str:
    """值班核对 23：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(23 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对23|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_24() -> str:
    """值班核对 24：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(24 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对24|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_check_25() -> str:
    """值班核对 25：撕裂页探测与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(25 - 1) % len(keys)] if keys else "无"
    return "撕裂页探测|核对25|total=" + str(s.get("total")) + "|focus=" + str(focus)

def torn_bundle() -> list[str]:
    return [fn() for fn in [torn_check_01, torn_check_02, torn_check_03, torn_check_04, torn_check_05, torn_check_06, torn_check_07, torn_check_08, torn_check_09, torn_check_10, torn_check_11, torn_check_12, torn_check_13, torn_check_14, torn_check_15, torn_check_16, torn_check_17, torn_check_18, torn_check_19, torn_check_20, torn_check_21, torn_check_22, torn_check_23, torn_check_24, torn_check_25]]

