"""Test helper: act as the buyer of an order (the public status endpoints answer 404 to anyone else)."""
import models


def owner_headers(code):
    """`X-Order-Token` header for an order code, or for the first order of a cart code."""
    db = models.SessionLocal()
    try:
        order = (
            db.query(models.Order).filter(models.Order.order_id == code).first()
            or db.query(models.Order).filter(models.Order.batch_code == code).first()
        )
        return {"X-Order-Token": order.token} if order is not None and order.token else {}
    finally:
        db.close()
