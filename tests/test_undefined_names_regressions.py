"""Names that were used without being imported: each one only failed when its branch actually ran."""
import types

import models


def test_admin_watchdog_run_uses_the_saved_config(admin_client, monkeypatch):
    import app as app_mod
    from services import admin_watchdog

    seen = {}
    monkeypatch.setattr(app_mod, "tangtim_fetch_balance", lambda: (125000, "VND", ""))
    monkeypatch.setattr(admin_watchdog, "run_admin_watchdog_checks",
                        lambda cfg=None, tangtim_balance=None: seen.update(cfg=cfg, balance=tangtim_balance) or {"ok": True})

    response = admin_client.post("/api/admin/watchdog/run")

    assert response.status_code == 200 and response.get_json() == {"ok": True}
    assert seen["balance"] == 125000 and isinstance(seen["cfg"], dict)


def test_review_summary_accepts_a_review_without_a_date(monkeypatch):
    import app as app_mod

    review = types.SimpleNamespace(id=1, order_id="DH-NO-DATE", service_type="mxh", customer_name="QA TEST",
                                   rating=5, comment="ok", created_at=None)

    class Query:
        def __init__(self, rows):
            self.rows = rows

        def all(self):
            return self.rows

        def filter(self, *a, **k):
            return Query([])

        def filter_by(self, **k):
            return Query([])

        def count(self):
            return 0

    session = types.SimpleNamespace(query=lambda model: Query([review] if model is models.Review else []),
                                    rollback=lambda: None, close=lambda: None)
    monkeypatch.setattr(models, "SessionLocal", lambda: session)
    app_mod.ram_cache_set("seo:public_reviews_summary", None, ttl=0)

    with app_mod.app.test_request_context("/"):
        summary = app_mod._query_public_reviews_summary()

    assert summary["total_reviews"] == 1 and summary["avg_rating"] == 5.0
    app_mod.ram_cache_set("seo:public_reviews_summary", None, ttl=0)
