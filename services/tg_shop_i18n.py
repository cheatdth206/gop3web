"""
Multi-language i18n dictionary (vi / en / zh) for DTHub Telegram Auto Digital Shop (@huonglyai_bot).

Strict rules:
- Zero hardcoded secrets/tokens/chat_ids.
- 100% key parity across `vi`, `en`, and `zh`.
"""

from __future__ import annotations

import os
from typing import Any

SHOP_NAME = "DTHub"
SHOP_URL = "https://dth206.vercel.app/"
SUPPORT_TELEGRAM = "@dth260106"
SUPPORT_ZALO = "0899195660"
DEFAULT_EXCHANGE_RATE_USDT = 25500
DEFAULT_REFERRAL_PERCENT = 5.0

SUPPORTED_LANGS: tuple[str, ...] = ("vi", "en", "zh")

LANG_LABELS: dict[str, str] = {
    "vi": "🇻🇳 Tiếng Việt",
    "en": "🇺🇸 English",
    "zh": "🇨🇳 中文",
}

BOT_COMMANDS_LIST: list[dict[str, str]] = [
    {"command": "start", "description": "Mở Menu Chính & Ví DTHub 24/7"},
    {"command": "menu", "description": "Bật lại Menu & Bàn phím nhanh"},
    {"command": "kho", "description": "Mở Kho Tài Khoản Giao Ngay"},
    {"command": "don", "description": "Tra cứu đơn hàng (/don MÃ_ĐƠN)"},
    {"command": "nap", "description": "Nạp ví tự động (VietQR / USDT)"},
    {"command": "sodu", "description": "Xem số dư ví VNĐ & USDT"},
    {"command": "lichsu", "description": "Lịch sử giao dịch & đơn mua"},
    {"command": "dattruoc", "description": "Quản lý đơn đặt trước FIFO"},
    {"command": "partner", "description": "Đối tác API & Lấy X-API-Key"},
    {"command": "lang", "description": "Đổi ngôn ngữ (VI / EN / ZH)"},
    {"command": "help", "description": "Trợ giúp & Chat trực tiếp CSKH"},
]


