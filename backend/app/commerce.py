import math
import re
import uuid
from datetime import timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import delete, func, select

from .guardrails import normalize_catalog_text, validate_dish, validate_total
from .models import Cart, CartItem, Dish, Order, OrderEvent, OrderItem, OrderPreview, Profile, Restaurant, utcnow


def required(db, model, key):
    row = db.get(model, key)
    if row is None:
        raise HTTPException(404, f"{model.__name__} not found")
    return row


def restaurant_data(r):
    return {"id": r.id, "name": r.name, "city": r.city, "cuisine": r.cuisine,
            "is_open": r.is_open, "rating": r.rating, "distance_km": r.distance_km,
            "description": normalize_catalog_text(r.description)}


def dish_data(d):
    return {"id": d.id, "restaurant_id": d.restaurant_id, "name": d.name, "diet": d.diet,
            "spice_level": d.spice_level, "allergens": d.allergens, "prep_minutes": d.prep_minutes,
            "price_paise": d.price_paise, "description": normalize_catalog_text(d.description)}


def eta(prep_minutes, distance_km):
    return prep_minutes + math.ceil(distance_km / 20 * 60)


def restaurant_eta(db, restaurant):
    prep = db.scalar(select(func.min(Dish.prep_minutes)).where(Dish.restaurant_id == restaurant.id))
    return eta(prep, restaurant.distance_km) if prep is not None else None


def search_restaurants(db, city, cuisine=None, veg=False, max_price_paise=None,
                       min_rating=0, max_eta=None, open_only=True):
    query = select(Restaurant).where(Restaurant.city.ilike(city), Restaurant.rating >= min_rating)
    terms = re.findall(r"\w+", cuisine.casefold()) if cuisine else []
    if open_only:
        query = query.where(Restaurant.is_open.is_(True))
    results = []
    for r in db.scalars(query.order_by(Restaurant.rating.desc(), Restaurant.id)):
        dishes = list(db.scalars(select(Dish).where(Dish.restaurant_id == r.id)))
        if veg:
            dishes = [d for d in dishes if d.diet in {"veg", "jain"}]
        if max_price_paise is not None:
            dishes = [d for d in dishes if d.price_paise <= max_price_paise]
        if not dishes:
            continue
        if terms:
            restaurant_text = " ".join((r.cuisine, r.name, r.description)).casefold()
            if not any(all(term in f"{restaurant_text} {d.name} {d.description}".casefold()
                           for term in terms) for d in dishes):
                continue
        minutes = restaurant_eta(db, r)
        if max_eta is not None and minutes > max_eta:
            continue
        results.append({**restaurant_data(r), "eta_minutes": minutes})
    return results


def get_menu(db, restaurant_id):
    r = required(db, Restaurant, restaurant_id)
    return {"restaurant": restaurant_data(r), "dishes": [
        dish_data(d) for d in db.scalars(select(Dish).where(Dish.restaurant_id == r.id).order_by(Dish.id))
    ]}


def get_cart(db, user_id):
    cart = db.scalar(select(Cart).where(Cart.user_id == user_id))
    if cart is None:
        cart = Cart(user_id=user_id, version=0)
        db.add(cart)
        db.flush()
    return cart


def cart_rows(db, cart):
    return list(db.execute(select(CartItem, Dish).join(Dish, Dish.id == CartItem.dish_id)
                           .where(CartItem.cart_id == cart.id)))


def view_cart(db, user_id):
    cart = get_cart(db, user_id)
    rows = cart_rows(db, cart)
    return {"id": cart.id, "version": cart.version, "restaurant_id": cart.restaurant_id,
            "items": [{**dish_data(d), "quantity": item.quantity} for item, d in rows],
            "total_paise": sum(item.quantity * d.price_paise for item, d in rows)}


def add_to_cart(db, user_id, dish_id, quantity=1):
    if quantity < 1 or quantity > 99:
        raise HTTPException(422, "Quantity must be between 1 and 99")
    profile = required(db, Profile, user_id)
    dish = required(db, Dish, dish_id)
    restaurant = required(db, Restaurant, dish.restaurant_id)
    validate_dish(profile, dish, restaurant)
    if restaurant.city.casefold() != profile.city.casefold():
        raise HTTPException(422, "Restaurant is outside the profile city")
    cart = get_cart(db, user_id)
    if cart.restaurant_id not in (None, restaurant.id):
        raise HTTPException(409, "Cart contains items from another restaurant")
    item = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id))
    if item:
        if item.quantity + quantity > 99:
            raise HTTPException(422, "Quantity exceeds 99")
        item.quantity += quantity
    else:
        db.add(CartItem(cart_id=cart.id, dish_id=dish_id, quantity=quantity))
    cart.restaurant_id = restaurant.id
    cart.version += 1
    db.flush()
    return view_cart(db, user_id)


