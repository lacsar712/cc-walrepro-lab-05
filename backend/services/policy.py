# -*- coding: utf-8 -*-
from __future__ import annotations

ALLOWED = {
    'db_instance': ['草稿', '在册', '已装载', '已钉', '撕裂', '完好', '重放中', '已重放', '待重放', '待验', '通过', '未过', '已升正', '截断', '校验坏', '缺口', '阻塞'],
    'wal_segment': ['草稿', '在册', '已装载', '已钉', '撕裂', '完好', '重放中', '已重放', '待重放', '待验', '通过', '未过', '已升正', '截断', '校验坏', '缺口', '阻塞'],
    'wal_checkpoint': ['草稿', '在册', '已装载', '已钉', '撕裂', '完好', '重放中', '已重放', '待重放', '待验', '通过', '未过', '已升正', '截断', '校验坏', '缺口', '阻塞'],
    'torn_page': ['草稿', '在册', '已装载', '已钉', '撕裂', '完好', '重放中', '已重放', '待重放', '待验', '通过', '未过', '已升正', '截断', '校验坏', '缺口', '阻塞'],
    'crash_replay': ['草稿', '在册', '已装载', '已钉', '撕裂', '完好', '重放中', '已重放', '待重放', '待验', '通过', '未过', '已升正', '截断', '校验坏', '缺口', '阻塞'],
    'replay_verify': ['草稿', '在册', '已装载', '已钉', '撕裂', '完好', '重放中', '已重放', '待重放', '待验', '通过', '未过', '已升正', '截断', '校验坏', '缺口', '阻塞'],
    'wal_promote': ['草稿', '在册', '已装载', '已钉', '撕裂', '完好', '重放中', '已重放', '待重放', '待验', '通过', '未过', '已升正', '截断', '校验坏', '缺口', '阻塞']
}


def validate_status(table: str, status: str) -> None:
    allowed = ALLOWED.get(table)
    if allowed is None:
        return
    if status not in allowed:
        raise ValueError("状态不允许: " + str(status))


def transition_note(table: str, old: str, new: str) -> str:
    return str(table) + " " + str(old) + " -> " + str(new)


def policy_bundle() -> dict:
    return {
        "product": "cc-walrepro-lab",
        "title": "预写重放台",
        "chain": "库实例册 → WAL段装载 → 检查点钉 → 撕裂页探测 → 崩溃重放 → 复原校验 → 升正放行",
        "port": 15200,
        "tables": list(ALLOWED.keys()),
    }
