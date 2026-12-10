# -*- coding: utf-8 -*-
from __future__ import annotations

RULES = [{'slug': 'instances', 'table': 'db_instance', 'title': '库实例册', 'hint': '先登记库实例和页宽，后面的日志段都挂在这个代号上。', 'status': '在册'}, {'slug': 'segments', 'table': 'wal_segment', 'title': 'WAL段装载', 'hint': '段号必须递增，试档要能按 WAL1 段头读出记录。', 'status': '在册'}, {'slug': 'checkpoints', 'table': 'wal_checkpoint', 'title': '检查点钉', 'hint': '重做起点不能超过段内最大日志号，模糊检查点允许起点之后的页只写一半。', 'status': '在册'}, {'slug': 'torns', 'table': 'torn_page', 'title': '撕裂页探测', 'hint': '整页两半日志号不一致就保持撕裂，不能当完好页安装。', 'status': '在册'}, {'slug': 'replays', 'table': 'crash_replay', 'title': '崩溃重放', 'hint': '只重放已提交且不早于重做起点的写入，打开未提交的事务整笔留下。', 'status': '在册'}, {'slug': 'verifies', 'table': 'replay_verify', 'title': '复原校验', 'hint': '复原日志号要对上期望值，撕裂、缺口、截断、校验坏都不能升正。', 'status': '在册'}, {'slug': 'promotes', 'table': 'wal_promote', 'title': '升正放行', 'hint': '还有撕裂页或校验未过时，升正按钮必须停住。', 'status': '在册'}]


def rules_bundle() -> dict:
    return {"count": len(RULES), "items": RULES}


def all_rule_entries() -> list[dict]:
    return list(RULES)
