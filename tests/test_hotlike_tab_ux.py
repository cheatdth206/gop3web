import re


def test_hotlike_maintenance_single_card_and_inert_form(monkeypatch):
    import app as app_mod

    monkeypatch.setattr(
        app_mod,
        "_get_public_hotlike_service_status",
        lambda *a, **k: {
            "service_code": "FOLLOWHOT",
            "is_maintenance": True,
            "fire_maintenance": True,
            "moment_maintenance": True,
            "partial_maintenance": False,
            "reason": "Máy chủ Tăng Hot đang bảo trì định kỳ.",
            "status": "maintenance",
            "status_label": "Bảo trì",
            "status_error": "",
        },
    )

    client = app_mod.app.test_client()
    resp = client.get("/?tab=hotlike")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    panel_start = html.find('id="panel-hotlike"')
    panel_end = html.find('id="panel-chungsuc"')
    assert panel_start != -1
    panel = html[panel_start:panel_end if panel_end != -1 else None]

    assert "Tăng Hot đang bảo trì" in panel
    assert 'id="hotLikeMaintenanceCard"' in panel
    assert 'id="btnHotlikeMaintenanceNotify"' in panel
    assert 'class="order-form-card hotlike-order-card" hidden inert aria-hidden="true"' in panel
    assert 'class="dth-summary-tier-top" hidden inert aria-hidden="true"' in panel


def test_hotlike_unknown_status_shows_neutral_not_maintenance(monkeypatch):
    import app as app_mod

    monkeypatch.setattr(
        app_mod,
        "_get_public_hotlike_service_status",
        lambda *a, **k: {
            "service_code": "FOLLOWHOT",
            "is_maintenance": False,
            "fire_maintenance": False,
            "moment_maintenance": False,
            "partial_maintenance": False,
            "reason": "",
            "status": "unknown",
            "status_label": "Đang kiểm tra",
            "status_error": "Upstream timeout",
        },
    )

    client = app_mod.app.test_client()
    resp = client.get("/?tab=hotlike")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    panel_start = html.find('id="panel-hotlike"')
    panel_end = html.find('id="panel-chungsuc"')
    panel = html[panel_start:panel_end if panel_end != -1 else None]

    assert "Đang kiểm tra trạng thái dịch vụ" in panel
    assert "Tăng Hot đang bảo trì" not in panel


def test_hotlike_active_presets_within_minmax_and_raw_input_value(monkeypatch):
    import app as app_mod

    monkeypatch.setattr(
        app_mod,
        "_get_public_hotlike_service_status",
        lambda *a, **k: {
            "service_code": "FOLLOWHOT",
            "is_maintenance": False,
            "fire_maintenance": False,
            "moment_maintenance": False,
            "partial_maintenance": False,
            "reason": "",
            "status": "active",
            "status_label": "Đang hoạt động",
            "status_error": "",
        },
    )

    client = app_mod.app.test_client()
    resp = client.get("/?tab=hotlike")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    panel_start = html.find('id="panel-hotlike"')
    panel_end = html.find('id="panel-chungsuc"')
    panel = html[panel_start:panel_end if panel_end != -1 else None]

    # Preserved IDs
    for elem_id in (
        "hotLikeUid",
        "btnCheckHotUid",
        "hotLikeQuantity",
        "hotLikeQtySlider",
        "hotLikeQtyPresets",
        "hotLikeZalo",
        "btnBuyHotlike",
        "btnAddHotlikeToCart",
        "hotLikeSummaryPrice",
        "hotLikeStickyTotal",
        "hotLikeMissingHint",
    ):
        assert f'id="{elem_id}"' in panel, f"Missing {elem_id}"

    # Raw numeric value for server submission
    m_val = re.search(r'id="hotLikeQuantity"[^>]*\bmin="(\d+)"[^>]*\bvalue="(\d+)"', panel)
    assert m_val, "hotLikeQuantity min/value not found"
    min_qty = int(m_val.group(1))
    assert m_val.group(2) == str(min_qty)

    # No quick-qty chip below min_qty (no hardcoded 1000 when min is 2000)
    presets_m = re.search(r'id="hotLikeQtyPresets".*?</div>', panel, re.S)
    assert presets_m
    chip_qtys = [int(q) for q in re.findall(r'data-qty="(\d+)"', presets_m.group(0))]
    assert chip_qtys and all(q >= min_qty for q in chip_qtys), f"Chip out of range: {chip_qtys} vs min={min_qty}"
    assert "Tối thiểu 2.000 like." in panel
