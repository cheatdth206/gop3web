import json
import re
import uuid
from html.parser import HTMLParser

import models
from app import app


class _DomStructureInspector(HTMLParser):
    """Lightweight HTML parser to inspect element IDs, classes, data attributes, and nesting."""

    def __init__(self):
        super().__init__()
        self.stack = []
        self.found_ids = set()
        self.panel_guide_ancestors = None
        self.guide_topics = set()
        self.faq_item_count = 0
        self.has_guide_search_inside_panel = False

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        el_id = attr_map.get("id") or ""
        cls_list = set((attr_map.get("class") or "").split())
        if el_id:
            self.found_ids.add(el_id)

        ancestor_ids = [item[1] for item in self.stack if item[1]]
        if el_id == "panel-guide":
            self.panel_guide_ancestors = list(ancestor_ids)

        in_guide_panel = "panel-guide" in ancestor_ids or el_id == "panel-guide"
        if in_guide_panel:
            topic = attr_map.get("data-guide-topic")
            if topic and "guide-card" in cls_list:
                self.guide_topics.add(topic)
            if "guide-faq-item" in cls_list:
                self.faq_item_count += 1
            if el_id == "guideSearchInput":
                self.has_guide_search_inside_panel = True

        void_tags = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
        if tag.lower() not in void_tags:
            self.stack.append((tag.lower(), el_id))

    def handle_endtag(self, tag):
        t = tag.lower()
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == t:
                del self.stack[i:]
                break


def test_homepage_renders_standalone_guide_tab_8_topics_and_6_faqs():
    client = app.test_client()
    with client.get("/") as resp:
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)

    parser = _DomStructureInspector()
    parser.feed(html)

    assert "tab-guide" in parser.found_ids
    assert "mobile-tab-guide" in parser.found_ids
    assert "panel-guide" in parser.found_ids
    assert "guideSearchInput" in parser.found_ids
    assert parser.has_guide_search_inside_panel is True

    # #panel-guide MUST be standalone — NEVER nested inside #panel-tools or #panel-lookup
    assert parser.panel_guide_ancestors is not None
    assert "panel-tools" not in parser.panel_guide_ancestors
    assert "panel-lookup" not in parser.panel_guide_ancestors

    expected_topics = {"checkout", "lienquan", "locket", "mxh", "premium", "giftcode", "voucher", "lookup"}
    assert expected_topics.issubset(parser.guide_topics), f"Missing topics: {expected_topics - parser.guide_topics}"
    assert parser.faq_item_count == 6


def test_public_visit_tracks_guide_tab_and_aliases_in_traffic_analytics():
    models.init_db()
    client = app.test_client()
    browser_ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"

    # Snapshot baseline daily stats so we restore cleanly after test
    db = models.SessionLocal()
    vids = []
    try:
        db.query(models.VisitorPresence).delete()
        db.query(models.MonthlyVisitorDedup).delete()
        db.query(models.DailyTrafficStat).delete()
        db.commit()
    finally:
        db.close()

    try:
        for raw_tab in ("guide", "huongdan", "faq"):
            vid = f"guide_qa_{uuid.uuid4().hex[:12]}"
            vids.append(vid)
            r = client.post(
                "/api/public/visit",
                json={"vid": vid, "is_new_session": True, "tab": raw_tab},
                headers={"User-Agent": browser_ua},
                environ_base={"REMOTE_ADDR": "198.51.100.145"},
            )
            assert r.status_code == 204

        db = models.SessionLocal()
        try:
            for vid in vids:
                vp = db.query(models.VisitorPresence).filter_by(visitor_id=vid).first()
                assert vp is not None
                assert vp.last_tab == "guide"

            summary = models.get_traffic_analytics_summary(db)
            monthly = summary.get("monthly") or {}
            for key_name in ("top_tabs_30d", "top_tabs_month"):
                tabs = monthly.get(key_name) or []
                guide_entry = next((t for t in tabs if t.get("key") == "guide"), None)
                assert guide_entry is not None, f"Missing 'guide' in monthly.{key_name}: {tabs}"
                assert guide_entry["label"] == "Hướng dẫn sử dụng"
                assert int(guide_entry["views"]) == 3
                assert not any(t.get("key") == "other" for t in tabs)
        finally:
            db.close()
    finally:
        db = models.SessionLocal()
        try:
            db.query(models.VisitorPresence).delete()
            db.query(models.MonthlyVisitorDedup).delete()
            db.query(models.DailyTrafficStat).delete()
            db.commit()
        finally:
            db.close()
