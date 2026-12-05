import json
import secrets
import urllib.parse

import pytest

import app as app_module
import models
import services.telegram_bot as tg_bot


TEST_HMAC_SECRET = "test_phase5_giftcode_locket_vip_hmac_secret_key_2026_strong"
VALID_VN_ZALO = "0918472936"


def _create_locket_giftcode_campaign(
    *,
    code: str,
    package_id: str,
    package_name: str,
    custom_label: str = "",
    max_uses: int = 10,
    one_per_ip: bool = True,
    one_per_target: bool = True,
    auto_fulfill: bool = True,
) -> int:
    rewards = [
        {
            "item_id": "rw_locket_1",
            "service_type": "locket",
            "package_id": package_id,
            "package_name": package_name,
            "custom_label": custom_label or package_name,
            "quantity": 1,
        }
    ]
    db = models.SessionLocal()
    try:
        gc = models.GiftCodeCampaign(
            code=code,
            title=f"QA Campaign {code}",
            note="Phase 5 GiftCode Locket VIP Parity QA",
            reward_mode="CHOOSE_ONE",
            rewards_json=json.dumps(rewards, ensure_ascii=False),
            max_uses=max_uses,
            used_count=0,
            one_per_ip=one_per_ip,
            one_per_target=one_per_target,
            auto_fulfill=auto_fulfill,
            is_active=True,
        )
        db.add(gc)
        db.commit()
        return int(gc.id)
    finally:
        db.close()


