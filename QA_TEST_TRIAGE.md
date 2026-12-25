# QA TEST TRIAGE — lần chạy CI đầu tiên (chưa kết luận từng test)

Nguồn: GitHub Actions chính run 51740384673, job 159949673318. P0 4/4 PASS; toàn suite 1.230 PASS / 162 FAIL / 11 warnings, 122,95s. Môi trường Python 3.11, mạng bị cô lập lúc chạy test, không cùng cấu hình tuyệt đối với baseline QA Python 3.13. Đây không phải chứng minh số lỗi thực giảm.

Phân loại bên dưới là hướng điều tra từ stack trace, **chưa kết luận là test lỗi thời hay hồi quy**. Từng trường hợp phải đọc fixture, so sánh hành vi chủ ý, test lại trước khi sửa assertion. Không có giá trị thật, payload hoặc token trích từ log.

| Test | Dòng báo lỗi | Nhóm sơ bộ | Trạng thái |
|---|---:|---|---|
| `tests/test_ai_admin_assistant.py::test_actual_admin_bot_entry_point` | 151 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_ai_telegram_classify.py::test_complaint_creates_db_ticket_admin_done_button_and_price_order_flows` | 124 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_ai_telegram_classify.py::test_webhook_returns_200_immediately_async_and_classify_http_route` | 197 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_audit_remediation.py::test_critical_04_update_target_public_lockdown_and_admin_all_services` | 245 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_audit_remediation.py::test_critical_05_and_07_telegram_webhook_secret_set_webhook_and_bind_ownership` | 297 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_audit_remediation.py::test_fuzz_json_endpoints_never_return_500` | 479 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_audit_remediation.py::test_high_13_and_section_6_order_delete_voucher_cart_giftcode_and_csv_sanitization` | 1029 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_bank_history_and_scan_audit.py::test_bank_sync_errors_401_403_200_error_and_timeout_not_swallowed` | 374 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_bank_history_and_scan_audit.py::test_bank_token_whitespace_priority_and_apisix_401_no_retry` | 651 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_bank_webhook_and_fulfillment_fixes.py::test_partner_error_preserves_paid_admin_retry_15s_budget_and_rollback` | 619 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_binance_read_monitor.py::test_admin_routes_protected` | 114 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_cart_locket_dedup_and_tg_approve.py::test_adm_approve_cart_batch_atomic_once_only_and_auth_guard` | 428 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_cart_locket_dedup_and_tg_approve.py::test_adm_cancel_and_reject_cancels_batch_children_and_idempotently_refunds_voucher[cancel]` | 531 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_cart_locket_dedup_and_tg_approve.py::test_adm_cancel_and_reject_cancels_batch_children_and_idempotently_refunds_voucher[reject]` | 531 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_cart_locket_dedup_and_tg_approve.py::test_adm_cart_detail_ban_slash_duyet_tim_and_web_admin_batch_support` | 606 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_dual_telegram_bots_full_audit.py::test_02_customer_i18n_commands_reply_kb_and_menu_dead_button_sweep` | 1067 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_dual_telegram_bots_full_audit.py::test_03_customer_stock_shop_preorder_coupon_bulk_txt_and_partner_api` | 826 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_dual_telegram_bots_full_audit.py::test_04_customer_services_lq_locket_mxh_vietqr_and_wallet_pay` | 826 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_dual_telegram_bots_full_audit.py::test_05_customer_vietqr_nap_usdt_and_live_support_chat` | 826 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_dual_telegram_bots_full_audit.py::test_06_admin_webhook_security_console_menus_slash_and_dead_buttons` | 859 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_dual_telegram_bots_full_audit.py::test_07_admin_cart_batch_usdt_shopadmin_fifo_and_ticket_reply` | 859 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_dual_telegram_bots_full_audit.py::test_08_admin_broadcast_hub_full_lifecycle_and_isolation` | 859 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_dual_telegram_bots_full_audit.py::test_09_adversarial_html_escape_and_64b_callback_boundaries` | 859 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_e2e_audit_21_fixes.py::test_a3_a4_locket_push_and_update_status_gift_and_paywall` | 496 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_e2e_audit_21_fixes.py::test_d21_set_webhook_csrf_gift_firewall_auto_blacklist_stock_export_and_11s_budget` | 1073 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_four_strategic_upgrades.py::test_part3_dual_watchdog_thresholds_cooldown_and_batch_retry` | 332 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_four_strategic_upgrades.py::test_part4_zalo_customer_crm_end_to_end_and_vip_override_sync` | 514 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_fulfillment_and_session.py::test_cart_voucher_0d_duplicate_locket_and_auto_rescue_cartcda8e1` | 332 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_gift3d_lookup_and_admin.py::test_unpaid_gift3d_lookup_and_track_hides_gift_link_and_buyer_zalo` | 93 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_gift3d_lookup_and_admin.py::test_paid_gift3d_waiting_claim_lookup_and_track_exposes_full_url` | 184 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_gift3d_lookup_and_admin.py::test_claimed_gift3d_lookup_and_track_keeps_gift_url_and_claimed_at` | 268 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_gift3d_lookup_and_admin.py::test_cart_batch_and_phone_lookup_gift3d_visibility_rules` | 428 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_giftcode_system.py::test_admin_giftcode_full_lifecycle_and_batch` | 163 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_giftcode_system.py::test_public_inspect_privacy_rate_limit_and_blacklist` | 291 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_giftcode_system.py::test_redeem_choose_one_anti_abuse_admin_unblock_and_accounting` | 391 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_giftcode_system.py::test_redeem_all_services_locket_vip_and_restricted_whitelist` | 555 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_giftcode_system.py::test_expired_and_no_ip_lock_modes` | 622 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_giftcode_system.py::test_telegram_admin_bot_giftcode_command` | 691 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_gop3web_hardening_and_tg_shop.py::test_12_admin_stock_vault_html_css_discipline_crud_and_duplicate_skipping_import` | 913 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_hotlike_services.py::test_hotlike_admin_config_saves_both_services_and_threshold` | 562 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_hotlike_services.py::test_hotlike_admin_config_rejects_minimum_below_2000` | 581 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_hotlike_services.py::test_hotlike_html_status_cache_unknown_preserves_state_and_no_leak` | 768 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_hotlike_services.py::test_mother_order_progress_sync_paused_and_no_financial_leak` | 890 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_hotlike_services.py::test_mother_order_progress_sync_failed_refunded_and_done` | 996 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_hotlike_services.py::test_profit_summary_and_mother_balance_alert_cooldown` | 1099 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_hotlike_services.py::test_telegram_customer_deeplink_and_progress_notifications` | 1174 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_item_e_reviews.py::test_review_lifecycle_gates_duplicate_block_and_moderation` | 213 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_item_g_pwa_push.py::test_offline_page_and_service_worker_never_cache_guards` | 46 | Hồi quy UI/PWA cần kiểm tra | Chưa kết luận |
| `tests/test_live_catalog_auto_sync.py::test_admin_price_visibility_flash_sale_invalidate_ram_cache_and_zero_set_cookie` | 561 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mobile_bottom_nav.py::test_bottom_nav_renders_five_items_everywhere` | 36 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_mxh_http403_resilience.py::test_normalize_mxh_api_url_and_admin_config_normalization` | 85 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_mxh_http403_resilience.py::test_admin_test_mxh_connection_endpoint_and_ui_wiring` | 393 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_mxh_html_502_and_valid_json_via_admin_push` | 230 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[PENDING-WAITING-mxh-False-1000-1000-25` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[UNPAID-WAITING-mxh-False-1000-1000-25` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[PAID-WAITING-mxh-False-1000-1000-50` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[PAID-GIFT_READY-locket-True-1-1-50` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[WAITING_GIFT_CLAIM-GIFT_READY-locket-True-1-1-50` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[COORDINATING-DISPATCHING-mxh-False-1000-1000-0` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[DISPATCHING-DISPATCHING-mxh-False-1000-1000-0` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[PAID_PENDING-WAITING-mxh-False-1000-1000-0` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[PROCESSING-PROCESSING-mxh-False-1000-1000-0` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[IN_PROGRESS-PROCESSING-hotlike-False-400-1000-60` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[RUNNING-RUNNING-chungsuc-False-250-1000-75` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[PARTIAL-PARTIAL-mxh-False-0-1000-99` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[PAID-FAILED-mxh-False-1000-1000-0` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[COORDINATING-DISPATCHING-locket-False-1-1-75` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[PROCESSING-PROCESSING-premium-False-1-1-75` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[COMPLETED-SUCCESS-mxh-False-0-1000-100` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[DONE-SUCCESS-locket-False-0-1-100` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[SUCCESS-SUCCESS-mxh-False-0-1000-100` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[CANCELLED-FAILED-mxh-False-1000-1000-0` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[REFUNDED-FAILED-mxh-False-500-1000-0` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[FAILED-FAILED-mxh-False-1000-1000-0` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_mxh_payment_track_fixes.py::test_track_page_progress_steps_and_single_icon[UNKNOWN_FUTURE_STATE-WAITING-mxh-False-1000-1000-50` | 691 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_new_features.py::test_telegram_admin_inline_webhook_auth_and_actions` | 101 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_new_features.py::test_telegram_webhook_accepts_customer_start_without_webhook_secret` | 191 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_new_features.py::test_telegram_webhook_tracks_direct_order_codes_and_cart_children` | 285 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_new_features.py::test_telegram_webhook_reports_unknown_order_without_crashing` | 366 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_new_features.py::test_telegram_webhook_guides_customer_on_empty_start` | 397 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_new_features.py::test_admin_refund_vouchers_lifecycle_and_margin_guard_run` | 959 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_new_features.py::test_gift_payment_confirm_and_admin_approve_unlock_ready_without_premature_fulfillment` | 1072 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_new_features.py::test_locket_vip_isolation_and_hl_prefix` | 1416 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_new_features.py::test_admin_qr_telegram_and_vip_tiers_api` | 1563 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_new_features.py::test_telegram_webhook_unknown_code_and_empty_start_replies` | 1732 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_new_features.py::test_telegram_webhook_start_deep_link_lkiyg7j2_and_empty_start` | 1830 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_new_features.py::test_admin_bulk_delete_normal_and_gift_orders_and_401_guard` | 2204 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_new_features.py::test_telegram_webhook_admin_approve_locket_uses_config_chat_id_and_no_revenuecat` | 2494 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_new_features.py::test_locket_idor_requires_matching_phone_and_blocks_username_lookup` | 2678 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_new_features.py::test_admin_settings_vip_tiers_ui_and_persistence` | 2737 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_payments.py::test_bank_history_sync_keeps_latest_15_and_throttles` | 101 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_pg_groupby_safety.py::test_bank_api_key_masking_settings_bundle_and_payment_save_preservation` | 518 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_phase15_audit_hardening.py::test_giftcode_one_per_target_10x_concurrent_multi_ip_race_and_lock_cleanup` | 221 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_phase15_audit_hardening.py::test_tangtim_upstream_returns_502_and_missing_bank_webhook_secret_returns_503` | 441 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_phase15_audit_hardening.py::test_css_zero_undefined_custom_properties_balanced_braces_and_zero_bg_fixed[static` | 471 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_phase17a_bundles.py::test_admin_bundle_crud_and_validation_fuzz` | 262 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_phase17a_bundles.py::test_public_bundle_order_creation_single_qr_exact_sum_and_privacy` | 372 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_phase17a_bundles.py::test_public_bundle_order_rejects_inactive_and_respects_optional_firewall` | 508 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_phase17a_bundles.py::test_dispatch_bundle_children_idempotent_and_concurrent_safe` | 565 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_phase17a_bundles.py::test_dispatch_bundle_partial_failure_and_force_retry` | 704 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_phase17a_firewall_advisor.py::test_firewall_routes_auth_401_csrf_403_and_admin_crud` | 265 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_phase17b_telegram_bot.py::test_start_cancel_and_lq_uid_lookup_scrubs_partner_names` | 338 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_phase17b_telegram_bot.py::test_full_tiktok_order_flow_creates_real_order_and_sends_vietqr_photo` | 417 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_phase17b_telegram_bot.py::test_sendphoto_failure_gracefully_falls_back_to_sendmessage` | 510 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_phase17b_telegram_bot.py::test_customer_bot_blocks_checkout_when_firewall_matches` | 539 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_phase17b_telegram_bot.py::test_lq_uid_to_hotlike_order_creation_and_zalo_reuse` | 595 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_phase17b_telegram_bot.py::test_customer_bot_auto_registers_subscriber_syncs_zalo_and_mute_unmute` | 667 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_phase17b_telegram_bot.py::test_signed_order_deeplink_start_web_order_link_and_forged_rejection` | 806 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_phase17b_telegram_bot.py::test_huonglyai_bot_1click_sync_overview_backfill_and_broadcast_e2e` | 1000 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_phase17b_telegram_bot.py::test_customer_bot_blocks_tiktok_search_and_junk_urls_with_two_step_edit` | 1139 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_phase17b_telegram_bot.py::test_customer_bot_blocks_private_or_locked_and_filters_profile_to_follow_only` | 1211 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_phase17b_telegram_bot.py::test_customer_bot_multi_platform_full_catalog_pagination_quantity_and_saved_zalo` | 1304 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_phase17b_telegram_bot.py::test_customer_bot_lq_full_packages_locket_gold_bundles_and_premium` | 1374 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_phase17b_viral_tools.py::test_viral_tools_css_and_js_invariants` | 334 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_phase2_zalo_and_tools.py::test_all_8_endpoints_reject_missing_invalid_and_junk_zalo_with_400` | 146 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_phase2_zalo_and_tools.py::test_zalo_normalization_cart_propagation_and_giftcode_crm_persistence` | 270 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_phase3_mxh_doctor_affiliate.py::test_affiliate_admin_settings_bundle_config_stats_and_mark_paid` | 588 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_popup_and_secret_persistence.py::test_web_admin_popup_persists_in_db_without_json_or_tmp_files` | 180 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_popup_and_secret_persistence.py::test_fresh_db_init_seeds_dthub_defaults_and_never_overwrites_admin_edits` | 319 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_popup_and_secret_persistence.py::test_two_way_sync_between_web_admin_and_telegram_bot` | 378 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_production_hardening_and_ux.py::test_p0_public_lookup_cart8b9bb0_masks_phone_voucher_and_hides_supplier_errors` | 162 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_pwa_complete.py::test_offline_page_is_completely_static_with_zero_external_fetches` | 94 | Hồi quy UI/PWA cần kiểm tra | Chưa kết luận |
| `tests/test_qa_backup_sync.py::test_serverless_backup_is_downloadable_from_new_db_connection` | 69 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_qa_backup_sync.py::test_serverless_retention_marks_expired_and_excludes_backup_payloads` | 112 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_qa_backup_sync.py::test_serverless_oversized_and_ephemeral_backup_never_claim_success` | 136 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_qa_backup_sync.py::test_sync_all_is_post_only_and_browser_csrf_enforced` | 168 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_revenue_automation_suite.py::test_feature2_payment_self_claim_auto_match_and_admin_one_touch` | 208 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_revenue_automation_suite.py::test_feature5_premium_renewal_reminder_generates_active_voucher_idempotently` | 459 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_search_growth_suite.py::test_verified_reviews_zero_state_no_fake_aggregate_rating_and_submission_flow` | 199 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_search_growth_suite.py::test_admin_seo_cms_crud_xss_sanitization_sitemap_llms_and_indexnow` | 325 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_search_growth_suite.py::test_admin_seo_gsc_and_bing_verification_meta_injected_globally_without_cookies` | 469 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_search_growth_suite.py::test_permanent_gsc_html_file_default_meta_extraction_and_ua_cache_bypass` | 549 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_security_fulfillment_and_ui_polish.py::test_public_apis_hide_all_supplier_and_internal_errors_while_preserving_locket_vip_and_admin_logs` | 195 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_security_fulfillment_and_ui_polish.py::test_voucher_balance_restored_on_admin_delete_cancel_and_telegram_refund` | 477 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_service_toggle_persistence.py::test_manually_disabling_service_clears_reopen_schedule_and_hides_it` | 90 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_sre_coldstart_and_cpu_hotfix.py::test_admin_batch_action_single_request_approve_complete_delete_and_cart_chip` | 396 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_stock_vault_premium_sync.py::test_admin_sync_premium_endpoint` | 183 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_stock_vault_premium_sync.py::test_bot_loaders_and_service_hub_match_web_100pct` | 223 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_stock_vault_premium_sync.py::test_telegram_orders_management_service_api_and_admin_bot` | 512 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_tangtim_client.py::test_admin_push_order_override_service_id_rescues_invalid_service_order` | 317 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_unified_inbox_realtime.py::test_customer_bot_normal_state_hey_then_second_msg_anti_drop_and_inbox_top` | 231 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_unified_inbox_realtime.py::test_closed_ticket_creates_new_code_support_end_and_web_24h_upsert` | 279 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_unified_inbox_realtime.py::test_admin_bot_alert_adm_tkr_force_reply_and_two_way_phone_reply` | 345 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_unified_inbox_realtime.py::test_web_admin_inbox_reply_updates_ticket_and_pushes_to_customer_bot` | 439 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_unified_inbox_realtime.py::test_bonus_telegram_customer_bot_order_applies_dynamic_vip_discount` | 588 | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_unmatched_bank_reconciliation.py::test_manual_match_single_order_with_hash_and_cart_batch` | 535 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_unmatched_bank_reconciliation.py::test_amount_shortfall_409_force_partial_no_downgrade_and_force_override` | 614 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_unmatched_bank_reconciliation.py::test_cart_batch_shortfall_409_partial_accumulation_and_upgrade` | 709 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_unmatched_bank_reconciliation.py::test_convert_unmatched_to_voucher_and_5x_concurrent_race` | 756 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_unmatched_bank_reconciliation.py::test_ignore_unignore_delete_matched_guard_and_cleanup_noise` | 851 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_unmatched_bank_reconciliation.py::test_link_doctor_standalone_import_and_gitignore_rules` | — | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_ux_polish_and_growth_suite.py::test_ssot_toggling_chungsuc_and_premium_syncs_across_all_surfaces` | 787 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_ux_polish_and_growth_suite.py::test_maintenance_alert_idempotent_and_admin_reopen_notifies_via_bot` | — | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_vercel_hobby_max_optimization.py::test_vercel_json_hobby_memory_duration_and_static_headers` | — | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_vip14_suite.py::test_unified_admin_inbox_web_and_telegram_reply_push` | 395 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_vip14_suite.py::test_neon_db_health_and_safe_90day_cleanup_preserves_100pct_orders` | — | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_voucher_delete.py::test_single_delete_voucher_auth_404_409_force_and_order_preservation` | 172 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_voucher_delete.py::test_batch_delete_codes_and_cleanup_inactive_preserves_active_vouchers` | 237 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_voucher_delete.py::test_telegram_delvoucher_command_and_inline_callbacks` | — | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
| `tests/test_voucher_topup.py::test_voucher_topup_math_history_and_auto_reactivate` | 139 | Fixture auth/CSRF cần kiểm tra | Chưa kết luận |
| `tests/test_voucher_topup.py::test_voucher_topup_strict_validation_and_duplicate_topup_flag` | 205 | Logic/fixture chưa xác định | Chưa kết luận |
| `tests/test_voucher_topup.py::test_telegram_admin_bot_voucher_topup_inline_and_force_reply` | — | Hợp đồng bot/AI cần kiểm tra | Chưa kết luận |
