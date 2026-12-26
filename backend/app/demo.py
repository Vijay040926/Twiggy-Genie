from sqlalchemy import select

from .models import Profile, User


def demo_user_id(db):
    user = db.scalar(select(User).order_by(User.id).limit(1))
    if user is None:
        user = User()
        db.add(user)
        db.flush()
        db.add(Profile(user_id=user.id, diet="nonveg", allergens=[], city="Bengaluru",
                       budget_paise=500_000, address="Demo address"))
        db.flush()
    return user.id
