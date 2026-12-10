# -*- coding: utf-8 -*-
"""缺口账册 · 日志号缺口四面同锁。

四面：崩溃重放列表（replay）、缺口账册（ledger）、检查点钉附页（checkpoint）、
复原校验卡片（verify）共用同一份缺口槽事实与同一套写口。

规则：
1. ``scan_chain`` 用 wal_core 解析链上全部校验完好的记录，按日志号排序后找跳号，
   每个跳号生成一个自然键 ``GAP-{prev}-{next}`` 的空槽（missing_lsns 即空槽日志号）。
2. 缺口未闭合（gap_slot.status == "缺口"）时，任何“装进重放 / 钉附 / 放行”写口
   都返回 ``accepted=False``（HTTP 409），不写 crash_replay 主行；只追加事件与边。
   缺口另一侧的机械预览（影子安装）只作展示，绝不冒充已重放。
3. 补齐段必须是连续齐套链且覆盖在册空槽的全部缺失日志号，闭合后四面才改可安装/可钉。
4. 所有写操作在进程锁 + ``BEGIN IMMEDIATE`` 事务内完成；齐套安装按链指纹幂等认领，
   夜班两人并发抢同一缺口段时不会双写重放主行、不会拧花缺口边。
"""
from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Any

from db import audit, connect, now_iso
from services import wal_core

GAP_OPEN = "缺口"
GAP_FILLED = "已补"

SURFACES = ("replay", "ledger", "checkpoint", "verify")
SURFACE_TITLES = {
    "replay": "崩溃重放",
    "ledger": "缺口账册",
    "checkpoint": "检查点钉附",
    "verify": "复原校验卡片",
}

WRITE_LOCK = threading.RLock()


# ---------------------------------------------------------------- 链扫描

def chain_fingerprint(blobs: list[bytes]) -> str:
    digest = hashlib.sha256()
    for blob in blobs:
        raw = bytes(blob or b"")
        digest.update(len(raw).to_bytes(8, "big"))
        digest.update(raw)
    return digest.hexdigest()[:16]


def scan_chain(blobs: list[bytes]) -> dict[str, Any]:
    """扫描 WAL 链，返回缺口槽、全部日志号集合与机械重放预览（只读分析）。"""
    parsed_list = [wal_core.parse_segment(bytes(blob or b"")) for blob in blobs]
    records: list[dict[str, Any]] = []
    for parsed in parsed_list:
        for rec in parsed.get("_raw_records") or []:
            if rec.get("crc_ok"):
                records.append(rec)
    records.sort(key=lambda rec: int(rec["lsn"]))
    lsns = [int(rec["lsn"]) for rec in records]
    gaps: list[dict[str, Any]] = []
    for left, right in zip(records, records[1:]):
        prev_lsn, next_lsn = int(left["lsn"]), int(right["lsn"])
        if next_lsn > prev_lsn + 1:
            missing = list(range(prev_lsn + 1, next_lsn))
            gaps.append(
                {
                    "gap_key": "GAP-%d-%d" % (prev_lsn, next_lsn),
                    "gap_no": "GAP-%d-%d" % (prev_lsn, next_lsn),
                    "prev_lsn": prev_lsn,
                    "next_lsn": next_lsn,
                    "missing_lsns": missing,
                    "missing_count": len(missing),
                    "reason": "缺口：日志号从 %d 跳到 %d，空槽 %s"
                    % (prev_lsn, next_lsn, "、".join(str(x) for x in missing)),
                }
            )
    preview = wal_core.replay_segments(list(blobs)) if blobs else None
    return {
        "status": GAP_OPEN if gaps else "齐套",
        "gaps": gaps,
        "lsns": lsns,
        "record_count": len(records),
        "min_lsn": lsns[0] if lsns else None,
        "max_lsn": lsns[-1] if lsns else None,
        "fingerprint": chain_fingerprint(blobs),
        "replay_preview": preview,
    }


