from datetime import timezone

from sqlalchemy import select

from .models import Order, OrderEvent, utcnow

STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def advance_orders(db, seconds_per_stage=18):
    now = utcnow()
    for order in db.scalars(select(Order).where(Order.status.in_(STAGES[:-1]))):
        created = order.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        target = min(int((now - created).total_seconds() // seconds_per_stage), len(STAGES) - 1)
        current = STAGES.index(order.status)
        for status in STAGES[current + 1:target + 1]:
            order.status = status
            db.add(OrderEvent(order_id=order.id, status=status, created_at=now))