def _cleanup_giftcode_artifacts(
    *,
    campaign_ids: list[int],
    order_ids: list[str],
    usernames: list[str],
    zalo_phones: list[str],
) -> None:
    db = models.SessionLocal()
    try:
        if order_ids:
            db.query(models.ActivationLog).filter(
                models.ActivationLog.order_id.in_(order_ids)
            ).delete(synchronize_session=False)
            db.query(models.Order).filter(
                models.Order.order_id.in_(order_ids)
            ).delete(synchronize_session=False)
        if usernames:
            db.query(models.ActivationLog).filter(
                models.ActivationLog.uid.in_(usernames)
            ).delete(synchronize_session=False)
        if campaign_ids:
            db.query(models.GiftCodeRedemption).filter(
                models.GiftCodeRedemption.gift_code_id.in_(campaign_ids)
            ).delete(synchronize_session=False)
            db.query(models.GiftCodeCampaign).filter(
                models.GiftCodeCampaign.id.in_(campaign_ids)
            ).delete(synchronize_session=False)
        if zalo_phones:
            db.query(models.CustomerNoteVip).filter(
                models.CustomerNoteVip.zalo_phone.in_(zalo_phones)
            ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def _assert_full_locket_vip_order_parity(order_obj: dict, lookup_obj: dict, *, expected_username: str):
    """Verify full field parity between GiftCode serialized order and /api/orders/lookup."""
    required_same_keys = (
        "order_id",
        "service_type",
        "service_label",
        "package_name",
        "status",
        "amount",
        "zalo",
        "zalo_masked",
        "username",
        "paid_at",
        "created_at",
        "track_url",
        "telegram_start_param",
        "show_locket_vip_config",
    )
    for key in required_same_keys:
        assert key in order_obj, f"Missing key {key!r} in giftcode order payload"
        assert key in lookup_obj, f"Missing key {key!r} in /api/orders/lookup payload"
        assert order_obj[key] == lookup_obj[key], (
            f"Parity mismatch for {key!r}: giftcode={order_obj[key]!r} vs lookup={lookup_obj[key]!r}"
        )

    assert order_obj["order_id"].startswith("GC")
    assert order_obj["service_type"] == "locket"
    assert order_obj["status"] == "COMPLETED"
    assert order_obj["amount"] == 0
    assert order_obj["username"] == expected_username
    assert order_obj["paid_at"]
    assert order_obj["created_at"]
    assert order_obj["track_url"] == f"/track/{order_obj['order_id']}"
    assert str(order_obj["telegram_start_param"]).startswith(f"order_{order_obj['order_id']}")
    assert order_obj["show_locket_vip_config"] is True

    # Raw Zalo phone must be masked (never leaked in full)
    assert order_obj["zalo"] != VALID_VN_ZALO
    assert order_obj["zalo_masked"] != VALID_VN_ZALO
    assert "*" in str(order_obj["zalo_masked"])

    # Signed VIP URLs & structured locket_vip block
    for url_key in ("dns_url", "module_url", "shadowrocket_url", "video_url"):
        assert order_obj.get(url_key), f"Expected non-empty {url_key!r}"
        assert lookup_obj.get(url_key), f"Expected non-empty lookup {url_key!r}"

    assert str(order_obj["dns_url"]).startswith("/api/download/config?")
    assert str(order_obj["module_url"]).startswith("/api/download/module?")
    assert str(order_obj["shadowrocket_url"]).startswith("shadowrocket://install?module=")
    assert str(order_obj["video_url"]).startswith("/api/video/guide?")

    vip = order_obj.get("locket_vip")
    assert isinstance(vip, dict)
    assert vip.get("enabled") is True
    assert vip.get("dns_url") == order_obj["dns_url"]
    assert vip.get("module_url") == order_obj["module_url"]
    assert vip.get("shadowrocket_url") == order_obj["shadowrocket_url"]
    assert vip.get("video_url") == order_obj["video_url"]
    assert str(vip.get("video_guide_shadowrocket_url") or "").startswith("/api/video/guide?type=shadowrocket")
    assert str(vip.get("video_guide_module_url") or "").startswith("/api/video/guide?type=module")
    assert vip.get("video_token")


def _assert_signed_vip_downloads_ok(client, order_obj: dict, *, remote_addr: str, expected_username: str):
    """Perform real GET requests on signed DNS, Module, and Video Guide URLs (closed cleanly)."""
    env = {"REMOTE_ADDR": remote_addr}

    # 1. Signed DNS .mobileconfig
    with client.get(order_obj["dns_url"], environ_base=env) as r_dns:
        assert r_dns.status_code == 200, f"DNS download failed for IP {remote_addr}: {r_dns.status_code} {r_dns.get_data(as_text=True)}"
        assert "application/x-apple-aspen-config" in (r_dns.content_type or "")
        assert expected_username in (r_dns.headers.get("Content-Disposition") or "")
        dns_body = r_dns.get_data(as_text=True)
        assert "plist" in dns_body.lower()
        assert "Locket Gold" in dns_body

    # 2. Signed Shadowrocket Module dth.sgmodule
    with client.get(order_obj["module_url"], environ_base=env) as r_mod:
        assert r_mod.status_code == 200, f"Module download failed for IP {remote_addr}: {r_mod.status_code} {r_mod.get_data(as_text=True)}"
        mod_body = r_mod.get_data(as_text=True)
        assert len(mod_body) > 50

    # 3. Signed Video Guide (shadowrocket + module)
    with client.get(order_obj["video_url"], environ_base=env) as r_vid1:
        assert r_vid1.status_code == 200, f"Video 1 failed for IP {remote_addr}: {r_vid1.status_code}"
        assert "video/mp4" in (r_vid1.content_type or "")
        assert len(r_vid1.get_data()) > 1024

    vid2_url = order_obj["locket_vip"]["video_guide_module_url"]
    with client.get(vid2_url, environ_base=env) as r_vid2:
        assert r_vid2.status_code == 200, f"Video 2 failed for IP {remote_addr}: {r_vid2.status_code}"
        assert "video/mp4" in (r_vid2.content_type or "")
        assert len(r_vid2.get_data()) > 1024

    # 4. Shadowrocket install scheme embeds the signed module URL with matching order_id
    sr_parsed = urllib.parse.urlparse(order_obj["shadowrocket_url"])
    sr_qs = urllib.parse.parse_qs(sr_parsed.query)
    embedded_mod = (sr_qs.get("module") or [""])[0]
    assert f"order_id={order_obj['order_id']}" in embedded_mod


@pytest.mark.parametrize(
    "package_id,package_name,client_ip",
    [
        ("with_dns", "Locket Gold Vĩnh Viễn (Giữ Gold + DNS)", "203.0.113.51"),
        ("locket_gold_lifetime", "Locket Gold VIP Vĩnh Viễn", "2402:800:6199:face::1234"),
    ],
)
def test_giftcode_locket_gold_vip_redeem_inspect_and_signed_downloads(
    monkeypatch, package_id, package_name, client_ip
):
    monkeypatch.setenv("HMAC_SECRET_KEY", TEST_HMAC_SECRET)
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: True)

    tag = secrets.token_hex(4).upper()
    gc_code = f"GCVIP{tag}"
    username = f"locketvip_{tag.lower()}"
    zalo = VALID_VN_ZALO

    campaign_ids = []
    order_ids = []
    client = app_module.app.test_client()
    env = {"REMOTE_ADDR": client_ip}

    try:
        cid = _create_locket_giftcode_campaign(
            code=gc_code,
            package_id=package_id,
            package_name=package_name,
        )
        campaign_ids.append(cid)

        # 1. Inspect before redeem -> can_redeem=True, already_used_by_ip=False
        r_pre = client.post("/api/giftcode/inspect", json={"code": gc_code}, environ_base=env)
        assert r_pre.status_code == 200
        d_pre = r_pre.get_json()
        assert d_pre["ok"] is True
        assert d_pre["can_redeem"] is True
        assert d_pre["already_used_by_ip"] is False
        assert d_pre["redeemed_orders"] == []

        # 2. Redeem Locket Gold VIP GiftCode
        r_red = client.post(
            "/api/giftcode/redeem",
            json={
                "code": gc_code,
                "zalo": zalo,
                "selected_item_ids": ["rw_locket_1"],
                "targets": {"rw_locket_1": username},
            },
            environ_base=env,
        )
        assert r_red.status_code == 200, r_red.get_data(as_text=True)
        d_red = r_red.get_json()
        assert d_red["ok"] is True
        assert d_red["success"] is True
        assert isinstance(d_red.get("orders"), list) and len(d_red["orders"]) == 1

        redeemed_order = d_red["orders"][0]
        oid = redeemed_order["order_id"]
        order_ids.append(oid)

        # 3. Compare exact parity against GET /api/orders/lookup?q=<oid>
        r_lookup = client.get(f"/api/orders/lookup?q={oid}", environ_base=env)
        assert r_lookup.status_code == 200
        d_lookup = r_lookup.get_json()
        assert d_lookup["ok"] is True
        assert len(d_lookup["orders"]) == 1
        lookup_order = d_lookup["orders"][0]

        _assert_full_locket_vip_order_parity(redeemed_order, lookup_order, expected_username=username)

        # 4. Real GET requests to signed DNS, Module, and Video URLs -> HTTP 200 on both IPv4 & IPv6
        _assert_signed_vip_downloads_ok(
            client, redeemed_order, remote_addr=client_ip, expected_username=username
        )

        # Verify IP binding stays strict: mismatched IP gets 403 on signed module/config
        wrong_ip = "198.51.100.77" if ":" not in client_ip else "2001:db8:dead::9999"
        with client.get(redeemed_order["dns_url"], environ_base={"REMOTE_ADDR": wrong_ip}) as r_bad_ip:
            assert r_bad_ip.status_code == 403

        # 5. Inspect AGAIN from the same IP -> already_used_by_ip=True + full redeemed_orders + working 200 URLs
        r_post = client.post("/api/giftcode/inspect", json={"code": gc_code}, environ_base=env)
        assert r_post.status_code == 200
        d_post = r_post.get_json()
        assert d_post["ok"] is True
        assert d_post["already_used_by_ip"] is True
        assert d_post["can_redeem"] is False
        assert d_post["previous_order_ids"] == [oid]
        assert isinstance(d_post.get("redeemed_orders"), list) and len(d_post["redeemed_orders"]) == 1

        inspected_order = d_post["redeemed_orders"][0]
        _assert_full_locket_vip_order_parity(inspected_order, lookup_order, expected_username=username)
        _assert_signed_vip_downloads_ok(
            client, inspected_order, remote_addr=client_ip, expected_username=username
        )

        # 6. Duplicate redeem from same IP -> 409 with already_used_by_ip=True & full redeemed_orders
        r_dup = client.post(
            "/api/giftcode/redeem",
            json={
                "code": gc_code,
                "zalo": zalo,
                "selected_item_ids": ["rw_locket_1"],
                "targets": {"rw_locket_1": f"{username}_2"},
            },
            environ_base=env,
        )
        assert r_dup.status_code == 409
        d_dup = r_dup.get_json()
        assert d_dup["already_used_by_ip"] is True
        assert d_dup["previous_order_ids"] == [oid]
        assert len(d_dup["redeemed_orders"]) == 1
        assert d_dup["redeemed_orders"][0]["order_id"] == oid
        assert d_dup["redeemed_orders"][0]["show_locket_vip_config"] is True
    finally:
        _cleanup_giftcode_artifacts(
            campaign_ids=campaign_ids,
            order_ids=order_ids,
            usernames=[username],
            zalo_phones=[zalo],
        )