def preview_order(db, user_id):
    cart = get_cart(db, user_id)
    rows = cart_rows(db, cart)
    if not rows:
        raise HTTPException(409, "Cart is empty")
    profile = required(db, Profile, user_id)
    for _, dish in rows:
        validate_dish(profile, dish, required(db, Restaurant, dish.restaurant_id))
    total = sum(item.quantity * dish.price_paise for item, dish in rows)
    if total > profile.budget_paise:
        raise HTTPException(422, "Cart exceeds profile budget")
    preview = OrderPreview(id=uuid.uuid4().hex, user_id=user_id, cart_version=cart.version,
                           total_paise=total, expires_at=utcnow() + timedelta(minutes=5))
    db.add(preview)
    db.flush()
    restaurant = required(db, Restaurant, cart.restaurant_id)
    return {"confirmation_id": preview.id, "expires_at": preview.expires_at,
            "eta_minutes": restaurant_eta(db, restaurant),
            "secondary_confirmation_required": total > 200_000, "cart": view_cart(db, user_id)}


def place_order(db, user_id, confirmation_id, secondary_confirmed=False):
    preview = db.get(OrderPreview, confirmation_id)
    if preview is None or preview.user_id != user_id or preview.used:
        raise HTTPException(409, "Invalid confirmation")
    expiry = preview.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    if expiry <= utcnow():
        raise HTTPException(409, "Confirmation expired")
    cart = get_cart(db, user_id)
    if cart.version != preview.cart_version:
        raise HTTPException(409, "Cart changed since preview")
    rows = cart_rows(db, cart)
    if not rows:
        raise HTTPException(409, "Cart is empty")
    profile = required(db, Profile, user_id)
    restaurant = required(db, Restaurant, cart.restaurant_id)
    for _, dish in rows:
        validate_dish(profile, dish, restaurant)
    total = sum(item.quantity * dish.price_paise for item, dish in rows)
    if total != preview.total_paise:
        raise HTTPException(409, "Cart total changed")
    validate_total(profile, total, secondary_confirmed)
    order = Order(user_id=user_id, restaurant_id=restaurant.id, total_paise=total, status="PLACED",
                  eta_minutes=restaurant_eta(db, restaurant),
                  address=profile.address)
    db.add(order)
    db.flush()
    for item, dish in rows:
        db.add(OrderItem(order_id=order.id, dish_id=dish.id, name=dish.name,
                         price_paise=dish.price_paise, quantity=item.quantity))
    db.add(OrderEvent(order_id=order.id, status="PLACED"))
    preview.used = True
    db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    cart.version += 1
    return order_data(order)


def order_data(order):
    return {"id": order.id, "status": order.status, "total_paise": order.total_paise,
            "eta_minutes": order.eta_minutes, "created_at": order.created_at}


def owned_order(db, user_id, order_id):
    order = db.scalar(select(Order).where(Order.id == order_id, Order.user_id == user_id))
    if order is None:
        raise HTTPException(404, "Order not found")
    return order


def track_order(db, user_id, order_id):
    return order_data(owned_order(db, user_id, order_id))


def cancel_order(db, user_id, order_id):
    order = owned_order(db, user_id, order_id)
    if order.status not in {"PLACED", "ACCEPTED"}:
        raise HTTPException(409, "Order can no longer be cancelled")
    order.status = "CANCELLED"
    db.add(OrderEvent(order_id=order.id, status=order.status))
    return order_data(order)


def set_cart_quantity(db, user_id, dish_id, quantity):
    if quantity < 0 or quantity > 99:
        raise HTTPException(422, "Quantity must be between 0 and 99")
    cart = get_cart(db, user_id)
    item = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id))
    if item is None:
        raise HTTPException(404, "Cart item not found")
    if quantity == 0:
        db.delete(item)
        db.flush()
        if not db.scalar(select(CartItem.id).where(CartItem.cart_id == cart.id).limit(1)):
            cart.restaurant_id = None
    else:
        item.quantity = quantity
    cart.version += 1
    db.flush()
    return view_cart(db, user_id)

def clear_cart(db, user_id):
    cart = get_cart(db, user_id)
    db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    cart.version += 1
    db.flush()
    return view_cart(db, user_id)
