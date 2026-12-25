"""Focused contracts for first-paint layout and reuse of the real catalog snapshot."""
import re

import pytest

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


def body_classes(html):
    return re.search(r'<body class="([^"]+)"',html).group(1).split()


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
    assert "lh-step2-open" not in body_classes(h)
    assert "lh-step2-open" in body_classes(m)
    # BUG-002: every ?tab= deep link opens in Step 2, not only MXH.
    assert "lh-step2-open" in body_classes(o)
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


NON_CHECKOUT_TABS={"giftcode","top","tools","guide","nap"}


@pytest.mark.parametrize("query,tab",[
    *((f"tab={t}",t) for t in ("hotlike","chungsuc","locket","mxh","premium","nap","top","vip","giftcode","tools","guide")),
    ("tab=%20LOCKET%20","locket"),
    ("tab=cs","chungsuc"),
    ("giftcode=QATEST","giftcode"),
    ("gc=QATEST&tab=mxh","giftcode"),
])
def test_deep_link_first_paint_matches_step2_state_of_the_booted_page(query,tab,monkeypatch):
    import app as app_module
    app=app_module.app
    monkeypatch.setattr(app_module,"get_services_enabled",lambda *a,**k:dict.fromkeys(("hotlike","chungsuc","locket","mxh","premium"),True))
    html=app.test_client().get("/?"+query).get_data(as_text=True)
    classes=body_classes(html)
    assert "lh-step2-open" in classes
    assert ("lh-step2-nap" in classes)==(tab=="nap")
    assert ("lh-non-checkout-step" in classes)==(tab in NON_CHECKOUT_TABS)
    assert re.search(rf'<html[^>]*data-active-tab="{tab}"',html)
    body=re.search(r"<body [^>]*>",html).group(0)
    assert f'data-active-tab="{tab}"' in body and "data-home-section" not in body
    active=re.findall(r'<section class="tab-content-panel[^"]*\bactive\b[^"]*" id="panel-([a-z]+)"',html)
    assert active==([] if tab=="nap" else [tab])
    if tab=="guide":
        assert not re.search(r'id="panel-guide"[^>]* hidden>',html)


@pytest.mark.parametrize("query",["","view=services","tab=khong-ton-tai","tab=%3Cscript%3E"])
def test_home_and_unknown_tabs_stay_on_step1(query):
    from app import app
    html=app.test_client().get("/?"+query).get_data(as_text=True)
    assert not {"lh-step2-open","lh-step2-nap","lh-non-checkout-step"}&set(body_classes(html))
    assert not re.search(r"<(?:html|body)[^>]*data-active-tab",html)
    assert "data-home-section=" in re.search(r"<body [^>]*>",html).group(0)


def test_disabled_service_falls_back_like_the_client():
    from app import _resolve_initial_tab
    assert _resolve_initial_tab({"tab":"locket"},{"locket":False})=="hotlike"
    assert _resolve_initial_tab({"tab":"hotlike"},{"hotlike":False,"chungsuc":False})=="locket"
    assert _resolve_initial_tab({"tab":"vip"},{},vip_enabled=False)=="hotlike"


def test_announcement_banner_is_in_the_first_paint(monkeypatch):
    """JS used to reveal it after load and push the whole page down 44px."""
    import app as app_module
    app=app_module.app
    monkeypatch.setattr(app_module.config_manager,"get_popup_announcement",lambda *a,**k:{"enabled":True,"title":"QA","content":"QA TEST","updated_at":"2026-12-06"})
    html=app.test_client().get("/").get_data(as_text=True)
    tag=re.search(r'<div id="lhAnnounceBanner"[^>]*>',html).group(0)
    assert " hidden" not in tag
    assert "dth_announce_ban_ts" in html[html.index(tag):html.index(tag)+1600]
