from scripts.export_openapi import OPENAPI_PATH, render_openapi


def test_openapi_snapshot_matches_live_schema():
    assert OPENAPI_PATH.read_text(encoding="utf-8") == render_openapi()
