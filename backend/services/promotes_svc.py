# -*- coding: utf-8 -*-
"""预写重放台 · 升正放行。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services.policy import validate_status

TABLE = "wal_promote"
TITLE = "升正放行"
FIELDS = ['promo_no', 'verify_no', 'signer', 'seal']
NUMERIC = []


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
    data = {k: row.get(k, "") for k in ['promo_no', 'verify_no', 'signer', 'seal', 'status']}
    return "升正{promo_no} 校验{verify_no} 放行人{signer} 印记{seal} 状态{status}".format(**data)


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
        "service": "promotes_svc",
        "title": TITLE,
        "table": TABLE,
        "summary": summarize(),
        "note": TITLE + "写口接在预写重放主链上，联读走 wal_gate。",
        "key_field": "promo_no",
    }

def prom_check_01() -> str:
    """值班核对 1：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(1 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对1|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_02() -> str:
    """值班核对 2：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(2 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对2|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_03() -> str:
    """值班核对 3：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(3 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对3|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_04() -> str:
    """值班核对 4：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(4 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对4|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_05() -> str:
    """值班核对 5：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(5 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对5|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_06() -> str:
    """值班核对 6：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(6 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对6|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_07() -> str:
    """值班核对 7：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(7 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对7|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_08() -> str:
    """值班核对 8：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(8 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对8|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_09() -> str:
    """值班核对 9：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(9 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对9|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_10() -> str:
    """值班核对 10：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(10 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对10|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_11() -> str:
    """值班核对 11：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(11 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对11|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_12() -> str:
    """值班核对 12：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(12 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对12|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_13() -> str:
    """值班核对 13：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(13 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对13|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_14() -> str:
    """值班核对 14：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(14 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对14|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_15() -> str:
    """值班核对 15：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(15 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对15|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_16() -> str:
    """值班核对 16：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(16 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对16|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_17() -> str:
    """值班核对 17：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(17 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对17|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_18() -> str:
    """值班核对 18：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(18 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对18|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_19() -> str:
    """值班核对 19：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(19 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对19|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_20() -> str:
    """值班核对 20：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(20 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对20|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_21() -> str:
    """值班核对 21：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(21 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对21|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_22() -> str:
    """值班核对 22：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(22 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对22|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_23() -> str:
    """值班核对 23：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(23 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对23|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_24() -> str:
    """值班核对 24：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(24 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对24|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_check_25() -> str:
    """值班核对 25：升正放行与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(25 - 1) % len(keys)] if keys else "无"
    return "升正放行|核对25|total=" + str(s.get("total")) + "|focus=" + str(focus)

def prom_bundle() -> list[str]:
    return [fn() for fn in [prom_check_01, prom_check_02, prom_check_03, prom_check_04, prom_check_05, prom_check_06, prom_check_07, prom_check_08, prom_check_09, prom_check_10, prom_check_11, prom_check_12, prom_check_13, prom_check_14, prom_check_15, prom_check_16, prom_check_17, prom_check_18, prom_check_19, prom_check_20, prom_check_21, prom_check_22, prom_check_23, prom_check_24, prom_check_25]]

