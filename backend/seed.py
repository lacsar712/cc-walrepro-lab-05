# -*- coding: utf-8 -*-
from __future__ import annotations

from pathlib import Path

from auth import ensure_users
from db import connect, ensure_db, now_iso

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def ensure_fixtures() -> dict[str, int]:
    from services.wal_core import write_fixture_set
    return write_fixture_set(FIXTURES)


def seed_data() -> None:
    ensure_users()
    ensure_db()
    sizes = ensure_fixtures()
    with connect() as conn:
        count = conn.execute("SELECT COUNT(*) AS c FROM db_instance").fetchone()["c"]
        if count:
            _seed_gap_ledger()
            return
        ts = now_iso()
        conn.execute(
            "INSERT INTO db_instance(inst_code, engine_name, page_bytes, wal_dir, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ["ORD-01", "heap", 64.0, "/var/lib/wal/ord", "在册", "seed-orders", "seeder", ts, ts],
        )
        conn.execute(
            "INSERT INTO db_instance(inst_code, engine_name, page_bytes, wal_dir, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ["ORD-02", "heap", 64.0, "/var/lib/wal/ord2", "草稿", "seed-standby", "seeder", ts, ts],
        )
        conn.execute(
            "INSERT INTO wal_segment(seg_no, inst_code, start_lsn, byte_len, fixture_path, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            ["SEG-01", "ORD-01", 100.0, float(sizes["consistent.bin"]), str(FIXTURES / "consistent.bin"), "已装载", "seed-consistent", "seeder", ts, ts],
        )
        conn.execute(
            "INSERT INTO wal_segment(seg_no, inst_code, start_lsn, byte_len, fixture_path, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            ["SEG-TORN", "ORD-01", 10.0, float(sizes["torn.bin"]), str(FIXTURES / "torn.bin"), "撕裂", "seed-torn", "seeder", ts, ts],
        )
        conn.execute(
            "INSERT INTO wal_segment(seg_no, inst_code, start_lsn, byte_len, fixture_path, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            ["SEG-TRUNC", "ORD-01", 1.0, float(sizes["truncated.bin"]), str(FIXTURES / "truncated.bin"), "截断", "seed-trunc", "seeder", ts, ts],
        )
        conn.execute(
            "INSERT INTO wal_segment(seg_no, inst_code, start_lsn, byte_len, fixture_path, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            ["SEG-CRC", "ORD-02", 1.0, float(sizes["bad_crc.bin"]), str(FIXTURES / "bad_crc.bin"), "校验坏", "seed-crc", "seeder", ts, ts],
        )
        conn.execute(
            "INSERT INTO wal_checkpoint(ckpt_no, seg_no, redo_lsn, fuzzy_flag, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ["CKPT-01", "SEG-01", 101.0, "模糊", "已钉", "seed-redo-101", "seeder", ts, ts],
        )
        conn.execute(
            "INSERT INTO wal_checkpoint(ckpt_no, seg_no, redo_lsn, fuzzy_flag, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ["CKPT-FAR", "SEG-01", 9999.0, "锐利", "阻塞", "seed-beyond", "seeder", ts, ts],
        )
        conn.execute(
            "INSERT INTO torn_page(torn_no, seg_no, page_no, half_gap, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ["TORN-07", "SEG-TORN", 7.0, 27.0, "撕裂", "seed-half-gap", "seeder", ts, ts],
        )
        conn.execute(
            "INSERT INTO torn_page(torn_no, seg_no, page_no, half_gap, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ["TORN-01", "SEG-01", 1.0, 0.0, "完好", "seed-even-halves", "seeder", ts, ts],
        )
        conn.execute(
            "INSERT INTO crash_replay(replay_no, ckpt_no, applied, skipped, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ["RPL-01", "CKPT-01", 3.0, 8.0, "已重放", "seed-applied-3", "seeder", ts, ts],
        )
        conn.execute(
            "INSERT INTO crash_replay(replay_no, ckpt_no, applied, skipped, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ["RPL-02", "CKPT-FAR", 0.0, 0.0, "阻塞", "seed-blocked", "seeder", ts, ts],
        )
        conn.execute(
            "INSERT INTO replay_verify(verify_no, replay_no, expect_lsn, got_lsn, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ["VER-01", "RPL-01", 109.0, 109.0, "通过", "seed-match", "seeder", ts, ts],
        )
        conn.execute(
            "INSERT INTO replay_verify(verify_no, replay_no, expect_lsn, got_lsn, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ["VER-02", "RPL-02", 200.0, 0.0, "未过", "seed-mismatch", "seeder", ts, ts],
        )
        conn.execute(
            "INSERT INTO wal_promote(promo_no, verify_no, signer, seal, status, note, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ["PRM-01", "VER-01", "值班员", "未盖印", "草稿", "seed-hold", "seeder", ts, ts],
        )
        conn.commit()
    _seed_gap_ledger()


def _seed_gap_ledger() -> None:
    """把日志号缺口试档预登进缺口账册，四面首屏即同锁（幂等）。"""
    try:
        from services.gap_ledger import seed_gap_state
        seed_gap_state()
    except Exception as exc:  # 缺口播种失败不应拖垮整站启动
        print("gap ledger seed skipped:", exc)
