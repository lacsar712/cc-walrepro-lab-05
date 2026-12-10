# -*- coding: utf-8 -*-
from pathlib import Path

from services.wal_core import (
    parse_segment,
    replay_and_verify,
    replay_segments,
    scenario_bad_crc,
    scenario_bad_mark,
    scenario_ckpt_beyond,
    scenario_consistent,
    scenario_gap,
    scenario_torn,
    scenario_truncated,
    torn_view,
    verify_restore,
)


def test_consistent_replay_stops_at_109():
    blob = scenario_consistent()
    parsed = parse_segment(blob)
    assert parsed["status"] == "成功"
    assert parsed["header"]["record_count"] == 11
    assert parsed["checkpoints"][0]["redo_lsn"] == 101
    replay = replay_segments([blob])
    assert replay["status"] == "成功"
    assert replay["redo_lsn"] == 101
    assert replay["final_lsn"] == 109
    assert replay["applied_count"] == 3
    assert replay["pages"]["1"]["installed"] is True
    assert replay["pages"]["1"]["torn"] is False
    assert "2" not in replay["pages"]
    assert replay["pages"]["3"]["installed"] is True
    assert verify_restore(replay, 109)["status"] == "通过"
    assert verify_restore(replay, 1)["promote_ok"] is False


def test_torn_page_blocks_promote():
    blob = scenario_torn()
    view = torn_view(blob)
    assert view["status"] == "撕裂"
    assert view["torn_pages"][0]["page_no"] == 7
    assert view["torn_pages"][0]["gap"] == 27
    replay = replay_segments([blob])
    assert replay["status"] == "撕裂"
    assert replay["applied_count"] == 0
    verdict = verify_restore(replay, replay["final_lsn"])
    assert verdict["promote_ok"] is False


def test_truncated_bad_mark_and_crc_are_graceful():
    truncated = parse_segment(scenario_truncated())
    assert truncated["status"] == "截断"
    assert "截断" in truncated["reason"]
    marked = parse_segment(scenario_bad_mark())
    assert marked["status"] == "失败"
    assert "段头" in marked["reason"]
    empty = parse_segment(b"")
    assert empty["status"] == "失败"
    crc = replay_segments([scenario_bad_crc()])
    assert crc["status"] == "校验坏"
    beyond = replay_segments([scenario_ckpt_beyond()])
    assert beyond["status"] == "失败"
    assert "超出" in beyond["reason"]


def test_gap_and_fixture_file():
    replay = replay_segments([scenario_gap()])
    assert replay["status"] == "缺口"
    assert replay["applied_count"] == 1
    paired = replay_and_verify([scenario_gap()], 23)
    assert paired["verify"]["promote_ok"] is False
    fixture = Path(__file__).resolve().parents[1] / "backend" / "fixtures" / "consistent.bin"
    assert fixture.is_file()
    assert fixture.read_bytes() == scenario_consistent()