TRANSLATIONS: dict[str, dict[str, str]] = {
    "vi": {
        # Reply Keyboard 2x2
        "rk_menu": "🛒 Menu",
        "rk_deposit": "💰 Nạp tiền",
        "rk_balance": "💳 Số dư",
        "rk_history": "📜 Lịch sử",
        # Main Inline Menu (5 rows)
        "btn_stock_shop": "🛒 Kho Tài Khoản Giao Ngay",
        "btn_services_hub": "🔥 Dịch Vụ LQ • Locket • MXH",
        "btn_deposit": "🏦 Nạp tiền",
        "btn_balance": "💲 Số dư",
        "btn_history": "📝 Lịch sử",
        "btn_preorders": "⏳ Đặt trước",
        "btn_help": "🆘 Trợ giúp • Hỗ trợ",
        "btn_language": "🌐 Đổi ngôn ngữ",
        "btn_partner": "🤝 Đối tác API",
        "btn_referral": "🎁 Mời bạn bè",
        # Navigation & common buttons
        "btn_back": "◀️ Quay lại",
        "btn_back_main": "🏠 Menu chính",
        "btn_cancel": "❌ Hủy bỏ",
        "btn_prev_page": "⬅️ Trước",
        "btn_next_page": "Tiếp ➡️",
        "btn_refresh": "🔄 Làm mới",
        "btn_confirm": "✅ Xác nhận",
        "btn_deposit_now": "🏦 Nạp tiền ngay",
        "btn_custom_qty": "🔢 Nhập SL khác",
        "btn_use_coupon": "🎫 Dùng mã giảm giá",
        "btn_remove_coupon": "🗑 Gỡ mã giảm giá",
        "btn_preorder_now": "⏳ Đặt trước ngay (FIFO)",
        "btn_cancel_preorder": "❌ Hủy & Hoàn tiền 100% về ví ngay",
        "btn_deposit_vietqr": "🏦 Nạp VietQR (BVBank 24/7)",
        "btn_deposit_usdt": "💛 Nạp Binance Pay (USDT)",
        "btn_custom_amount": "✏️ Nhập số tiền khác",
        "btn_gen_api_key": "🔑 Tạo API Key mới",
        "btn_rotate_api_key": "🔄 Đổi (Rotate) API Key",
        "btn_send_support_ticket": "📩 Nhắn trực tiếp Admin",
        "btn_pay_wallet": "💳 Thanh toán bằng Ví ngay",
        "btn_pay_vietqr": "🏦 Thanh toán VietQR",
        "btn_reply_kb_ready": "⌨️ Đã bật bàn phím nhanh bên dưới!",
        # Core / Welcome / Language / Errors
        "welcome_header": "✨ <b>DTHub — Hệ Sinh Thái Số Tự Động 24/7</b>",
        "welcome_body": (
            "<blockquote>"
            "💎 <b>Số dư ví:</b> <b>{balance_vnd}</b> (≈ <b>{balance_usdt} USDT</b>)\n"
            "💱 <b>Tỷ giá:</b> <code>1 USDT = {rate_vnd}</code>\n"
            "🌐 <b>Web:</b> <a href=\"{shop_url}\">dth206.vercel.app</a>"
            "</blockquote>\n"
            "⚡ Giao tự động 24/7 • 🔒 Không cần mật khẩu • 🛡 Bảo hành 1 đổi 1\n\n"
            "👇 <i>Chọn thao tác bên dưới hoặc dán thẳng link MXH, UID Liên Quân, mã đơn:</i>"
        ),
        "language_picker_title": (
            "🌐 <b>Chọn ngôn ngữ hiển thị / Choose Language / 选择语言</b>\n"
            "Bạn có thể đổi lại ngôn ngữ bất cứ lúc nào từ Menu chính."
        ),
        "language_updated": "✅ Đã chuyển ngôn ngữ sang <b>Tiếng Việt</b>!",
        "banned_notice": "🚫 Tài khoản của bạn hiện đang bị tạm khóa. Vui lòng liên hệ hỗ trợ {support_tg} / Zalo {support_zalo}.",
        "cancelled_notice": "✅ Đã hủy thao tác hiện tại và quay về Menu chính.",
        "session_expired": "⚠️ Phiên thao tác đã hết hạn. Vui lòng chọn lại từ Menu chính.",
        # Stock Vault
        "stock_cats_title": (
            "🛒 <b>KHO TÀI KHOẢN GIAO NGAY 24/7</b>\n"
            "• Ví của bạn: <b>{balance_vnd}</b> (≈ <b>{balance_usdt} USDT</b>)\n"
            "• 🟢 Còn hàng / ∞ Không giới hạn • 🔴 Tạm hết (Đặt trước FIFO)\n\n"
            "Chọn danh mục sản phẩm bên dưới:"
        ),
        "stock_cats_empty": "⚠️ Hiện chưa có danh mục sản phẩm nào đang mở bán.",
        "stock_prods_title": (
            "📂 <b>Danh mục: {category_name}</b>\n"
            "• Ví của bạn: <b>{balance_vnd}</b>\n"
            "• Chọn sản phẩm để xem chi tiết &amp; mua tự động:"
        ),
        "stock_prods_empty": "⚠️ Danh mục <b>{category_name}</b> hiện chưa có sản phẩm nào đang bán.",
        "stock_detail_body": (
            "🛍 <b>{product_name}</b>\n"
            "• Danh mục: <b>{category_name}</b>\n"
            "• Đơn giá: <b>{price_vnd}</b> (≈ <b>{price_usdt} USDT</b>)\n"
            "{partner_line}"
            "{coupon_line}"
            "• Tồn kho: <b>{stock_status_icon} {stock_count} sản phẩm</b>\n"
            "• Bảo hành: {warranty_desc}\n"
            "• Số dư ví: <b>{balance_vnd}</b>\n\n"
            "{action_prompt}"
        ),
        "stock_partner_line": "• Giá đại lý (-{discount_pct}%): <b>{final_price_vnd}</b>\n",
        "stock_coupon_line": "• Mã giảm giá <code>{coupon_code}</code>: <b>-{coupon_discount_vnd}</b>\n",
        "stock_action_in_stock": "Chọn nhanh số lượng bên dưới để thanh toán &amp; nhận hàng ngay lập tức:",
        "stock_action_out_of_stock": (
            "🔴 Sản phẩm tạm hết hàng trong kho.\n"
            "Bạn có thể bấm <b>⏳ Đặt trước ngay (FIFO)</b> — hệ thống sẽ giữ tiền an toàn và <b>tự động giao hàng ngay khi có hàng mới</b> (có thể hủy hoàn 100% bất cứ lúc nào khi chưa giao)."
        ),
        "prompt_custom_qty": (
            "🔢 <b>Nhập số lượng muốn mua cho {product_name}</b>\n"
            "• Tồn kho khả dụng: <b>{stock_count}</b>\n"
            "• Gõ một số nguyên dương từ <code>1</code> đến <code>{max_qty}</code>:"
        ),
        "prompt_preorder_qty": (
            "⏳ <b>Đặt trước (Pre-Order FIFO) — {product_name}</b>\n"
            "• Đơn giá: <b>{price_vnd}</b>\n"
            "• Số dư ví: <b>{balance_vnd}</b>\n\n"
            "Chọn hoặc nhập số lượng bạn muốn đặt trước (1–100):"
        ),
        "err_invalid_qty": "⚠️ Số lượng không hợp lệ. Vui lòng nhập một số nguyên dương (VD: <code>1</code>, <code>5</code>).",
        "err_qty_exceeds_stock": "⚠️ Kho hiện chỉ còn <b>{stock_count}</b> sản phẩm. Vui lòng chọn số lượng nhỏ hơn hoặc bằng tồn kho.",
        "prompt_coupon_code": (
            "🎫 <b>Nhập mã giảm giá / Voucher DTHub</b>\n"
            "Gõ mã voucher (VD: <code>RF123456</code>) để áp dụng giảm trừ trực tiếp vào đơn mua này:"
        ),
        "coupon_applied": "✅ Đã áp dụng mã <code>{coupon_code}</code> (số dư voucher khả dụng: <b>{voucher_amount_vnd}</b>)!",
        "coupon_invalid": "❌ Mã giảm giá không hợp lệ: {error}",
        "coupon_removed": "🗑 Đã gỡ mã giảm giá khỏi đơn nháp.",
        "buy_success_header": "🎉 <b>MUA HÀNG THÀNH CÔNG — GIAO NGAY 24/7!</b>",
        "buy_success_body": (
            "• Mã đơn: <code>{order_code}</code>\n"
            "• Sản phẩm: <b>{product_name}</b> × <b>{quantity}</b>\n"
            "• Đã thanh toán: <b>{total_paid_vnd}</b> (≈ <b>{total_paid_usdt} USDT</b>)\n"
            "{coupon_used_line}"
            "• Số dư ví còn lại: <b>{balance_after_vnd}</b>\n"
            "• Bảo hành: {warranty_desc}\n\n"
            "📦 <b>Nội dung bàn giao:</b>\n"
            "<pre>{items_preview}</pre>"
        ),
        "buy_bulk_doc_caption": (
            "📎 <b>File bàn giao đơn #{order_code}</b>\n"
            "• Sản phẩm: <b>{product_name}</b> ({quantity} items)\n"
            "• Cảm ơn bạn đã tin dùng {shop_name}!"
        ),
        "err_insufficient_balance": (
            "❌ <b>Số dư ví không đủ!</b>\n"
            "• Cần thanh toán: <b>{needed_vnd}</b>\n"
            "• Số dư hiện tại: <b>{balance_vnd}</b>\n"
            "• Còn thiếu: <b>{shortfall_vnd}</b>\n\n"
            "Bấm <b>🏦 Nạp tiền ngay</b> để nạp thêm qua VietQR hoặc Binance Pay USDT!"
        ),
        "err_out_of_stock_race": "⚠️ Sản phẩm vừa có người mua hết trước tích tắc (hiện còn <b>{stock_count}</b>). Ví của bạn <b>chưa bị trừ tiền</b>. Vui lòng thử lại hoặc đặt trước!",
        "err_purchase_failed": "❌ Không thể hoàn tất giao dịch: {error}",
        # Pre-Orders
        "preorder_created_body": (
            "⏳ <b>ĐẶT TRƯỚC THÀNH CÔNG (FIFO)</b>\n"
            "• Mã đặt trước: <code>{preorder_code}</code>\n"
            "• Sản phẩm: <b>{product_name}</b> × <b>{quantity}</b>\n"
            "• Đã tạm giữ ví: <b>{total_paid_vnd}</b>\n"
            "• Số dư còn lại: <b>{balance_after_vnd}</b>\n\n"
            "Hệ thống sẽ <b>tự động giao hàng theo thứ tự FIFO</b> ngay khi Admin nhập thêm kho.\n"
            "Bạn có thể vào <code>/dattruoc</code> để hủy &amp; hoàn tiền 100% về ví bất cứ lúc nào nếu đơn chưa giao!"
        ),
        "preorders_list_title": (
            "⏳ <b>DANH SÁCH ĐƠN ĐẶT TRƯỚC CỦA BẠN</b>\n"
            "Các đơn đang chờ sẽ được ưu tiên giao theo thứ tự FIFO ngay khi kho nhập hàng:"
        ),
        "preorders_empty": "📭 Bạn chưa có đơn đặt trước (Pre-order) nào.",
        "preorder_cancelled_msg": (
            "✅ <b>Đã hủy đơn đặt trước <code>{preorder_code}</code>!</b>\n"
            "• Hoàn tiền 100%: <b>+{refund_vnd}</b>\n"
            "• Số dư ví mới: <b>{balance_after_vnd}</b>"
        ),
        "preorder_cancel_failed": "⚠️ Không thể hủy đơn đặt trước này: {error}",
        "preorder_fulfilled_body": (
            "🎉 <b>ĐƠN ĐẶT TRƯỚC #{preorder_code} ĐÃ CÓ HÀNG &amp; GIAO TỰ ĐỘNG!</b>\n"
            "• Sản phẩm: <b>{product_name}</b> × <b>{quantity}</b>\n"
            "• Đã thanh toán: <b>{total_paid_vnd}</b>\n\n"
            "📦 <b>Nội dung bàn giao:</b>\n"
            "<pre>{items_preview}</pre>"
        ),
        # Wallet / Deposit / Balance / History
        "balance_body": (
            "💳 <b>VÍ ĐIỆN TỬ DTHUB</b>\n"
            "<blockquote>"
            "• ID ví: <code>{chat_id}</code>\n"
            "• Số dư khả dụng: <b>{balance_vnd}</b> (≈ <b>{balance_usdt} USDT</b>)\n"
            "• Tổng đã nạp: <b>{total_deposited_vnd}</b>\n"
            "• Hoa hồng giới thiệu: <b>{referral_earned_vnd}</b>\n"
            "• Hạng tài khoản: <b>{partner_badge}</b>\n"
            "• Tỷ giá quy đổi: <code>1 USDT = {rate_vnd}</code>"
            "</blockquote>"
        ),
        "partner_badge_yes": "🤝 Đại lý API (-{discount_pct}%)",
        "partner_badge_no": "Thành viên tiêu chuẩn",
        "deposit_choose_channel": (
            "🏦 <b>NẠP TIỀN VÀO VÍ DTHUB 24/7</b>\n"
            "• Số dư hiện tại: <b>{balance_vnd}</b> (≈ <b>{balance_usdt} USDT</b>)\n"
            "• Tỷ giá: <code>1 USDT = {rate_vnd}</code>\n\n"
            "Chọn phương thức nạp tiền bên dưới:"
        ),
        "deposit_vietqr_choose_amt": (
            "🏦 <b>NẠP TIỀN TỰ ĐỘNG QUA VIETQR (BVBANK)</b>\n"
            "• Tự động cộng ví sau 15–60 giây khi chuyển khoản đúng nội dung.\n"
            "• Mức nạp tối thiểu: <b>10.000đ</b>.\n\n"
            "Chọn nhanh mệnh giá hoặc nhập số tiền tùy ý:"
        ),
        "prompt_custom_deposit_vnd": (
            "✏️ <b>Nhập số tiền VNĐ muốn nạp (tối thiểu 10.000đ)</b>\n"
            "VD: <code>50000</code> hoặc <code>150000</code>:"
        ),
        "err_min_deposit_vnd": "⚠️ Số tiền nạp tối thiểu là <b>10.000đ</b>. Vui lòng nhập số nguyên dương &gt;= 10000.",
        "deposit_vietqr_caption": (
            "🏦 <b>MÃ VIETQR NẠP VÍ TỰ ĐỘNG</b>\n"
            "• Mã nạp: <code>{tx_code}</code>\n"
            "• Số tiền: <b>{amount_vnd}</b> (≈ <b>{amount_usdt} USDT</b>)\n"
            "• Ngân hàng: <b>{bank_name}</b>\n"
            "• Số tài khoản: <code>{account_number}</code>\n"
            "• Chủ TK: <b>{account_name}</b>\n"
            "• Nội dung CK (chính xác): <code>{tx_code}</code>\n\n"
            "⚡ Quét mã QR hoặc chuyển khoản đúng nội dung trên — hệ thống tự động cộng ví 24/7!"
        ),
        "deposit_vietqr_credited": (
            "✅ <b>NẠP TIỀN VIETQR THÀNH CÔNG!</b>\n"
            "• Mã nạp: <code>{tx_code}</code>\n"
            "• Số tiền cộng: <b>+{amount_vnd}</b>\n"
            "• Số dư mới: <b>{balance_after_vnd}</b> (≈ <b>{balance_after_usdt} USDT</b>)"
        ),
        "deposit_usdt_guide": (
            "💛 <b>NẠP TIỀN QUA BINANCE PAY (USDT)</b>\n"
            "• Binance Pay ID: <code>{binance_pay_id}</code>\n"
            "• Tỷ giá hiện tại: <code>1 USDT = {rate_vnd}</code>\n"
            "• Ghi chú chuyển khoản: <code>{tx_hint}</code>\n\n"
            "⚠️ Admin đối soát và cộng số dư thủ công.\n👉 Sau khi chuyển USDT qua Binance Pay, hãy gửi <b>Mã Giao Dịch (Order ID)</b> của Binance vào khung chat:"
        ),
        "deposit_usdt_unconfigured": "⚠️ Kênh nạp Binance Pay (USDT) hiện chưa được Admin cấu hình Pay ID. Vui lòng dùng VietQR hoặc liên hệ {support_tg}!",
        "prompt_usdt_amount": (
            "💵 Đã ghi nhận Binance Order ID: <code>{order_id}</code>\n"
            "Vui lòng nhập <b>số lượng USDT</b> bạn vừa chuyển (VD: <code>10</code> hoặc <code>25.5</code>):"
        ),
        "err_invalid_usdt_order_id": "⚠️ Mã Binance Order ID chưa hợp lệ (tối thiểu 4 ký tự). Vui lòng nhập lại:",
        "err_invalid_usdt_amount": "⚠️ Số USDT không hợp lệ (phải &gt; 0, VD: <code>5</code> hoặc <code>12.5</code>). Vui lòng nhập lại:",
        "deposit_usdt_submitted": (
            "⏳ <b>ĐÃ GỬI YÊU CẦU DUYỆT NẠP BINANCE PAY!</b>\n"
            "• Mã phiếu: <code>{tx_code}</code>\n"
            "• Binance Order ID: <code>{order_id}</code>\n"
            "• Số lượng: <b>{amount_usdt} USDT</b>\n"
            "• Quy đổi dự kiến: <b>{estimated_vnd}</b> (tỷ giá <code>{rate_vnd}/USDT</code>)\n\n"
            "Yêu cầu đã được chuyển tới Admin duyệt nhanh 1 chạm. Bạn sẽ nhận thông báo ngay khi tiền vào ví!"
        ),
        "deposit_usdt_approved": (
            "✅ <b>NẠP BINANCE PAY (USDT) ĐÃ ĐƯỢC DUYỆT!</b>\n"
            "• Mã phiếu: <code>{tx_code}</code>\n"
            "• Số lượng: <b>{amount_usdt} USDT</b>\n"
            "• Đã cộng ví: <b>+{amount_vnd}</b>\n"
            "• Số dư mới: <b>{balance_after_vnd}</b>"
        ),
        "deposit_usdt_rejected": (
            "❌ <b>YÊU CẦU NẠP BINANCE PAY <code>{tx_code}</code> BỊ TỪ CHỐI</b>\n"
            "• Lý do: {reason}\n"
            "Vui lòng kiểm tra lại Binance Order ID hoặc liên hệ hỗ trợ {support_tg} / Zalo {support_zalo}."
        ),
        "history_title": "📝 <b>LỊCH SỬ GIAO DỊCH VÍ GẦN NHẤT</b>",
        "history_empty": "📭 Bạn chưa có giao dịch ví nào.",
        "tx_type_deposit_vietqr": "Nạp VietQR",
        "tx_type_deposit_usdt": "Nạp Binance USDT",
        "tx_type_purchase": "Mua hàng",
        "tx_type_preorder_hold": "Tạm giữ đặt trước",
        "tx_type_preorder_refund": "Hoàn tiền đặt trước",
        "tx_type_referral_bonus": "Hoa hồng mời bạn",
        "tx_type_admin_adjust": "Điều chỉnh ví",
        "tx_status_pending": "Chờ duyệt",
        "tx_status_completed": "Hoàn tất",
        "tx_status_rejected": "Từ chối",
        "tx_status_refunded": "Đã hoàn",
        # Referral
        "referral_body": (
            "🎁 <b>CHƯƠNG TRÌNH MỜI BẠN BÈ NHẬN HOA HỒNG {ref_pct}%</b>\n"
            "• Chia sẻ link giới thiệu bên dưới cho bạn bè.\n"
            "• Mỗi khi người được mời mua hàng thành công trên bot, bạn nhận ngay <b>{ref_pct}%</b> giá trị đơn cộng thẳng vào ví!\n\n"
            "🔗 <b>Link giới thiệu của bạn:</b>\n"
            "<code>{ref_link}</code>\n\n"
            "📊 <b>Thống kê của bạn:</b>\n"
            "• Số người đã mời: <b>{referred_count}</b>\n"
            "• Tổng hoa hồng đã nhận: <b>{referral_earned_vnd}</b>"
        ),
        "referral_recorded": "🎁 Bạn đã tham gia qua lời mời của người giới thiệu! Chúc bạn mua sắm vui vẻ tại DTHub.",
        "referral_self_rejected": "⚠️ Bạn không thể tự giới thiệu chính mình.",
        "referral_bonus_received": (
            "🎁 <b>BẠN VỪA NHẬN HOA HỒNG GIỚI THIỆU!</b>\n"
            "• Số tiền: <b>+{bonus_vnd}</b> ({ref_pct}% từ đơn <code>{order_code}</code>)\n"
            "• Số dư ví mới: <b>{balance_after_vnd}</b>"
        ),
        # Partner API
        "partner_body": (
            "🤝 <b>ĐỐI TÁC API ĐẠI LÝ — DTHUB REST API v1</b>\n"
            "• Trạng thái đại lý: <b>{partner_badge}</b>\n"
            "• Chiết khấu API: <b>{discount_pct}%</b>\n"
            "• API Key hiện tại: <code>{key_status}</code>\n\n"
            "📡 <b>Endpoints (Header: <code>X-API-Key: &lt;key&gt;</code>):</b>\n"
            "• <code>GET  {base_url}/api/v1/balance</code>\n"
            "• <code>GET  {base_url}/api/v1/products</code>\n"
            "• <code>POST {base_url}/api/v1/orders</code> — <code>{{\"product_id\": 1, \"quantity\": 1}}</code>\n\n"
            "🔐 <i>Hệ thống chỉ lưu mã băm SHA-256 của Key. Khóa gốc chỉ hiển thị 1 lần duy nhất khi tạo!</i>"
        ),
        "partner_no_key": "Chưa tạo",
        "partner_key_created": (
            "🔑 <b>ĐÃ TẠO API KEY MỚI THÀNH CÔNG!</b>\n\n"
            "<code>{raw_api_key}</code>\n\n"
            "⚠️ <b>LƯU LẠI NGAY:</b> Vì lý do bảo mật, mã Key này chỉ hiển thị <b>DUY NHẤT 1 LẦN</b>. "
            "Nếu quên, hãy bấm Đổi (Rotate) API Key để cấp khóa mới."
        ),
        # Help & Services Wallet Pay
        "help_body": (
            "🆘 <b>TRUNG TÂM HỖ TRỢ DTHUB 24/7</b>\n"
            "• Website: <a href=\"{shop_url}\">dth206.vercel.app</a>\n"
            "• Telegram CSKH: <b>{support_tg}</b>\n"
            "• Zalo hỗ trợ: <code>{support_zalo}</code>\n\n"
            "📌 <b>Lệnh nhanh:</b>\n"
            "• <code>/start</code> — Mở Menu chính\n"
            "• <code>/nap</code> — Nạp tiền VietQR / Binance USDT\n"
            "• <code>/sodu</code> — Xem số dư ví\n"
            "• <code>/lichsu</code> — Lịch sử giao dịch\n"
            "• <code>/dattruoc</code> — Quản lý đơn đặt trước\n"
            "• <code>/partner</code> — Lấy API Key đại lý\n"
            "• Gửi mã đơn (VD: <code>#TT123456</code>) hoặc dán link MXH / UID Liên Quân để đặt nhanh!"
        ),
        "service_wallet_paid_body": (
            "✅ <b>THANH TOÁN BẰNG VÍ THÀNH CÔNG — ĐƠN #{order_id}</b>\n"
            "• Dịch vụ: <b>{package_name}</b>\n"
            "• Mục tiêu: <code>{target}</code>\n"
            "• Đã trừ ví: <b>{amount_vnd}</b>\n"
            "• Số dư còn lại: <b>{balance_after_vnd}</b>\n"
            "• Trạng thái: <b>{dispatch_status}</b>\n\n"
            "DTHub sẽ nhắn báo ngay khi đơn hoàn tất!"
        ),
    },
    "en": {
        # Reply Keyboard 2x2
        "rk_menu": "🛒 Menu",
        "rk_deposit": "💰 Deposit",
        "rk_balance": "💳 Balance",
        "rk_history": "📜 History",
        # Main Inline Menu (5 rows)
        "btn_stock_shop": "🛒 Instant Digital Stock",
        "btn_services_hub": "🔥 LQ • Locket • Social Services",
        "btn_deposit": "🏦 Deposit",
        "btn_balance": "💲 Balance",
        "btn_history": "📝 History",
        "btn_preorders": "⏳ Pre-Orders",
        "btn_help": "🆘 Help",
        "btn_language": "🌐 Language",
        "btn_partner": "🤝 Partner API",
        "btn_referral": "🎁 Invite Friends",
        # Navigation & common buttons
        "btn_back": "◀️ Back",
        "btn_back_main": "🏠 Main Menu",
        "btn_cancel": "❌ Cancel",
        "btn_prev_page": "⬅️ Prev",
        "btn_next_page": "Next ➡️",
        "btn_refresh": "🔄 Refresh",
        "btn_confirm": "✅ Confirm",
        "btn_deposit_now": "🏦 Deposit Now",
        "btn_custom_qty": "🔢 Custom Qty",
        "btn_use_coupon": "🎫 Apply Voucher",
        "btn_remove_coupon": "🗑 Remove Voucher",
        "btn_preorder_now": "⏳ Pre-Order Now (FIFO)",
        "btn_cancel_preorder": "❌ Cancel & 100% Instant Refund",
        "btn_deposit_vietqr": "🏦 VietQR Bank Transfer (24/7)",
        "btn_deposit_usdt": "💛 Binance Pay (USDT)",
        "btn_custom_amount": "✏️ Custom Amount",
        "btn_gen_api_key": "🔑 Generate API Key",
        "btn_rotate_api_key": "🔄 Rotate API Key",
        "btn_send_support_ticket": "📩 Message Admin Support",
        "btn_pay_wallet": "💳 Pay with Wallet Now",
        "btn_pay_vietqr": "🏦 Pay with VietQR",
        "btn_reply_kb_ready": "⌨️ Quick keyboard enabled below!",
        # Core / Welcome / Language / Errors
        "welcome_header": "✨ <b>DTHub — 24/7 Digital Ecosystem</b>",
        "welcome_body": (
            "<blockquote>"
            "💎 <b>Wallet Balance:</b> <b>{balance_vnd}</b> (≈ <b>{balance_usdt} USDT</b>)\n"
            "💱 <b>Rate:</b> <code>1 USDT = {rate_vnd}</code>\n"
            "🌐 <b>Web:</b> <a href=\"{shop_url}\">dth206.vercel.app</a>"
            "</blockquote>\n"
            "⚡ Instant 24/7 delivery • 🔒 No password required • 🛡 1-to-1 warranty\n\n"
            "👇 <i>Pick an action below or paste any social URL, Game UID, or Order ID:</i>"
        ),
        "language_picker_title": (
            "🌐 <b>Choose Language / Chọn ngôn ngữ / 选择语言</b>\n"
            "You can switch languages anytime from the Main Menu."
        ),
        "language_updated": "✅ Language switched to <b>English</b>!",
        "banned_notice": "🚫 Your account is currently restricted. Please contact support {support_tg} / Zalo {support_zalo}.",
        "cancelled_notice": "✅ Current action cancelled. Returned to Main Menu.",
        "session_expired": "⚠️ Session expired. Please select again from the Main Menu.",
        # Stock Vault
        "stock_cats_title": (
            "🛒 <b>24/7 INSTANT DIGITAL STOCK VAULT</b>\n"
            "• Your Wallet: <b>{balance_vnd}</b> (≈ <b>{balance_usdt} USDT</b>)\n"
            "• 🟢 In stock (instant delivery) • 🔴 Out of stock (FIFO Pre-order)\n\n"
            "Select a category below:"
        ),
        "stock_cats_empty": "⚠️ No active product categories are available right now.",
        "stock_prods_title": (
            "📂 <b>Category: {category_name}</b>\n"
            "• Your Wallet: <b>{balance_vnd}</b>\n"
            "• Select a product to view details &amp; buy instantly:"
        ),
        "stock_prods_empty": "⚠️ Category <b>{category_name}</b> currently has no active products.",
        "stock_detail_body": (
            "🛍 <b>{product_name}</b>\n"
            "• Category: <b>{category_name}</b>\n"
            "• Unit Price: <b>{price_vnd}</b> (≈ <b>{price_usdt} USDT</b>)\n"
            "{partner_line}"
            "{coupon_line}"
            "• Available Stock: <b>{stock_status_icon} {stock_count} items</b>\n"
            "• Warranty: {warranty_desc}\n"
            "• Wallet Balance: <b>{balance_vnd}</b>\n\n"
            "{action_prompt}"
        ),
        "stock_partner_line": "• Partner Price (-{discount_pct}%): <b>{final_price_vnd}</b>\n",
        "stock_coupon_line": "• Voucher <code>{coupon_code}</code>: <b>-{coupon_discount_vnd}</b>\n",
        "stock_action_in_stock": "Select a quantity below to pay from wallet and receive items instantly:",
        "stock_action_out_of_stock": (
            "🔴 This product is currently out of stock.\n"
            "Tap <b>⏳ Pre-Order Now (FIFO)</b> — your funds are held safely and items will be <b>auto-delivered FIFO as soon as stock is restocked</b> (cancel for 100% instant refund anytime before fulfillment)."
        ),
        "prompt_custom_qty": (
            "🔢 <b>Enter purchase quantity for {product_name}</b>\n"
            "• Available stock: <b>{stock_count}</b>\n"
            "• Enter an integer from <code>1</code> to <code>{max_qty}</code>:"
        ),
        "prompt_preorder_qty": (
            "⏳ <b>FIFO Pre-Order — {product_name}</b>\n"
            "• Unit Price: <b>{price_vnd}</b>\n"
            "• Wallet Balance: <b>{balance_vnd}</b>\n\n"
            "Pick or type the quantity you want to pre-order (1–100):"
        ),
        "err_invalid_qty": "⚠️ Invalid quantity. Please enter a positive integer (e.g. <code>1</code>, <code>5</code>).",
        "err_qty_exceeds_stock": "⚠️ Only <b>{stock_count}</b> item(s) left in stock. Please choose a smaller quantity.",
        "prompt_coupon_code": (
            "🎫 <b>Enter DTHub Voucher / Coupon Code</b>\n"
            "Send your voucher code (e.g. <code>RF123456</code>) to apply an instant discount:"
        ),
        "coupon_applied": "✅ Applied voucher <code>{coupon_code}</code> (available voucher credit: <b>{voucher_amount_vnd}</b>)!",
        "coupon_invalid": "❌ Invalid voucher code: {error}",
        "coupon_removed": "🗑 Voucher removed from your current checkout.",
        "buy_success_header": "🎉 <b>PURCHASE SUCCESSFUL — INSTANT DELIVERY!</b>",
        "buy_success_body": (
            "• Order Code: <code>{order_code}</code>\n"
            "• Product: <b>{product_name}</b> × <b>{quantity}</b>\n"
            "• Paid: <b>{total_paid_vnd}</b> (≈ <b>{total_paid_usdt} USDT</b>)\n"
            "{coupon_used_line}"
            "• Remaining Balance: <b>{balance_after_vnd}</b>\n"
            "• Warranty: {warranty_desc}\n\n"
            "📦 <b>Delivered Items:</b>\n"
            "<pre>{items_preview}</pre>"
        ),
        "buy_bulk_doc_caption": (
            "📎 <b>Delivery File for Order #{order_code}</b>\n"
            "• Product: <b>{product_name}</b> ({quantity} items)\n"
            "• Thank you for shopping with {shop_name}!"
        ),
        "err_insufficient_balance": (
            "❌ <b>Insufficient Wallet Balance!</b>\n"
            "• Required: <b>{needed_vnd}</b>\n"
            "• Current Balance: <b>{balance_vnd}</b>\n"
            "• Shortfall: <b>{shortfall_vnd}</b>\n\n"
            "Tap <b>🏦 Deposit Now</b> to top up via VietQR or Binance Pay USDT!"
        ),
        "err_out_of_stock_race": "⚠️ Stock just ran out a moment ago (remaining: <b>{stock_count}</b>). Your wallet was <b>NOT charged</b>. Please retry or place a Pre-Order!",
        "err_purchase_failed": "❌ Unable to complete purchase: {error}",
        # Pre-Orders
        "preorder_created_body": (
            "⏳ <b>PRE-ORDER CREATED (FIFO QUEUE)</b>\n"
            "• Pre-Order Code: <code>{preorder_code}</code>\n"
            "• Product: <b>{product_name}</b> × <b>{quantity}</b>\n"
            "• Held from Wallet: <b>{total_paid_vnd}</b>\n"
            "• Remaining Balance: <b>{balance_after_vnd}</b>\n\n"
            "Items will be <b>automatically delivered in FIFO order</b> when restocked.\n"
            "Use <code>/dattruoc</code> anytime to cancel for an instant 100% wallet refund if unfulfilled!"
        ),
        "preorders_list_title": (
            "⏳ <b>YOUR PRE-ORDERS</b>\n"
            "Pending orders are auto-fulfilled strictly in FIFO order upon restock:"
        ),
        "preorders_empty": "📭 You don't have any pre-orders yet.",
        "preorder_cancelled_msg": (
            "✅ <b>Cancelled Pre-Order <code>{preorder_code}</code>!</b>\n"
            "• 100% Refunded: <b>+{refund_vnd}</b>\n"
            "• New Wallet Balance: <b>{balance_after_vnd}</b>"
        ),
        "preorder_cancel_failed": "⚠️ Unable to cancel this pre-order: {error}",
        "preorder_fulfilled_body": (
            "🎉 <b>PRE-ORDER #{preorder_code} AUTO-FULFILLED!</b>\n"
            "• Product: <b>{product_name}</b> × <b>{quantity}</b>\n"
            "• Paid: <b>{total_paid_vnd}</b>\n\n"
            "📦 <b>Delivered Items:</b>\n"
            "<pre>{items_preview}</pre>"
        ),
        # Wallet / Deposit / Balance / History
        "balance_body": (
            "💳 <b>YOUR DTHUB WALLET</b>\n"
            "<blockquote>"
            "• Wallet ID: <code>{chat_id}</code>\n"
            "• Available: <b>{balance_vnd}</b> (≈ <b>{balance_usdt} USDT</b>)\n"
            "• Total Deposited: <b>{total_deposited_vnd}</b>\n"
            "• Referral Earned: <b>{referral_earned_vnd}</b>\n"
            "• Account Tier: <b>{partner_badge}</b>\n"
            "• Exchange Rate: <code>1 USDT = {rate_vnd}</code>"
            "</blockquote>"
        ),
        "partner_badge_yes": "🤝 API Partner (-{discount_pct}%)",
        "partner_badge_no": "Standard Member",
        "deposit_choose_channel": (
            "🏦 <b>TOP UP DTHUB WALLET 24/7</b>\n"
            "• Current Balance: <b>{balance_vnd}</b> (≈ <b>{balance_usdt} USDT</b>)\n"
            "• Rate: <code>1 USDT = {rate_vnd}</code>\n\n"
            "Choose your preferred deposit channel:"
        ),
        "deposit_vietqr_choose_amt": (
            "🏦 <b>AUTO DEPOSIT VIA VIETQR (BVBANK)</b>\n"
            "• Wallet credited automatically in 15–60s with exact transfer note.\n"
            "• Minimum deposit: <b>10,000 VND</b>.\n\n"
            "Pick an amount preset or enter a custom amount:"
        ),
        "prompt_custom_deposit_vnd": (
            "✏️ <b>Enter deposit amount in VND (minimum 10,000)</b>\n"
            "Example: <code>50000</code> or <code>150000</code>:"
        ),
        "err_min_deposit_vnd": "⚠️ Minimum deposit is <b>10,000 VND</b>. Please enter an integer &gt;= 10000.",
        "deposit_vietqr_caption": (
            "🏦 <b>AUTO VIETQR WALLET TOP-UP</b>\n"
            "• Deposit Code: <code>{tx_code}</code>\n"
            "• Amount: <b>{amount_vnd}</b> (≈ <b>{amount_usdt} USDT</b>)\n"
            "• Bank: <b>{bank_name}</b>\n"
            "• Account No: <code>{account_number}</code>\n"
            "• Account Name: <b>{account_name}</b>\n"
            "• Transfer Memo (exact): <code>{tx_code}</code>\n\n"
            "⚡ Scan QR or transfer with the exact memo above — auto-credited 24/7!"
        ),
        "deposit_vietqr_credited": (
            "✅ <b>VIETQR DEPOSIT CREDITED!</b>\n"
            "• Code: <code>{tx_code}</code>\n"
            "• Credited: <b>+{amount_vnd}</b>\n"
            "• New Balance: <b>{balance_after_vnd}</b> (≈ <b>{balance_after_usdt} USDT</b>)"
        ),
        "deposit_usdt_guide": (
            "💛 <b>DEPOSIT VIA BINANCE PAY (USDT)</b>\n"
            "• Binance Pay ID: <code>{binance_pay_id}</code>\n"
            "• Current Rate: <code>1 USDT = {rate_vnd}</code>\n"
            "• Note: <code>{tx_hint}</code>\n\n"
            "⚠️ Admin verifies deposits and credits the wallet manually.\n👉 After sending USDT via Binance Pay, reply with your <b>Binance Order ID</b>:"
        ),
        "deposit_usdt_unconfigured": "⚠️ Binance Pay (USDT) is not configured yet. Please use VietQR or contact {support_tg}!",
        "prompt_usdt_amount": (
            "💵 Recorded Binance Order ID: <code>{order_id}</code>\n"
            "Please enter the <b>USDT amount</b> you transferred (e.g. <code>10</code> or <code>25.5</code>):"
        ),
        "err_invalid_usdt_order_id": "⚠️ Invalid Binance Order ID (at least 4 characters). Please try again:",
        "err_invalid_usdt_amount": "⚠️ Invalid USDT amount (must be &gt; 0, e.g. <code>5</code> or <code>12.5</code>). Please retry:",
        "deposit_usdt_submitted": (
            "⏳ <b>BINANCE PAY DEPOSIT SUBMITTED!</b>\n"
            "• Ticket: <code>{tx_code}</code>\n"
            "• Binance Order ID: <code>{order_id}</code>\n"
            "• Amount: <b>{amount_usdt} USDT</b>\n"
            "• Estimated Credit: <b>{estimated_vnd}</b> (rate <code>{rate_vnd}/USDT</code>)\n\n"
            "Sent to Admin for 1-tap approval. You will be notified as soon as it is credited!"
        ),
        "deposit_usdt_approved": (
            "✅ <b>BINANCE PAY (USDT) DEPOSIT APPROVED!</b>\n"
            "• Ticket: <code>{tx_code}</code>\n"
            "• Amount: <b>{amount_usdt} USDT</b>\n"
            "• Credited: <b>+{amount_vnd}</b>\n"
            "• New Balance: <b>{balance_after_vnd}</b>"
        ),
        "deposit_usdt_rejected": (
            "❌ <b>BINANCE PAY DEPOSIT <code>{tx_code}</code> REJECTED</b>\n"
            "• Reason: {reason}\n"
            "Please verify your Order ID or contact support {support_tg} / Zalo {support_zalo}."
        ),
        "history_title": "📝 <b>RECENT WALLET TRANSACTIONS</b>",
        "history_empty": "📭 You have no wallet transactions yet.",
        "tx_type_deposit_vietqr": "VietQR Deposit",
        "tx_type_deposit_usdt": "Binance USDT Deposit",
        "tx_type_purchase": "Purchase",
        "tx_type_preorder_hold": "Pre-Order Hold",
        "tx_type_preorder_refund": "Pre-Order Refund",
        "tx_type_referral_bonus": "Referral Bonus",
        "tx_type_admin_adjust": "Wallet Adjustment",
        "tx_status_pending": "Pending",
        "tx_status_completed": "Completed",
        "tx_status_rejected": "Rejected",
        "tx_status_refunded": "Refunded",
        # Referral
        "referral_body": (
            "🎁 <b>INVITE FRIENDS &amp; EARN {ref_pct}% COMMISSION</b>\n"
            "• Share your personal referral link below.\n"
            "• Whenever an invited friend makes a purchase, you earn <b>{ref_pct}%</b> directly into your wallet!\n\n"
            "🔗 <b>Your Referral Link:</b>\n"
            "<code>{ref_link}</code>\n\n"
            "📊 <b>Your Stats:</b>\n"
            "• Friends invited: <b>{referred_count}</b>\n"
            "• Total earned: <b>{referral_earned_vnd}</b>"
        ),
        "referral_recorded": "🎁 You joined via a friend's invite link! Welcome to DTHub.",
        "referral_self_rejected": "⚠️ Self-referral is not permitted.",
        "referral_bonus_received": (
            "🎁 <b>REFERRAL BONUS RECEIVED!</b>\n"
            "• Bonus: <b>+{bonus_vnd}</b> ({ref_pct}% from order <code>{order_code}</code>)\n"
            "• New Balance: <b>{balance_after_vnd}</b>"
        ),
        # Partner API
        "partner_body": (
            "🤝 <b>PARTNER REST API v1 — DTHUB RESELLER PORTAL</b>\n"
            "• Partner Status: <b>{partner_badge}</b>\n"
            "• Wholesale Discount: <b>{discount_pct}%</b>\n"
            "• Current API Key: <code>{key_status}</code>\n\n"
            "📡 <b>Endpoints (Header: <code>X-API-Key: &lt;key&gt;</code>):</b>\n"
            "• <code>GET  {base_url}/api/v1/balance</code>\n"
            "• <code>GET  {base_url}/api/v1/products</code>\n"
            "• <code>POST {base_url}/api/v1/orders</code> — <code>{{\"product_id\": 1, \"quantity\": 1}}</code>\n\n"
            "🔐 <i>Only the SHA-256 hash is stored server-side. Plaintext key is shown ONCE on creation!</i>"
        ),
        "partner_no_key": "Not generated",
        "partner_key_created": (
            "🔑 <b>NEW PARTNER API KEY GENERATED!</b>\n\n"
            "<code>{raw_api_key}</code>\n\n"
            "⚠️ <b>SAVE IT NOW:</b> For security, this plaintext key is displayed <b>ONLY ONCE</b>. "
            "Rotate your key anytime if lost."
        ),
        # Help & Services Wallet Pay
        "help_body": (
            "🆘 <b>DTHUB 24/7 HELP &amp; SUPPORT</b>\n"
            "• Website: <a href=\"{shop_url}\">dth206.vercel.app</a>\n"
            "• Telegram Support: <b>{support_tg}</b>\n"
            "• Zalo Support: <code>{support_zalo}</code>\n\n"
            "📌 <b>Quick Commands:</b>\n"
            "• <code>/start</code> — Open Main Menu\n"
            "• <code>/nap</code> — Deposit (VietQR / Binance USDT)\n"
            "• <code>/sodu</code> — Check Wallet Balance\n"
            "• <code>/lichsu</code> — Transaction History\n"
            "• <code>/dattruoc</code> — Manage Pre-Orders\n"
            "• <code>/partner</code> — Partner API Key\n"
            "• Send an order code (e.g. <code>#TT123456</code>), social link, or Game UID anytime!"
        ),
        "service_wallet_paid_body": (
            "✅ <b>WALLET PAYMENT CONFIRMED — ORDER #{order_id}</b>\n"
            "• Service: <b>{package_name}</b>\n"
            "• Target: <code>{target}</code>\n"
            "• Deducted: <b>{amount_vnd}</b>\n"
            "• Remaining Balance: <b>{balance_after_vnd}</b>\n"
            "• Status: <b>{dispatch_status}</b>\n\n"
            "We will notify you immediately once completed!"
        ),
    },
    "zh": {
        # Reply Keyboard 2x2
        "rk_menu": "🛒 主菜单",
        "rk_deposit": "💰 充值",
        "rk_balance": "💳 余额",
        "rk_history": "📜 记录",
        # Main Inline Menu (5 rows)
        "btn_stock_shop": "🛒 24/7 自动发卡商店",
        "btn_services_hub": "🔥 游戏 • Locket • 社媒服务",
        "btn_deposit": "🏦 充值",
        "btn_balance": "💲 余额",
        "btn_history": "📝 交易记录",
        "btn_preorders": "⏳ 我的预订",
        "btn_help": "🆘 帮助",
        "btn_language": "🌐 切换语言",
        "btn_partner": "🤝 API 代理合作",
        "btn_referral": "🎁 邀请返佣",
        # Navigation & common buttons
        "btn_back": "◀️ 返回",
        "btn_back_main": "🏠 返回主菜单",
        "btn_cancel": "❌ 取消",
        "btn_prev_page": "⬅️ 上一页",
        "btn_next_page": "下一页 ➡️",
        "btn_refresh": "🔄 刷新",
        "btn_confirm": "✅ 确认",
        "btn_deposit_now": "🏦 立即充值",
        "btn_custom_qty": "🔢 自定义数量",
        "btn_use_coupon": "🎫 使用优惠券",
        "btn_remove_coupon": "🗑 移除优惠券",
        "btn_preorder_now": "⏳ 立即预订 (FIFO)",
        "btn_cancel_preorder": "❌ 取消并立即100%退款",
        "btn_deposit_vietqr": "🏦 VietQR 银行扫码充值 (24/7)",
        "btn_deposit_usdt": "💛 Binance Pay (USDT) 充值",
        "btn_custom_amount": "✏️ 输入其他金额",
        "btn_gen_api_key": "🔑 生成 API Key",
        "btn_rotate_api_key": "🔄 重置 (Rotate) API Key",
        "btn_send_support_ticket": "📩 联系在线客服",
        "btn_pay_wallet": "💳 立即使用余额支付",
        "btn_pay_vietqr": "🏦 使用 VietQR 支付",
        "btn_reply_kb_ready": "⌨️ 已为您开启下方快捷键盘！",
        # Core / Welcome / Language / Errors
        "welcome_header": "✨ <b>DTHub — 24/7 全自动数字商品生态</b>",
        "welcome_body": (
            "<blockquote>"
            "💎 <b>钱包余额：</b><b>{balance_vnd}</b> (≈ <b>{balance_usdt} USDT</b>)\n"
            "💱 <b>当前汇率：</b><code>1 USDT = {rate_vnd}</code>\n"
            "🌐 <b>官网：</b><a href=\"{shop_url}\">dth206.vercel.app</a>"
            "</blockquote>\n"
            "⚡ 24/7 自动发货 • 🔒 无需密码 • 🛡 一对一质保\n\n"
            "👇 <i>请选择下方功能，或直接粘贴社媒链接 / 游戏 UID / 订单号：</i>"
        ),
        "language_picker_title": (
            "🌐 <b>选择语言 / Choose Language / Chọn ngôn ngữ</b>\n"
            "您可以随时在主菜单切换显示语言。"
        ),
        "language_updated": "✅ 已成功切换语言为 <b>简体中文</b>！",
        "banned_notice": "🚫 您的账号已被限制使用，请联系客服 {support_tg} / Zalo {support_zalo}。",
        "cancelled_notice": "✅ 已取消当前操作并返回主菜单。",
        "session_expired": "⚠️ 当前会话已过期，请从主菜单重新选择。",
        # Stock Vault
        "stock_cats_title": (
            "🛒 <b>24/7 自动发货账号库</b>\n"
            "• 您的余额：<b>{balance_vnd}</b> (≈ <b>{balance_usdt} USDT</b>)\n"
            "• 🟢 有货秒发 • 🔴 暂时缺货 (支持 FIFO 自动预订)\n\n"
            "请选择商品分类："
        ),
        "stock_cats_empty": "⚠️ 暂无上架商品分类。",
        "stock_prods_title": (
            "📂 <b>分类：{category_name}</b>\n"
            "• 您的余额：<b>{balance_vnd}</b>\n"
            "• 点击商品查看详情并自动购买："
        ),
        "stock_prods_empty": "⚠️ 分类 <b>{category_name}</b> 暂无在售商品。",
        "stock_detail_body": (
            "🛍 <b>{product_name}</b>\n"
            "• 所属分类：<b>{category_name}</b>\n"
            "• 单价：<b>{price_vnd}</b> (≈ <b>{price_usdt} USDT</b>)\n"
            "{partner_line}"
            "{coupon_line}"
            "• 当前库存：<b>{stock_status_icon} {stock_count} 件</b>\n"
            "• 质保说明：{warranty_desc}\n"
            "• 钱包余额：<b>{balance_vnd}</b>\n\n"
            "{action_prompt}"
        ),
        "stock_partner_line": "• 代理专享价 (-{discount_pct}%)：<b>{final_price_vnd}</b>\n",
        "stock_coupon_line": "• 优惠券 <code>{coupon_code}</code>：<b>-{coupon_discount_vnd}</b>\n",
        "stock_action_in_stock": "请选择购买数量，系统将从余额扣款并立即发货：",
        "stock_action_out_of_stock": (
            "🔴 该商品暂时缺货。\n"
            "您可以点击 <b>⏳ 立即预订 (FIFO)</b> —— 系统将安全托管款项，<b>补货后按先到先得顺序自动发货</b>（未发货前可随时取消并100%秒退回余额）。"
        ),
        "prompt_custom_qty": (
            "🔢 <b>请输入 {product_name} 的购买数量</b>\n"
            "• 可用库存：<b>{stock_count}</b>\n"
            "• 请输入 <code>1</code> 到 <code>{max_qty}</code> 之间的正整数："
        ),
        "prompt_preorder_qty": (
            "⏳ <b>FIFO 自动预订 — {product_name}</b>\n"
            "• 单价：<b>{price_vnd}</b>\n"
            "• 钱包余额：<b>{balance_vnd}</b>\n\n"
            "请选择或输入预订数量 (1–100)："
        ),
        "err_invalid_qty": "⚠️ 数量无效，请输入正整数（例如：<code>1</code>、<code>5</code>）。",
        "err_qty_exceeds_stock": "⚠️ 当前库存仅剩 <b>{stock_count}</b> 件，请输入不超过库存的数量。",
        "prompt_coupon_code": (
            "🎫 <b>输入 DTHub 优惠券 / 抵扣码</b>\n"
            "请发送您的优惠券代码（例如：<code>RF123456</code>）以享受立减："
        ),
        "coupon_applied": "✅ 已成功应用优惠券 <code>{coupon_code}</code>（可用余额：<b>{voucher_amount_vnd}</b>）！",
        "coupon_invalid": "❌ 优惠券无效：{error}",
        "coupon_removed": "🗑 已移除当前订单的优惠券。",
        "buy_success_header": "🎉 <b>购买成功 — 24/7 自动发货！</b>",
        "buy_success_body": (
            "• 订单号：<code>{order_code}</code>\n"
            "• 商品：<b>{product_name}</b> × <b>{quantity}</b>\n"
            "• 实付金额：<b>{total_paid_vnd}</b> (≈ <b>{total_paid_usdt} USDT</b>)\n"
            "{coupon_used_line}"
            "• 剩余余额：<b>{balance_after_vnd}</b>\n"
            "• 质保：{warranty_desc}\n\n"
            "📦 <b>发货内容：</b>\n"
            "<pre>{items_preview}</pre>"
        ),
        "buy_bulk_doc_caption": (
            "📎 <b>订单 #{order_code} 批量发货文件</b>\n"
            "• 商品：<b>{product_name}</b>（共 {quantity} 件）\n"
            "• 感谢您选择 {shop_name}！"
        ),
        "err_insufficient_balance": (
            "❌ <b>钱包余额不足！</b>\n"
            "• 需支付：<b>{needed_vnd}</b>\n"
            "• 当前余额：<b>{balance_vnd}</b>\n"
            "• 还差：<b>{shortfall_vnd}</b>\n\n"
            "请点击 <b>🏦 立即充值</b> 通过 VietQR 或 Binance Pay USDT 充值！"
        ),
        "err_out_of_stock_race": "⚠️ 刚刚库存已被抢购不足（当前仅剩 <b>{stock_count}</b> 件），您的钱包<b>未被扣款</b>，请重试或使用预订功能！",
        "err_purchase_failed": "❌ 无法完成购买：{error}",
        # Pre-Orders
        "preorder_created_body": (
            "⏳ <b>预订成功 (FIFO 队列)</b>\n"
            "• 预订编号：<code>{preorder_code}</code>\n"
            "• 商品：<b>{product_name}</b> × <b>{quantity}</b>\n"
            "• 已冻结余额：<b>{total_paid_vnd}</b>\n"
            "• 剩余余额：<b>{balance_after_vnd}</b>\n\n"
            "补货后系统将严格按 <b>FIFO 顺序自动发货</b>。\n"
            "未发货前可随时通过 <code>/dattruoc</code> 取消并 100% 退回余额！"
        ),
        "preorders_list_title": (
            "⏳ <b>您的预订订单列表</b>\n"
            "待发货订单将在补货后按先到先得 (FIFO) 自动发出："
        ),
        "preorders_empty": "📭 您目前没有任何预订订单。",
        "preorder_cancelled_msg": (
            "✅ <b>已取消预订 <code>{preorder_code}</code>！</b>\n"
            "• 已 100% 退款：<b>+{refund_vnd}</b>\n"
            "• 最新余额：<b>{balance_after_vnd}</b>"
        ),
        "preorder_cancel_failed": "⚠️ 无法取消该预订：{error}",
        "preorder_fulfilled_body": (
            "🎉 <b>您的预订 #{preorder_code} 已自动补货发货！</b>\n"
            "• 商品：<b>{product_name}</b> × <b>{quantity}</b>\n"
            "• 已付金额：<b>{total_paid_vnd}</b>\n\n"
            "📦 <b>发货内容：</b>\n"
            "<pre>{items_preview}</pre>"
        ),
        # Wallet / Deposit / Balance / History
        "balance_body": (
            "💳 <b>DTHUB 电子钱包</b>\n"
            "<blockquote>"
            "• 钱包 ID：<code>{chat_id}</code>\n"
            "• 可用余额：<b>{balance_vnd}</b> (≈ <b>{balance_usdt} USDT</b>)\n"
            "• 累计充值：<b>{total_deposited_vnd}</b>\n"
            "• 邀请返佣收益：<b>{referral_earned_vnd}</b>\n"
            "• 账户等级：<b>{partner_badge}</b>\n"
            "• 实时汇率：<code>1 USDT = {rate_vnd}</code>"
            "</blockquote>"
        ),
        "partner_badge_yes": "🤝 API 合作代理 (-{discount_pct}%)",
        "partner_badge_no": "标准会员",
        "deposit_choose_channel": (
            "🏦 <b>24/7 DTHub 钱包充值</b>\n"
            "• 当前余额：<b>{balance_vnd}</b> (≈ <b>{balance_usdt} USDT</b>)\n"
            "• 汇率：<code>1 USDT = {rate_vnd}</code>\n\n"
            "请选择充值通道："
        ),
        "deposit_vietqr_choose_amt": (
            "🏦 <b>VIETQR 自动扫码充值 (BVBANK)</b>\n"
            "• 填写准确附言后 15–60 秒自动到账。\n"
            "• 最低充值：<b>10,000 VNĐ</b>。\n\n"
            "请选择充值金额或自定义输入："
        ),
        "prompt_custom_deposit_vnd": (
            "✏️ <b>请输入要充值的 VNĐ 金额（最低 10,000）</b>\n"
            "例如：<code>50000</code> 或 <code>150000</code>："
        ),
        "err_min_deposit_vnd": "⚠️ 最低充值金额为 <b>10,000 VNĐ</b>，请输入 &gt;= 10000 的正整数。",
        "deposit_vietqr_caption": (
            "🏦 <b>VIETQR 自动充值二维码</b>\n"
            "• 充值单号：<code>{tx_code}</code>\n"
            "• 充值金额：<b>{amount_vnd}</b> (≈ <b>{amount_usdt} USDT</b>)\n"
            "• 银行：<b>{bank_name}</b>\n"
            "• 账号：<code>{account_number}</code>\n"
            "• 户名：<b>{account_name}</b>\n"
            "• 转账附言（务必一致）：<code>{tx_code}</code>\n\n"
            "⚡ 扫码或按附言转账后，系统 24/7 自动入账！"
        ),
        "deposit_vietqr_credited": (
            "✅ <b>VIETQR 充值已到账！</b>\n"
            "• 单号：<code>{tx_code}</code>\n"
            "• 到账金额：<b>+{amount_vnd}</b>\n"
            "• 当前余额：<b>{balance_after_vnd}</b> (≈ <b>{balance_after_usdt} USDT</b>)"
        ),
        "deposit_usdt_guide": (
            "💛 <b>BINANCE PAY (USDT) 充值</b>\n"
            "• Binance Pay ID：<code>{binance_pay_id}</code>\n"
            "• 当前汇率：<code>1 USDT = {rate_vnd}</code>\n"
            "• 备注参考：<code>{tx_hint}</code>\n\n"
            "⚠️ 管理员手动核对充值并增加余额。\n👉 通过 Binance Pay 转账后，请直接发送您的 <b>Binance Order ID（订单号）</b>："
        ),
        "deposit_usdt_unconfigured": "⚠️ 管理员尚未配置 Binance Pay ID，请使用 VietQR 或联系客服 {support_tg}！",
        "prompt_usdt_amount": (
            "💵 已记录 Binance 订单号：<code>{order_id}</code>\n"
            "请输入您转账的 <b>USDT 数量</b>（例如：<code>10</code> 或 <code>25.5</code>）："
        ),
        "err_invalid_usdt_order_id": "⚠️ Binance 订单号格式无效（至少 4 个字符），请重新输入：",
        "err_invalid_usdt_amount": "⚠️ USDT 数量无效（必须大于 0，例如 <code>5</code> 或 <code>12.5</code>），请重新输入：",
        "deposit_usdt_submitted": (
            "⏳ <b>BINANCE PAY 充值申请已提交！</b>\n"
            "• 申请单号：<code>{tx_code}</code>\n"
            "• Binance Order ID：<code>{order_id}</code>\n"
            "• 转账金额：<b>{amount_usdt} USDT</b>\n"
            "• 预计折合：<b>{estimated_vnd}</b> (汇率 <code>{rate_vnd}/USDT</code>)\n\n"
            "已推送给管理员一键审核，审核通过后余额立即到账！"
        ),
        "deposit_usdt_approved": (
            "✅ <b>BINANCE PAY (USDT) 充值已审核通过！</b>\n"
            "• 单号：<code>{tx_code}</code>\n"
            "• 数量：<b>{amount_usdt} USDT</b>\n"
            "• 入账金额：<b>+{amount_vnd}</b>\n"
            "• 最新余额：<b>{balance_after_vnd}</b>"
        ),
        "deposit_usdt_rejected": (
            "❌ <b>BINANCE PAY 充值申请 <code>{tx_code}</code> 未通过</b>\n"
            "• 原因：{reason}\n"
            "请核对 Order ID 或联系客服 {support_tg} / Zalo {support_zalo}。"
        ),
        "history_title": "📝 <b>最近钱包交易记录</b>",
        "history_empty": "📭 您暂无任何交易记录。",
        "tx_type_deposit_vietqr": "VietQR 充值",
        "tx_type_deposit_usdt": "Binance USDT 充值",
        "tx_type_purchase": "购买商品",
        "tx_type_preorder_hold": "预订冻结",
        "tx_type_preorder_refund": "预订退款",
        "tx_type_referral_bonus": "邀请返佣",
        "tx_type_admin_adjust": "余额调整",
        "tx_status_pending": "审核中",
        "tx_status_completed": "已完成",
        "tx_status_rejected": "已拒绝",
        "tx_status_refunded": "已退款",
        # Referral
        "referral_body": (
            "🎁 <b>邀请好友赚取 {ref_pct}% 返佣</b>\n"
            "• 将您的专属邀请链接分享给好友。\n"
            "• 好友通过机器人成功购买后，您将立即获得订单金额 <b>{ref_pct}%</b> 的钱包返佣！\n\n"
            "🔗 <b>您的专属邀请链接：</b>\n"
            "<code>{ref_link}</code>\n\n"
            "📊 <b>邀请统计：</b>\n"
            "• 已邀请人数：<b>{referred_count}</b>\n"
            "• 累计返佣：<b>{referral_earned_vnd}</b>"
        ),
        "referral_recorded": "🎁 您已通过好友邀请加入 DTHub，祝您购物愉快！",
        "referral_self_rejected": "⚠️ 不能使用自己的邀请链接。",
        "referral_bonus_received": (
            "🎁 <b>您收到了一笔邀请返佣！</b>\n"
            "• 返佣金额：<b>+{bonus_vnd}</b>（来自订单 <code>{order_code}</code> 的 {ref_pct}%）\n"
            "• 最新余额：<b>{balance_after_vnd}</b>"
        ),
        # Partner API
        "partner_body": (
            "🤝 <b>代理商 REST API v1 — DTHub 开放接口</b>\n"
            "• 代理状态：<b>{partner_badge}</b>\n"
            "• 代理折扣：<b>{discount_pct}%</b>\n"
            "• 当前 API Key：<code>{key_status}</code>\n\n"
            "📡 <b>接口地址 (请求头：<code>X-API-Key: &lt;key&gt;</code>)：</b>\n"
            "• <code>GET  {base_url}/api/v1/balance</code>\n"
            "• <code>GET  {base_url}/api/v1/products</code>\n"
            "• <code>POST {base_url}/api/v1/orders</code> — <code>{{\"product_id\": 1, \"quantity\": 1}}</code>\n\n"
            "🔐 <i>服务器仅存储 SHA-256 哈希，明文密钥仅在生成时展示一次！</i>"
        ),
        "partner_no_key": "尚未生成",
        "partner_key_created": (
            "🔑 <b>新 API Key 生成成功！</b>\n\n"
            "<code>{raw_api_key}</code>\n\n"
            "⚠️ <b>请立即妥善保存：</b>出于安全考虑，明文密钥仅展示 <b>一次</b>。如遗忘请点击重置生成新密钥。"
        ),
        # Help & Services Wallet Pay
        "help_body": (
            "🆘 <b>DTHub 24/7 帮助与客服中心</b>\n"
            "• 官网：<a href=\"{shop_url}\">dth206.vercel.app</a>\n"
            "• Telegram 客服：<b>{support_tg}</b>\n"
            "• Zalo 客服：<code>{support_zalo}</code>\n\n"
            "📌 <b>快捷指令：</b>\n"
            "• <code>/start</code> — 打开主菜单\n"
            "• <code>/nap</code> — 钱包充值 (VietQR / Binance USDT)\n"
            "• <code>/sodu</code> — 查看余额\n"
            "• <code>/lichsu</code> — 交易记录\n"
            "• <code>/dattruoc</code> — 管理预订订单\n"
            "• <code>/partner</code> — 获取代理 API Key\n"
            "• 您也可以直接发送订单号（如 <code>#TT123456</code>）、社媒链接或游戏 UID！"
        ),
        "service_wallet_paid_body": (
            "✅ <b>余额支付成功 — 订单 #{order_id}</b>\n"
            "• 服务：<b>{package_name}</b>\n"
            "• 目标：<code>{target}</code>\n"
            "• 已扣款：<b>{amount_vnd}</b>\n"
            "• 剩余余额：<b>{balance_after_vnd}</b>\n"
            "• 状态：<b>{dispatch_status}</b>\n\n"
            "订单完成后系统将第一时间通知您！"
        ),
    },
}