def resolve_blobs(payload: dict[str, Any]) -> tuple[list[bytes] | None, str | None]:
    """从请求体解析待安装/补齐的段字节：segments 列表 > hex > seg_no 账册试档。"""
    data = payload or {}
    parts = data.get("segments")
    if isinstance(parts, list) and parts:
        blobs: list[bytes] = []
        for item in parts:
            decoded = wal_core.decode_hex(str(item))
            if decoded.get("status") != "成功":
                return None, decoded.get("reason") or "段十六进制无法解码"
            blobs.append(decoded["data"])
        return blobs, None
    hex_text = data.get("hex")
    if hex_text not in (None, ""):
        decoded = wal_core.decode_hex(str(hex_text))
        if decoded.get("status") != "成功":
            return None, decoded.get("reason") or "段十六进制无法解码"
        return [decoded["data"]], None
    seg_no = data.get("seg_no") or data.get("segment")
    if seg_no:
        with connect() as conn:
            row = conn.execute(
                "SELECT fixture_path FROM wal_segment WHERE seg_no=? ORDER BY id DESC LIMIT 1",
                (str(seg_no),),
            ).fetchone()
        if not row or not row["fixture_path"]:
            return None, "账册里找不到段 %s 的试档文件" % seg_no
        path = Path(row["fixture_path"])
        if not path.is_file():
            return None, "段 %s 的试档文件不存在：%s" % (seg_no, path)
        return [path.read_bytes()], None
    return None, "缺少 WAL 段内容（hex / segments / seg_no 三选一）"


# ---------------------------------------------------------------- 账册写入原语

def _slot_public(row: Any) -> dict[str, Any]:
    item = dict(row)
    try:
        item["missing_lsns"] = json.loads(item.get("missing_lsns") or "[]")
    except (TypeError, ValueError):
        item["missing_lsns"] = []
    return item


