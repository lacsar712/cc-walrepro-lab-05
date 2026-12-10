# -*- coding: utf-8 -*-
"""联读门闩 · 预写日志崩溃重放。"""
from __future__ import annotations

from importlib import import_module
from typing import Any

from db import connect

BUNDLE_CALLS = [
    ("instances_svc", "inst_bundle"),
    ("segments_svc", "segs_bundle"),
    ("checkpoints_svc", "ckpt_bundle"),
    ("torns_svc", "torn_bundle"),
    ("replays_svc", "rply_bundle"),
    ("verifies_svc", "verf_bundle"),
    ("promotes_svc", "prom_bundle")
]
BAD_STATUS = ('撕裂', '截断', '校验坏', '缺口', '未过', '阻塞')


def snapshot(ref: str = "") -> dict[str, Any]:
    packs = {}
    with connect() as conn:
        packs["instances"] = conn.execute("SELECT * FROM db_instance ORDER BY id DESC LIMIT 8").fetchall()
        packs["segments"] = conn.execute("SELECT * FROM wal_segment ORDER BY id DESC LIMIT 8").fetchall()
        packs["checkpoints"] = conn.execute("SELECT * FROM wal_checkpoint ORDER BY id DESC LIMIT 8").fetchall()
        packs["torns"] = conn.execute("SELECT * FROM torn_page ORDER BY id DESC LIMIT 8").fetchall()
        packs["replays"] = conn.execute("SELECT * FROM crash_replay ORDER BY id DESC LIMIT 8").fetchall()
        packs["verifies"] = conn.execute("SELECT * FROM replay_verify ORDER BY id DESC LIMIT 8").fetchall()
        packs["promotes"] = conn.execute("SELECT * FROM wal_promote ORDER BY id DESC LIMIT 8").fetchall()
        try:
            packs["gaps"] = conn.execute("SELECT * FROM gap_slot ORDER BY id DESC LIMIT 8").fetchall()
        except Exception:
            packs["gaps"] = []
    pages = {key: [dict(row) for row in rows] for key, rows in packs.items()}
    titles = {
        "instances": "库实例册",
        "segments": "WAL段装载",
        "checkpoints": "检查点钉",
        "torns": "撕裂页探测",
        "replays": "崩溃重放",
        "verifies": "复原校验",
        "promotes": "升正放行",
        "gaps": "缺口账册",
    }
    checks = []
    for key, rows in pages.items():
        ok = bool(rows)
        detail = ("已有记录" if ok else "尚无记录")
        if ref:
            detail = detail + " · 引用=" + ref
        checks.append({"title": titles[key], "ok": ok, "detail": detail})
    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": pages,
        "rules": rules_bundle(),
        "readiness": {"summary_zh": "预写重放链齐套概览", "checks": checks},
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for check in snap["readiness"]["checks"]:
        if not check["ok"]:
            items.append({"kind": "缺册", "ref": check["title"], "text": check["detail"]})
    queries = [
        ("db_instance", "库实例册"),
        ("wal_segment", "WAL段装载"),
        ("wal_checkpoint", "检查点钉"),
        ("torn_page", "撕裂页探测"),
        ("crash_replay", "崩溃重放"),
        ("replay_verify", "复原校验"),
        ("wal_promote", "升正放行"),
    ]
    holders = ",".join("?" for _ in BAD_STATUS)
    for table, title in queries:
        with connect() as conn:
            bad = conn.execute(
                "SELECT count(*) AS c FROM " + table + " WHERE status IN (" + holders + ")",
                BAD_STATUS,
            ).fetchone()["c"]
        if bad:
            items.append({"kind": "未闭合", "ref": title, "text": "有" + str(bad) + "条撕裂、截断、缺口或未过"})
    try:
        with connect() as gap_conn:
            open_gaps = gap_conn.execute(
                "SELECT gap_key, reason FROM gap_slot WHERE status=?", ("缺口",)
            ).fetchall()
        for gap in open_gaps:
            items.append({"kind": "缺口未闭", "ref": "缺口账册",
                           "text": str(gap["reason"] or gap["gap_key"]) + "；四面同锁，补齐前禁止安装/钉附/放行"})
    except Exception:
        pass
    from services.rules import all_rule_entries
    for entry in all_rule_entries():
        items.append({"kind": "规则提示", "ref": entry["slug"], "text": entry["hint"]})
    return {"count": len(items), "items": items}


def collect_bundles() -> list[dict[str, Any]]:
    found = []
    for mod_name, fn_name in BUNDLE_CALLS:
        module = import_module("services." + mod_name)
        lines = getattr(module, fn_name)()
        found.append({"module": mod_name, "lines": lines, "count": len(lines)})
    return found


def board() -> dict[str, Any]:
    bundles = collect_bundles()
    from services.rules import rules_bundle
    return {
        "title": "预写重放台",
        "chain": "库实例册 → WAL段装载 → 检查点钉 → 撕裂页探测 → 崩溃重放 → 复原校验 → 升正放行",
        "triage": triage(),
        "rules": rules_bundle(),
        "bundles": bundles,
        "bundle_count": len(bundles),
    }


def promote_check(verify_no: str) -> dict[str, Any]:
    key = (verify_no or "").strip()
    if not key:
        return {"status": "阻塞", "promote_ok": False, "reason": "要先点名一条复原校验"}
    with connect() as conn:
        row = conn.execute("SELECT * FROM replay_verify WHERE verify_no=?", (key,)).fetchone()
        torns = conn.execute("SELECT torn_no, page_no, half_gap, status FROM torn_page WHERE status=?", ("撕裂",)).fetchall()
        segments = conn.execute(
            "SELECT seg_no, status FROM wal_segment WHERE status IN ('截断','校验坏','缺口')"
        ).fetchall()
        try:
            open_gaps = conn.execute(
                "SELECT gap_key, reason FROM gap_slot WHERE status=?", ("缺口",)
            ).fetchall()
        except Exception:
            open_gaps = []
    if not row:
        return {"status": "阻塞", "promote_ok": False, "reason": "找不到校验号 " + key}
    reasons = []
    if row["status"] != "通过":
        reasons.append("校验 " + key + " 当前是" + str(row["status"]) + "，不是通过")
    if int(row["expect_lsn"]) != int(row["got_lsn"]):
        reasons.append("期望日志号与实测日志号不一致")
    if torns:
        reasons.append("仍有 " + str(len(torns)) + " 条撕裂页未改判完好")
    if segments:
        reasons.append("仍有 " + str(len(segments)) + " 段处于截断、校验坏或缺口")
    if open_gaps:
        reasons.append("仍有 " + str(len(open_gaps)) + " 个日志号缺口未补（"
                       + "；".join(str(g["reason"] or g["gap_key"]) for g in open_gaps) + "），四面同锁不得放行")
    if reasons:
        return {
            "status": "阻塞",
            "promote_ok": False,
            "reason": "；".join(reasons),
            "verify": dict(row),
            "open_torns": [dict(item) for item in torns],
        }
    return {
        "status": "已升正",
        "promote_ok": True,
        "reason": "校验通过且没有未处理的撕裂页，可以升正",
        "verify": dict(row),
    }