def normalize_lang(lang: str | None) -> str:
    """Normalize language code to one of ('vi', 'en', 'zh'), defaulting to 'vi'."""
    raw = str(lang or "").strip().lower()
    if raw.startswith("en"):
        return "en"
    if raw.startswith("zh") or raw.startswith("cn"):
        return "zh"
    return "vi"


def t(key: str, lang: str | None = "vi", **kwargs: Any) -> str:
    """Lookup localized string for `key` and safely format kwargs."""
    code = normalize_lang(lang)
    bundle = TRANSLATIONS.get(code) or TRANSLATIONS["vi"]
    template = bundle.get(key)
    if template is None:
        template = TRANSLATIONS["vi"].get(key, key)
    if kwargs:
        try:
            return template.format(**kwargs)
        except Exception:
            return template
    return template


def get_all_translation_keys() -> set[str]:
    """Return canonical set of all i18n keys."""
    return set(TRANSLATIONS["vi"].keys())


def match_reply_keyboard_action(text: str | None) -> str | None:
    """Map a localized Reply Keyboard button press back to canonical action ('menu'|'deposit'|'balance'|'history')."""
    cleaned = str(text or "").strip()
    if not cleaned:
        return None
    low = cleaned.lower()
    mapping = (
        ("menu", "rk_menu"),
        ("deposit", "rk_deposit"),
        ("balance", "rk_balance"),
        ("history", "rk_history"),
    )
    for action, key in mapping:
        for lang_code in SUPPORTED_LANGS:
            val = TRANSLATIONS[lang_code].get(key, "").strip()
            if val and (cleaned == val or low == val.lower()):
                return action
    return None


def fmt_vnd(amount: int | float) -> str:
    """Format integer VNĐ with dot thousand separators + 'đ' (e.g. 50.000đ)."""
    try:
        val = int(round(float(amount or 0)))
    except (TypeError, ValueError):
        val = 0
    return f"{val:,}".replace(",", ".") + "đ"


def fmt_usdt(amount_vnd: int | float, exchange_rate_usdt: float = DEFAULT_EXCHANGE_RATE_USDT) -> str:
    """Convert VNĐ to formatted USDT string (2 decimals, e.g. '1.96')."""
    import math

    try:
        rate = float(exchange_rate_usdt or DEFAULT_EXCHANGE_RATE_USDT)
        if not math.isfinite(rate) or rate <= 0:
            rate = float(DEFAULT_EXCHANGE_RATE_USDT)
        amt_f = float(amount_vnd or 0)
        usdt = (amt_f / rate) if math.isfinite(amt_f) else 0.0
    except (TypeError, ValueError):
        usdt = 0.0
    return f"{usdt:.2f}"


def get_public_shop_url() -> str:
    env_url = str(os.environ.get("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    if env_url.startswith(("http://", "https://")):
        return env_url
    return SHOP_URL.rstrip("/")
