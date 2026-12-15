from sqlalchemy import event


def test_public_edge_cache_and_private_security_headers():
    import app as app_mod
    import models

    client = app_mod.app.test_client()

    # 1. /api/public/assistant/faq should be edge-cacheable and RAM-cached (0 SQL on warm hit)
    q_count = {"n": 0}

    def _count(conn, cursor, statement, parameters, context, executemany):
        q_count["n"] += 1

    event.listen(models.engine, "before_cursor_execute", _count)
    try:
        r1 = client.get("/api/public/assistant/faq")
        assert r1.status_code == 200
        cc1 = r1.headers.get("Cache-Control", "")
        assert cc1.startswith("public"), cc1
        assert "no-store" not in cc1
        assert "Set-Cookie" not in r1.headers

        q_count["n"] = 0
        r2 = client.get("/api/public/assistant/faq")
        assert r2.status_code == 200
        assert q_count["n"] == 0, f"Expected 0 SQL on warm FAQ hit, got {q_count['n']}"
    finally:
        event.remove(models.engine, "before_cursor_execute", _count)

    # 2. Anonymous /api/public/notifications (no ?orders) -> public edge cache
    rn_pub = client.get("/api/public/notifications")
    assert rn_pub.status_code == 200
    assert rn_pub.headers.get("Cache-Control", "").startswith("public")
    assert "Set-Cookie" not in rn_pub.headers

    # 3. Personalized /api/public/notifications?orders=TT123456 -> strictly private, no-store
    rn_priv = client.get("/api/public/notifications?orders=TT123456")
    assert rn_priv.status_code == 200
    cc_priv = rn_priv.headers.get("Cache-Control", "")
    assert "private" in cc_priv and "no-store" in cc_priv, cc_priv

    # 4. Admin login & API remain strictly private, no-store
    ra = client.get("/admin/login")
    assert ra.status_code == 200
    assert "no-store" in ra.headers.get("Cache-Control", "")
