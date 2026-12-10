# -*- coding: utf-8 -*-
def test_seed_fills_seven_tables(tmp_path, monkeypatch):
    monkeypatch.setenv("WALREPRO_DATA", str(tmp_path))
    from seed import seed_data
    from db import connect

    seed_data()
    with connect() as conn:
        counts = {
            "db_instance": conn.execute("SELECT COUNT(*) AS c FROM db_instance").fetchone()["c"],
            "wal_segment": conn.execute("SELECT COUNT(*) AS c FROM wal_segment").fetchone()["c"],
            "wal_checkpoint": conn.execute("SELECT COUNT(*) AS c FROM wal_checkpoint").fetchone()["c"],
            "torn_page": conn.execute("SELECT COUNT(*) AS c FROM torn_page").fetchone()["c"],
            "crash_replay": conn.execute("SELECT COUNT(*) AS c FROM crash_replay").fetchone()["c"],
            "replay_verify": conn.execute("SELECT COUNT(*) AS c FROM replay_verify").fetchone()["c"],
            "wal_promote": conn.execute("SELECT COUNT(*) AS c FROM wal_promote").fetchone()["c"],
        }
    assert counts["db_instance"] >= 2
    assert all(value >= 1 for value in counts.values())
    from services.wal_gate import board, promote_check
    desk = board()
    assert desk["bundle_count"] == 7
    assert all(item["count"] == 25 for item in desk["bundles"])
    blocked = promote_check("VER-01")
    assert blocked["promote_ok"] is False
    assert "撕裂" in blocked["reason"]
