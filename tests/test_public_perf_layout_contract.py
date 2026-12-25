"""Focused contracts for first-paint layout and reuse of the real catalog snapshot."""
import re

from services import catalog_registry


def test_service_catalog_map_can_reuse_exact_snapshot(monkeypatch):
    calls=[]
    def fresh(*a,**kw):
        calls.append(1)
        return [{"key":"mxh","enabled":True}]
    monkeypatch.setattr(catalog_registry,"get_services_catalog",fresh)
    snapshot=[{"key":"locket","enabled":False},{"key":"mxh","enabled":True}]
    mapped=catalog_registry.get_services_catalog_map(catalog=snapshot)
    assert mapped=={row["key"]:row for row in snapshot}
    assert not calls
    assert catalog_registry.get_services_catalog_map()["mxh"]["enabled"] is True
    assert calls==[1]


def test_first_paint_mxh_step2_and_panel_css_without_affecting_home():
    from app import app
    client=app.test_client()
    home=client.get("/")
    mxh=client.get("/?tab=mxh")
    other=client.get("/?tab=locket")
    for r in (home,mxh,other):
        assert r.status_code==200
    h=home.get_data(as_text=True)
    m=mxh.get_data(as_text=True)
    o=other.get_data(as_text=True)
    def body_classes(html):
        return re.search(r'<body class="([^"]+)"',html).group(1).split()
    assert "lh-step2-open" not in body_classes(h)
    assert "lh-step2-open" in body_classes(m)
    assert "lh-step2-open" not in body_classes(o)
    assert re.search(r'<link[^>]*mxh_checkout_refresh\.css[^>]*media="print"[^>]*data-mxh-deferred',h)
    assert not re.search(r'<link[^>]*mxh_checkout_refresh\.css[^>]*data-mxh-deferred',m)
    assert 'id="panel-mxh"' in m and 'id="mxhQtyInput"' in m


def test_lookup_and_blog_keep_actual_fields_content_with_stable_slots():
    from app import app
    client=app.test_client()
    lookup=client.get("/tra-cuu")
    blog=client.get("/blog")
    assert lookup.status_code==200 and blog.status_code==200
    l=lookup.get_data(as_text=True); b=blog.get_data(as_text=True)
    assert '"dth-auth-sub lookup-auth-guest"' in l
    assert "lookupHeading .hl { display: block; }" in l
    assert 'id="strictLookupForm"' in l and 'id="lookupOrderCode"' in l and 'href="/dang-nhap?next=/tra-cuu"' in l
    assert 'class="blog-title-prefix"' in b and 'id="blogFeaturedSection"' in b
    assert '#blogFeaturedSection .dth-tool-mini-card > span' in b
    assert 'id="blogSearchInput"' in b
