"""What LUMI may know about its owner's orders: the name of the service and the state of the latest one.

No order code, account name, phone number or price: this text also goes to the AI provider.
"""
from __future__ import annotations

import re
from datetime import timezone

import models
from services.lumi import clock

STATES = {  # stored status -> how LUMI says it
    "PENDING": "đang chờ thanh toán", "WAITING_PAYMENT": "đang chờ thanh toán", "PARTIAL_PAID": "thanh toán còn thiếu",
    "PAID": "đã thanh toán, sắp được xử lý", "DISPATCHING": "đang được gửi đi xử lý", "PROCESSING": "đang được xử lý",
    "COMPLETED": "đã hoàn tất", "DONE": "đã hoàn tất", "SUCCESS": "đã hoàn tất",
    "FAILED": "đang gặp trục trặc, shop sẽ kiểm tra", "MANUAL_REVIEW": "đang được nhân viên kiểm tra",
    "CANCELLED": "đã hủy", "CANCELED": "đã hủy", "EXPIRED": "đã hết hạn thanh toán", "REFUNDED": "đã được hoàn tiền",
}


def latest(db, user) -> dict | None:
    """``{"service", "status", "ago"}`` of the newest order, or None."""
    from services.telegram_order_access import owned_orders_query

    if user is None or not user.telegram_id:
        return None
    row = owned_orders_query(db, user.telegram_id).order_by(models.Order.created_at.desc()).first()
    if row is None:
        return None
    service = re.sub(r"[^\s@]+@[^\s@]+|https?://\S+|\+?\d(?:[\s.\-]?\d){6,}", "", str(
        row.package_name or row.service_type or "Dịch vụ DTHub"))
    return {"service": " ".join(service.split())[:60] or "Dịch vụ DTHub",
            "status": STATES.get(str(row.status or "PENDING").upper(), "đang được xử lý"), "ago": _ago(row.created_at)}


def _ago(at) -> str:
    if at is None:
        return ""
    moment = at if at.tzinfo else at.replace(tzinfo=clock.VN)
    minutes = max(0, clock.now() - int(moment.astimezone(timezone.utc).timestamp())) // 60
    if minutes < 60:
        return f"{max(1, minutes)} phút trước"
    return f"{minutes // 60} giờ trước" if minutes < 48 * 60 else f"{minutes // 1440} ngày trước"