def test_giftcode_locket_no_dns_blocks_vip_config_and_video(monkeypatch):
    monkeypatch.setenv("HMAC_SECRET_KEY", TEST_HMAC_SECRET)
    monkeypatch.setattr(tg_bot, "send_telegram_msg", lambda *a, **kw: True)

    tag = secrets.token_hex(4).upper()
    gc_code = f"GCNODNS{tag}"
    username = f"locketbasic_{tag.lower()}"
    client_ip = "203.0.113.88"
    env = {"REMOTE_ADDR": client_ip}

    campaign_ids = []
    order_ids = []
    client = app_module.app.test_client()

    try:
        cid = _create_locket_giftcode_campaign(
            code=gc_code,
            package_id="no_dns",
            package_name="Locket Gold Cơ Bản (Không Giữ Gold)",
        )
        campaign_ids.append(cid)

        r_red = client.post(
            "/api/giftcode/redeem",
            json={
                "code": gc_code,
                "zalo": VALID_VN_ZALO,
                "selected_item_ids": ["rw_locket_1"],
                "targets": {"rw_locket_1": username},
            },
            environ_base=env,
        )
        assert r_red.status_code == 200, r_red.get_data(as_text=True)
        d_red = r_red.get_json()
        assert d_red["ok"] is True
        assert len(d_red["orders"]) == 1

        ord_obj = d_red["orders"][0]
        oid = ord_obj["order_id"]
        order_ids.append(oid)

        assert ord_obj["status"] == "COMPLETED"
        assert ord_obj["amount"] == 0
        assert ord_obj["show_locket_vip_config"] is False
        assert not ord_obj.get("dns_url")
        assert not ord_obj.get("module_url")
        assert not ord_obj.get("shadowrocket_url")
        assert not ord_obj.get("video_url")
        assert not ord_obj.get("locket_vip")

        # Grab order DB token to prove even with real token, no_dns order gets 403 on video & VIP files
        db = models.SessionLocal()
        try:
            db_ord = db.get(models.Order, oid)
            raw_tok = db_ord.token if db_ord else "fake_token"
        finally:
            db.close()

        with client.get(
            f"/api/video/guide?type=shadowrocket&order_id={oid}&token={raw_tok}",
            environ_base=env,
        ) as r_vid:
            assert r_vid.status_code == 403

        with client.get(
            f"/api/download/sgmodule?order_id={oid}&token={raw_tok}",
            environ_base=env,
        ) as r_sg:
            assert r_sg.status_code == 403

        with client.get(
            f"/download-config?u={username}&order_id={oid}&token={raw_tok}",
            environ_base=env,
        ) as r_cfg:
            assert r_cfg.status_code == 403

        # Inspect after redeem also preserves show_locket_vip_config=False
        r_insp = client.post("/api/giftcode/inspect", json={"code": gc_code}, environ_base=env)
        assert r_insp.status_code == 200
        d_insp = r_insp.get_json()
        assert d_insp["already_used_by_ip"] is True
        assert len(d_insp["redeemed_orders"]) == 1
        assert d_insp["redeemed_orders"][0]["order_id"] == oid
        assert d_insp["redeemed_orders"][0]["show_locket_vip_config"] is False
    finally:
        _cleanup_giftcode_artifacts(
            campaign_ids=campaign_ids,
            order_ids=order_ids,
            usernames=[username],
            zalo_phones=[VALID_VN_ZALO],
        )