def _upsert_slot(conn: Any, gap: dict[str, Any], fingerprint: str, actor: str,
                 seg_no: str | None = None) -> str:
    """在已开启的事务内 upsert 缺口槽；提交链仍带缺口时确保槽位为“缺口”。"""
    ts = now_iso()
    existing = conn.execute(
        "SELECT * FROM gap_slot WHERE gap_key=?", (gap["gap_key"],)
    ).fetchone()
    missing_json = json.dumps(gap["missing_lsns"], ensure_ascii=False)
    if existing is None:
        conn.execute(
            """INSERT INTO gap_slot(gap_no, gap_key, scope, seg_no, prev_lsn, missing_lsn,
               missing_count, next_lsn, missing_lsns, status, reason, fingerprint, actor,
               created_at, updated_at, filled_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                gap["gap_no"], gap["gap_key"], "chain", seg_no,
                int(gap["prev_lsn"]), int(gap["missing_lsns"][0]),
                int(gap["missing_count"]), int(gap["next_lsn"]), missing_json,
                GAP_OPEN, gap["reason"], fingerprint, actor, ts, ts, None,
            ),
        )
        return "inserted"
    if existing["status"] != GAP_OPEN:
        conn.execute(
            """UPDATE gap_slot SET gap_no=?, seg_no=COALESCE(?, seg_no), prev_lsn=?,
               missing_lsn=?, missing_count=?, next_lsn=?, missing_lsns=?, status=?,
               reason=?, fingerprint=?, actor=?, updated_at=?, filled_at=NULL
               WHERE gap_key=?""",
            (
                gap["gap_no"], seg_no, int(gap["prev_lsn"]),
                int(gap["missing_lsns"][0]), int(gap["missing_count"]),
                int(gap["next_lsn"]), missing_json, GAP_OPEN, gap["reason"],
                fingerprint, actor, ts, gap["gap_key"],
            ),
        )
        return "reopened"
    conn.execute(
        "UPDATE gap_slot SET reason=?, fingerprint=?, actor=?, updated_at=? WHERE gap_key=?",
        (gap["reason"], fingerprint, actor, ts, gap["gap_key"]),
    )
    return "updated"


def _add_event(conn: Any, gap_key: str, surface: str, action: str, result: str,
               detail: str, actor: str, ref_no: str | None = None) -> None:
    conn.execute(
        """INSERT INTO gap_event(gap_key, surface, action, result, ref_no, detail, actor, created_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (gap_key, surface, action, result, ref_no, detail, actor, now_iso()),
    )


def _touch_edge(conn: Any, gap_key: str, surface: str, state: str, actor: str,
                detail: str = "", ref_no: str | None = None) -> None:
    """维护 gap_edge  canonical 边（每缺口×每面一条），并发下随事务原子更新。"""
    ts = now_iso()
    row = conn.execute(
        "SELECT * FROM gap_edge WHERE gap_key=? AND surface=?", (gap_key, surface)
    ).fetchone()
    if row is None:
        deny_count = 1 if state == "锁定" else 0
        conn.execute(
            """INSERT INTO gap_edge(gap_key, surface, ref_no, state, deny_count,
               last_detail, actor, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (gap_key, surface, ref_no, state, deny_count, detail, actor, ts, ts),
        )
        return
    deny_count = int(row["deny_count"] or 0) + (1 if state == "锁定" else 0)
    conn.execute(
        """UPDATE gap_edge SET state=?, ref_no=COALESCE(?, ref_no), deny_count=?,
           last_detail=?, actor=?, updated_at=? WHERE id=?""",
        (state, ref_no, deny_count, detail, actor, ts, row["id"]),
    )


def _reconcile_closed_slots(conn: Any, report: dict[str, Any], actor: str,
                            replay_no: str | None) -> list[str]:
    """齐套链覆盖了在册空槽时，把对应槽位自动闭合，并补齐四面一致边。"""
    lsn_set = set(report.get("lsns") or [])
    ts = now_iso()
    closed: list[str] = []
    rows = conn.execute("SELECT * FROM gap_slot WHERE status=?", (GAP_OPEN,)).fetchall()
    for row in rows:
        try:
            missing = json.loads(row["missing_lsns"] or "[]")
        except (TypeError, ValueError):
            missing = []
        if missing and all(int(m) in lsn_set for m in missing):
            conn.execute(
                "UPDATE gap_slot SET status=?, filled_at=?, updated_at=?, fingerprint=? WHERE id=?",
                (GAP_FILLED, ts, ts, report["fingerprint"], row["id"]),
            )
            _add_event(
                conn, row["gap_key"], "ledger", "reconcile", GAP_FILLED,
                "齐套链覆盖空槽 %s，账册自动闭合" % "、".join(str(m) for m in missing), actor,
            )
            _touch_edge(conn, row["gap_key"], "ledger", "一致", actor, "空槽已被齐套链覆盖")
            if replay_no:
                _touch_edge(conn, row["gap_key"], "replay", "一致", actor,
                            "重放主行 %s 账实一致" % replay_no, ref_no=replay_no)
            closed.append(row["gap_key"])
    return closed


def _mark_replay_consistent(conn: Any, report: dict[str, Any], replay_no: str, actor: str) -> list[str]:
    """齐套链重放主行落账后，把链覆盖到的全部缺口槽的重放边改判一致。

    槽位可能已由 fill_slot 先行闭合（_reconcile_closed_slots 只扫“缺口”开槽），
    因此这里不限槽状态，确保重放主行与缺口边账实一致、影子安装不冒充已重放。
    """
    lsn_set = set(report.get("lsns") or [])
    marked: list[str] = []
    for row in conn.execute("SELECT * FROM gap_slot").fetchall():
        try:
            missing = json.loads(row["missing_lsns"] or "[]")
        except (TypeError, ValueError):
            missing = []
        if missing and all(int(m) in lsn_set for m in missing):
            _touch_edge(conn, row["gap_key"], "replay", "一致", actor,
                        "重放主行 %s 账实一致" % replay_no, ref_no=replay_no)
            marked.append(row["gap_key"])
    return marked


# ---------------------------------------------------------------- 读模型

def board() -> dict[str, Any]:
    """四面共用的缺口锁读模型。"""
    with connect() as conn:
        slot_rows = conn.execute("SELECT * FROM gap_slot ORDER BY id ASC").fetchall()
        edge_rows = conn.execute("SELECT * FROM gap_edge ORDER BY id ASC").fetchall()
        event_rows = conn.execute(
            "SELECT * FROM gap_event ORDER BY id DESC LIMIT 60"
        ).fetchall()
        replay_total = conn.execute("SELECT COUNT(*) AS c FROM crash_replay").fetchone()["c"]
        replay_gap = conn.execute(
            "SELECT COUNT(*) AS c FROM crash_replay WHERE replay_no LIKE 'RPL-GAP-%'"
        ).fetchone()["c"]
        ckpt_total = conn.execute("SELECT COUNT(*) AS c FROM wal_checkpoint").fetchone()["c"]
        verify_total = conn.execute("SELECT COUNT(*) AS c FROM replay_verify").fetchone()["c"]
    slots = [_slot_public(row) for row in slot_rows]
    edges = [dict(row) for row in edge_rows]
    events = [dict(row) for row in event_rows]
    for slot in slots:
        slot["edges"] = [e for e in edges if e["gap_key"] == slot["gap_key"]]
    open_slots = [s for s in slots if s["status"] == GAP_OPEN]
    locked = bool(open_slots)
    reason = "；".join(s.get("reason") or "" for s in open_slots)
    surfaces: dict[str, Any] = {}
    for surface in SURFACES:
        surface_edges = [e for e in edges if e["surface"] == surface]
        has_lock = any(e["state"] == "锁定" for e in surface_edges)
        has_ok = any(e["state"] == "一致" for e in surface_edges)
        surfaces[surface] = {
            "title": SURFACE_TITLES[surface],
            "locked": locked,
            "state": "锁定" if locked else ("一致" if has_ok else "待办"),
            "reason": reason if locked else "",
            "edges": surface_edges,
        }
    return {
        "locked": locked,
        "status": GAP_OPEN if locked else "齐套",
        "reason": reason,
        "open_count": len(open_slots),
        "closed_count": len(slots) - len(open_slots),
        "slots": slots,
        "edges": edges,
        "recent_events": events,
        "surfaces": surfaces,
        "counts": {
            "replay_total": int(replay_total),
            "replay_gap_aware": int(replay_gap),
            "checkpoint_total": int(ckpt_total),
            "verify_total": int(verify_total),
        },
        "summary": {"total_slots": len(slots), "open": len(open_slots), "closed": len(slots) - len(open_slots)},
    }


def lock_reason() -> str:
    return board().get("reason") or ""


# ---------------------------------------------------------------- 写口一：重放安装

def install_to_replay(payload: dict[str, Any] | None, actor: str = "system") -> dict[str, Any]:
    """把缺口段/齐套段送进崩溃重放（重放列表写口 + 缺口账册写口共用）。

    缺口仍空时：拒绝、不建重放主行，返回 http_status=409 与缺口拒因；
    齐套时：按链指纹幂等认领并写一条 crash_replay 主行（RPL-GAP-<fp>）。
    """
    payload = payload or {}
    actor = actor or "system"
    blobs, err = resolve_blobs(payload)
    if err:
        return {"accepted": False, "ok": False, "status": "失败", "reason": err,
                "http_status": 400}
    report = scan_chain(blobs)

    with WRITE_LOCK:
        conn = connect()
        item_id: int | None = None
        replay_no: str | None = None
        try:
            conn.execute("BEGIN IMMEDIATE")
            for gap in report["gaps"]:
                seg_no = payload.get("seg_no") if isinstance(payload.get("seg_no"), str) else None
                _upsert_slot(conn, gap, report["fingerprint"], actor, seg_no=seg_no)
                _add_event(
                    conn, gap["gap_key"], "replay", "install_denied", GAP_OPEN,
                    gap["reason"] + "；缺口未补，拒绝把该段装进重放结果", actor,
                )
                # 任一写口检出缺口，四面 canonical 边一并回到锁定，杜绝单边放行/拧花。
                for surface in SURFACES:
                    _touch_edge(conn, gap["gap_key"], surface, "锁定", actor,
                                "四面同锁：" + gap["reason"])
            if report["gaps"]:
                conn.commit()
            else:
                fingerprint = report["fingerprint"]
                claim_key = "replay:" + fingerprint
                claimed = conn.execute(
                    "SELECT * FROM gap_claim WHERE claim_key=?", (claim_key,)
                ).fetchone()
                if claimed is not None:
                    replay_no = claimed["replay_no"]
                    _mark_replay_consistent(conn, report, replay_no, actor)
                    conn.commit()
                else:
                    preview = report.get("replay_preview") or wal_core.replay_segments(blobs)
                    replay_no = "RPL-GAP-" + fingerprint[:12]
                    status = "已重放" if preview.get("status") == "成功" else str(preview.get("status") or "已重放")
                    note = "缺口账册齐套安装 fp=" + fingerprint
                    if preview.get("reason"):
                        note += "；" + str(preview["reason"])
                    ts = now_iso()
                    cur = conn.execute(
                        """INSERT INTO crash_replay(replay_no, ckpt_no, applied, skipped,
                           status, note, actor, created_at, updated_at)
                           VALUES (?,?,?,?,?,?,?,?,?)""",
                        (
                            replay_no,
                            "CKPT-LSN-" + str(preview.get("redo_lsn")),
                            int(preview.get("applied_count", 0) or 0),
                            int(preview.get("skipped_count", 0) or 0),
                            status, note, actor, ts, ts,
                        ),
                    )
                    item_id = int(cur.lastrowid)
                    closed_now = _reconcile_closed_slots(conn, report, actor, replay_no)
                    replay_keys = _mark_replay_consistent(conn, report, replay_no, actor)
                    covered_key = (closed_now or replay_keys or [None])[0]
                    conn.execute(
                        """INSERT INTO gap_claim(claim_key, gap_key, replay_no, actor, created_at)
                           VALUES (?,?,?,?,?)""",
                        (claim_key, covered_key, replay_no, actor, ts),
                    )
                    conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    if report["gaps"]:
        preview = report.get("replay_preview") or {}
        reasons = [g["reason"] for g in report["gaps"]]
        reason = "缺口锁定，禁止安装：" + "；".join(reasons) + "。缺口未补前重放条数不得抬高。"
        return {
            "accepted": False,
            "ok": False,
            "locked": True,
            "status": GAP_OPEN,
            "reason": reason,
            "error": reason,
            "reject_reason": reason,
            "gaps": report["gaps"],
            "shadow": {
                "applied_count": int(preview.get("applied_count", 0) or 0),
                "applied": preview.get("applied", []),
                "note": "缺口另一侧的机械预览（影子安装），不是已重放主行，不计入重放册",
            },
            "board": board(),
            "http_status": 409,
        }

    if item_id is not None:
        audit("crash_replay", item_id, "create",
              "缺口齐套安装 " + str(replay_no) + " actor=" + actor, actor)
        from services import replays_svc
        item = replays_svc.get_item(item_id)
        return {
            "accepted": True, "ok": True, "locked": False, "status": "已重放",
            "reason": "链日志号连续齐套，重放主行已写入 " + str(replay_no),
            "item": item, "replay_no": replay_no, "board": board(), "http_status": 200,
        }

    from services import replays_svc
    item = None
    if replay_no:
        with connect() as conn:
            row = conn.execute("SELECT * FROM crash_replay WHERE replay_no=?", (replay_no,)).fetchone()
            item = dict(row) if row else None
    return {
        "accepted": True, "ok": True, "locked": False, "idempotent": True,
        "status": "已重放", "reason": "同一齐套链已安装过，按指纹幂等返回 " + str(replay_no),
        "item": item or (replays_svc.list_items()[:1] or [None])[0],
        "replay_no": replay_no, "board": board(), "http_status": 200,
    }


# ---------------------------------------------------------------- 写口二：补齐空槽

def fill_slot(payload: dict[str, Any] | None, actor: str = "system") -> dict[str, Any]:
    """用齐套补齐段闭合在册空槽；闭合后四面才解除可安装/可钉锁。"""
    payload = payload or {}
    actor = actor or "system"
    blobs, err = resolve_blobs(payload)
    if err:
        return {"accepted": False, "ok": False, "status": "失败", "reason": err,
                "http_status": 400}
    report = scan_chain(blobs)
    if report["gaps"]:
        reason = "补齐段自身仍有缺口：" + "；".join(g["reason"] for g in report["gaps"])
        return {"accepted": False, "ok": False, "locked": True, "status": GAP_OPEN,
                "reason": reason, "error": reason, "gaps": report["gaps"],
                "board": board(), "http_status": 409}

    wanted_key = payload.get("gap_key") or payload.get("gap_no")
    with WRITE_LOCK:
        conn = connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if wanted_key:
                slot = conn.execute(
                    "SELECT * FROM gap_slot WHERE gap_key=?", (str(wanted_key),)
                ).fetchone()
                if slot is None:
                    conn.rollback()
                    return {"accepted": False, "ok": False, "status": "失败",
                            "reason": "缺口账册里没有空槽 " + str(wanted_key),
                            "http_status": 404}
                try:
                    missing = json.loads(slot["missing_lsns"] or "[]")
                except (TypeError, ValueError):
                    missing = []
                lsn_set = set(report.get("lsns") or [])
                if not missing or not all(int(m) in lsn_set for m in missing):
                    conn.rollback()
                    reason = "补齐链没有覆盖空槽 " + str(slot["gap_key"]) + " 的全部缺失日志号"
                    return {"accepted": False, "ok": False, "locked": True, "status": GAP_OPEN,
                            "reason": reason, "error": reason, "gap_key": slot["gap_key"],
                            "board": board(), "http_status": 409}
                target_keys = [slot["gap_key"]]
            else:
                open_rows = conn.execute(
                    "SELECT * FROM gap_slot WHERE status=?", (GAP_OPEN,)
                ).fetchall()
                target_keys = []
                lsn_set = set(report.get("lsns") or [])
                for row in open_rows:
                    try:
                        missing = json.loads(row["missing_lsns"] or "[]")
                    except (TypeError, ValueError):
                        missing = []
                    if missing and all(int(m) in lsn_set for m in missing):
                        target_keys.append(row["gap_key"])
                if not target_keys:
                    conn.rollback()
                    reason = "没有可闭合的在册空槽：补齐链未覆盖任何缺口槽"
                    return {"accepted": False, "ok": False, "status": "齐套",
                            "reason": reason, "error": reason, "board": board(),
                            "http_status": 409}
            ts = now_iso()
            for key in target_keys:
                conn.execute(
                    "UPDATE gap_slot SET status=?, filled_at=?, updated_at=?, fingerprint=?, reason=? WHERE gap_key=?",
                    (GAP_FILLED, ts, ts, report["fingerprint"],
                     "已由齐套补齐段闭合：日志号连续，空槽已补", key),
                )
                _add_event(conn, key, "ledger", "fill", GAP_FILLED,
                           "补齐段 fp=" + report["fingerprint"] + " 闭合空槽", actor)
                _touch_edge(conn, key, "ledger", "一致", actor, "空槽已补齐，账实一致")
                # 缺口闭合即解除四面锁定：下游三面边转为“待办”，等各自主行落账再改一致。
                for surface, label in (("replay", "重放"), ("checkpoint", "检查点"), ("verify", "校验")):
                    _touch_edge(conn, key, surface, "待办", actor,
                                "缺口已补，" + label + "写口待落账（锁定解除）")
            # 段册同账：若补齐请求点名了在册段，把该段的“缺口”状态一并改判，避免两边账实不符。
            seg_no = payload.get("seg_no")
            if isinstance(seg_no, str) and seg_no.strip():
                conn.execute(
                    """UPDATE wal_segment SET status='已装载', updated_at=?,
                       note=COALESCE(note, '') || ?
                       WHERE seg_no=? AND status IN ('缺口','截断','校验坏')""",
                    (ts, "；缺口账册已补齐 " + "、".join(target_keys), seg_no.strip()),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    return {"accepted": True, "ok": True, "status": GAP_FILLED,
            "reason": "空槽已补齐，重放列表与检查点附页改为可安装/可钉",
            "closed_keys": target_keys, "board": board(), "http_status": 200}


# ---------------------------------------------------------------- 写口三：检查点钉附

def pin_assess(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """检查点附页的齐套评估：缺口未补时 pin_ready=False，绝不预涂可钉。"""
    payload = payload or {}
    if payload.get("hex") or payload.get("segments") or payload.get("seg_no"):
        blobs, err = resolve_blobs(payload)
        if not err:
            report = scan_chain(blobs)
            if report["gaps"]:
                with WRITE_LOCK:
                    conn = connect()
                    try:
                        conn.execute("BEGIN IMMEDIATE")
                        for gap in report["gaps"]:
                            _upsert_slot(conn, gap, report["fingerprint"],
                                         payload.get("actor") or "checkpoint-page")
                        conn.commit()
                    except Exception:
                        conn.rollback()
                        raise
                    finally:
                        conn.close()
    current = board()
    ready = not current["locked"]
    return {
        "pin_ready": ready,
        "accepted": ready,
        "status": "可钉齐套" if ready else GAP_OPEN,
        "reason": ("缺口全部补齐，日志链齐套，检查点可以钉附" if ready else current["reason"]),
        "gaps": [s for s in current["slots"] if s["status"] == GAP_OPEN],
        "board": current,
    }


def pin_execute(payload: dict[str, Any] | None, actor: str = "system") -> dict[str, Any]:
    """执行检查点钉附：缺口锁着时拒绝并记检查点边为“锁定”；齐套才写 wal_checkpoint 主行。"""
    payload = payload or {}
    actor = actor or "system"
    assess = pin_assess(payload)
    if not assess["pin_ready"]:
        with WRITE_LOCK:
            conn = connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                for slot in assess["gaps"]:
                    _add_event(conn, slot["gap_key"], "checkpoint", "pin_denied", GAP_OPEN,
                               "检查点钉附被缺口锁住：" + str(slot.get("reason") or ""), actor)
                    _touch_edge(conn, slot["gap_key"], "checkpoint", "锁定", actor,
                                "缺口未补，不得标可钉齐套")
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        reason = "检查点钉附被缺口锁住：" + assess["reason"]
        return {"accepted": False, "ok": False, "pin_ready": False, "locked": True,
                "status": GAP_OPEN, "reason": reason, "error": reason,
                "gaps": assess["gaps"], "board": board(), "http_status": 409}

    from services import checkpoints_svc
    from datetime import datetime, timezone
    ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    ckpt_no = str(payload.get("ckpt_no") or ("CKPT-PIN-" + ts_tag))
    data = {
        "ckpt_no": str(ckpt_no),
        "seg_no": str(payload.get("seg_no") or "SEG-GAP"),
        "redo_lsn": payload.get("redo_lsn") if payload.get("redo_lsn") not in (None, "") else 21,
        "fuzzy_flag": str(payload.get("fuzzy_flag") or "锐利"),
        "status": str(payload.get("status") or "已钉"),
        "note": str(payload.get("note") or "缺口齐套后钉附，四面账实一致"),
    }
    item = checkpoints_svc.create_item(data, actor)
    with WRITE_LOCK:
        conn = connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            current = board()
            keys = [payload["gap_key"]] if payload.get("gap_key") else [s["gap_key"] for s in current["slots"]]
            for key in keys:
                _add_event(conn, key, "checkpoint", "pin", "一致",
                           "检查点主行 %s 钉附" % data["ckpt_no"], actor, ref_no=data["ckpt_no"])
                _touch_edge(conn, key, "checkpoint", "一致", actor,
                            "齐套可钉，钉附主行 %s" % data["ckpt_no"], ref_no=data["ckpt_no"])
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    return {"accepted": True, "ok": True, "pin_ready": True, "status": "已钉",
            "reason": "缺口已闭合，检查点钉附齐套：" + data["ckpt_no"],
            "item": item, "ckpt_no": data["ckpt_no"], "board": board(), "http_status": 200}


# ---------------------------------------------------------------- 写口四：复原校验放行

def release_install(payload: dict[str, Any] | None, actor: str = "system") -> dict[str, Any]:
    """复原校验卡片的“放行安装”：有缺口时不放行，并把校验边记为锁定。"""
    payload = payload or {}
    actor = actor or "system"
    current = board()
    if current["locked"]:
        with WRITE_LOCK:
            conn = connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                for slot in current["slots"]:
                    if slot["status"] != GAP_OPEN:
                        continue
                    _add_event(conn, slot["gap_key"], "verify", "release_denied", GAP_OPEN,
                               "复原校验卡片拒绝放行安装：" + str(slot.get("reason") or ""), actor)
                    _touch_edge(conn, slot["gap_key"], "verify", "锁定", actor,
                                "缺口未补，复原校验不得放行安装")
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        reason = "复原校验卡片不放行：" + current["reason"]
        return {"accepted": False, "ok": False, "released": False, "locked": True,
                "status": GAP_OPEN, "reason": reason, "error": reason,
                "gaps": [s for s in current["slots"] if s["status"] == GAP_OPEN],
                "board": board(), "http_status": 409}

    verify_no = payload.get("verify_no")
    with WRITE_LOCK:
        conn = connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            for slot in current["slots"]:
                _add_event(conn, slot["gap_key"], "verify", "release", "一致",
                           "缺口闭合，复原校验卡片放行安装" + ("；校验号 " + str(verify_no) if verify_no else ""),
                           actor, ref_no=str(verify_no) if verify_no else None)
                _touch_edge(conn, slot["gap_key"], "verify", "一致", actor,
                            "齐套，放行安装", ref_no=str(verify_no) if verify_no else None)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    return {"accepted": True, "ok": True, "released": True, "status": "通过",
            "reason": "缺口已闭合，复原校验卡片放行安装", "verify_no": verify_no,
            "board": board(), "http_status": 200}


# ---------------------------------------------------------------- 首屏播种

def seed_gap_state() -> dict[str, Any]:
    """把试档 gap.bin 的空槽预登进缺口账册（幂等），并补登 SEG-GAP 段册。"""
    fixture_dir = Path(__file__).resolve().parents[1] / "fixtures"
    blob = wal_core.scenario_gap()
    report = scan_chain([blob])
    with WRITE_LOCK:
        conn = connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            for gap in report["gaps"]:
                _upsert_slot(conn, gap, report["fingerprint"], "seeder", seg_no="SEG-GAP")
                detected = conn.execute(
                    "SELECT COUNT(*) AS c FROM gap_event WHERE gap_key=? AND action='detect'",
                    (gap["gap_key"],),
                ).fetchone()["c"]
                if not detected:
                    _add_event(conn, gap["gap_key"], "ledger", "detect", GAP_OPEN,
                               "试档 gap.bin 检出空槽日志号 22", "seeder")
                _touch_edge(conn, gap["gap_key"], "ledger", GAP_OPEN, "seeder",
                            "缺口账册初始空槽")
                _touch_edge(conn, gap["gap_key"], "replay", "锁定", "seeder",
                            "首屏同锁：缺口未补，重放写口拒绝安装")
                _touch_edge(conn, gap["gap_key"], "checkpoint", "锁定", "seeder",
                            "检查点附页不得预涂可钉色")
                _touch_edge(conn, gap["gap_key"], "verify", "锁定", "seeder",
                            "复原校验卡片不得放行安装")
            seg = conn.execute("SELECT id FROM wal_segment WHERE seg_no=?", ("SEG-GAP",)).fetchone()
            if seg is None:
                ts = now_iso()
                conn.execute(
                    """INSERT INTO wal_segment(seg_no, inst_code, start_lsn, byte_len,
                       fixture_path, status, note, actor, created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    ("SEG-GAP", "ORD-01", 20.0, float(len(blob)),
                     str(fixture_dir / "gap.bin"), GAP_OPEN,
                     "seed-gap-empty-slot-22", "seeder", ts, ts),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    return board()
