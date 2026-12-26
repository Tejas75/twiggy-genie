import asyncio
import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from app.db import Cart, CartItem, Dish, Order, OrderConfirmation, Restaurant, SessionLocal, User
from app.guardrails import assert_dish_safe_for_user, calculate_eta, sanitize_untrusted_text

ORDER_LIFECYCLE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CANCELLABLE_STATUSES = {"PLACED", "ACCEPTED"}


def _cart_hash(items: list[CartItem]) -> str:
    raw = "|".join(sorted(f"{i.dish_id}:{i.quantity}" for i in items))
    return hashlib.sha256(raw.encode()).hexdigest()


def search_restaurants(
    db: Session,
    user: User,
    cuisine: str | None = None,
    query: str | None = None,
    min_rating: float | None = None,
    max_price_band: int | None = None,
    only_open: bool = True,
) -> list[dict]:
    q = db.query(Restaurant).filter(Restaurant.city.ilike(user.city))
    if only_open:
        q = q.filter(Restaurant.is_open.is_(True))
    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if query:
        q = q.filter(Restaurant.name.ilike(f"%{query}%"))
    if min_rating is not None:
        q = q.filter(Restaurant.rating >= min_rating)
    if max_price_band is not None:
        q = q.filter(Restaurant.price_band <= max_price_band)

    results = []
    for r in q.order_by(Restaurant.rating.desc()).limit(15).all():
        eta = calculate_eta(20, user.lat, user.lng, r.lat, r.lng)
        results.append({
            "id": r.id,
            "name": r.name,
            "city": r.city,
            "cuisine": r.cuisine,
            "rating": r.rating,
            "price_band": r.price_band,
            "is_open": r.is_open,
            "open_hours": r.open_hours,
            "approx_eta_minutes": eta,
            "description": sanitize_untrusted_text(r.description),
        })
    return results


def get_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    include_unsafe: bool = False,
) -> dict:
    rest = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if not rest:
        raise ValueError(f"Restaurant {restaurant_id} not found.")

    q = db.query(Dish).filter(Dish.restaurant_id == restaurant_id)
    if max_price is not None:
        q = q.filter(Dish.price <= max_price)
    if min_spice is not None:
        q = q.filter(Dish.spice_level >= min_spice)
    if max_spice is not None:
        q = q.filter(Dish.spice_level <= max_spice)

    dishes_out = []
    for d in q.order_by(Dish.rating.desc()).all():
        safe = True
        reason = None
        try:
            assert_dish_safe_for_user(d, user)
        except ValueError as e:
            safe = False
            reason = str(e)

        if safe or include_unsafe:
            dishes_out.append({
                "id": d.id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "allergens": d.allergens,
                "price": d.price,
                "prep_minutes": d.prep_minutes,
                "eta_minutes": calculate_eta(d.prep_minutes, user.lat, user.lng, rest.lat, rest.lng),
                "rating": d.rating,
                "safe_for_user": safe,
                "safety_note": reason,
            })

    return {
        "restaurant": {
            "id": rest.id,
            "name": rest.name,
            "cuisine": rest.cuisine,
            "is_open": rest.is_open,
            "rating": rest.rating,
            "description": sanitize_untrusted_text(rest.description),
        },
        "dishes": dishes_out,
    }


def _get_or_create_cart(db: Session, user: User) -> Cart:
    cart = db.query(Cart).filter(Cart.user_id == user.id).first()
    if not cart:
        cart = Cart(id=f"C-{uuid.uuid4().hex[:8]}", user_id=user.id)
        db.add(cart)
        db.commit()
        db.refresh(cart)
    return cart


def add_to_cart(db: Session, user: User, dish_id: str, quantity: int = 1) -> dict:
    if quantity < 1 or quantity > 20:
        raise ValueError("Quantity must be between 1 and 20.")

    dish = db.query(Dish).filter(Dish.id == dish_id).first()
    if not dish:
        raise ValueError(f"Dish {dish_id} not found.")

    rest = db.query(Restaurant).filter(Restaurant.id == dish.restaurant_id).first()
    if not rest or not rest.is_open:
        raise ValueError(f"RESTAURANT_CLOSED: {rest.name if rest else 'Restaurant'} is currently closed.")

    assert_dish_safe_for_user(dish, user)

    cart = _get_or_create_cart(db, user)
    if cart.restaurant_id and cart.restaurant_id != dish.restaurant_id:
        for item in list(cart.items):
            db.delete(item)
        cart.restaurant_id = dish.restaurant_id
    elif not cart.restaurant_id:
        cart.restaurant_id = dish.restaurant_id

    existing = next((i for i in cart.items if i.dish_id == dish_id), None)
    if existing:
        existing.quantity += quantity
    else:
        db.add(CartItem(id=f"CI-{uuid.uuid4().hex[:8]}", cart_id=cart.id, dish_id=dish.id, quantity=quantity))

    db.commit()
    return view_cart(db, user)


def remove_from_cart(db: Session, user: User, dish_id: str) -> dict:
    cart = _get_or_create_cart(db, user)
    item = next((i for i in cart.items if i.dish_id == dish_id), None)
    if item:
        db.delete(item)
        db.commit()
    db.refresh(cart)
    if not cart.items:
        cart.restaurant_id = None
        db.commit()
    return view_cart(db, user)


def view_cart(db: Session, user: User) -> dict:
    cart = db.query(Cart).filter(Cart.user_id == user.id).first()
    if not cart or not cart.items:
        return {"restaurant_id": None, "restaurant_name": None, "items": [], "subtotal": 0, "eta_minutes": 0}

    rest = db.query(Restaurant).filter(Restaurant.id == cart.restaurant_id).first()
    items_out = []
    subtotal = 0
    max_prep = 0
    for i in cart.items:
        d = i.dish
        line_total = d.price * i.quantity
        subtotal += line_total
        max_prep = max(max_prep, d.prep_minutes)
        items_out.append({
            "dish_id": d.id,
            "name": d.name,
            "price": d.price,
            "quantity": i.quantity,
            "line_total": line_total,
        })

    eta = calculate_eta(max_prep, user.lat, user.lng, rest.lat, rest.lng) if rest else 0
    return {
        "restaurant_id": cart.restaurant_id,
        "restaurant_name": rest.name if rest else None,
        "items": items_out,
        "subtotal": subtotal,
        "eta_minutes": eta,
    }


def preview_order(db: Session, user: User) -> dict:
    cart = db.query(Cart).filter(Cart.user_id == user.id).first()
    if not cart or not cart.items:
        raise ValueError("Cart is empty. Add items before calling preview_order.")

    rest = db.query(Restaurant).filter(Restaurant.id == cart.restaurant_id).first()
    if not rest or not rest.is_open:
        raise ValueError("RESTAURANT_CLOSED: Cannot place order for a closed restaurant.")

    for i in cart.items:
        assert_dish_safe_for_user(i.dish, user)

    summary = view_cart(db, user)
    total = summary["subtotal"]
    conf_id = f"CONF-{uuid.uuid4().hex[:10].upper()}"
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)

    conf = OrderConfirmation(
        id=conf_id,
        user_id=user.id,
        cart_hash=_cart_hash(cart.items),
        total_amount=total,
        expires_at=expires_at,
        used=False,
    )
    db.add(conf)
    db.commit()

    return {
        "confirmation_id": conf_id,
        "expires_at": expires_at.isoformat(),
        "requires_high_value_confirmation": total > 2000,
        "budget_warning": total > user.budget,
        **summary,
    }


def place_order(db: Session, user: User, confirmation_id: str, confirm_high_value: bool = False) -> dict:
    if not confirmation_id:
        raise ValueError("MISSING_CONFIRMATION_ID: Call preview_order first.")

    conf = db.query(OrderConfirmation).filter(OrderConfirmation.id == confirmation_id).first()
    if not conf or conf.user_id != user.id:
        raise ValueError("INVALID_CONFIRMATION_ID: Confirmation not found for this user.")
    if conf.used:
        raise ValueError("CONFIRMATION_ALREADY_USED: Generate a new preview_order.")

    now = datetime.now(timezone.utc)
    exp = conf.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < now:
        raise ValueError("CONFIRMATION_EXPIRED: Call preview_order again.")

    cart = db.query(Cart).filter(Cart.user_id == user.id).first()
    if not cart or not cart.items:
        raise ValueError("Cart is empty.")

    if _cart_hash(cart.items) != conf.cart_hash:
        raise ValueError("CART_MODIFIED: Cart changed after preview_order. Preview again.")

    if conf.total_amount > 2000 and not confirm_high_value:
        raise ValueError(
            f"HIGH_VALUE_ORDER: Total is ₹{conf.total_amount} (> ₹2,000). Ask user to explicitly confirm again."
        )

    summary = view_cart(db, user)
    order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"
    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=cart.restaurant_id,
        status="PLACED",
        total_amount=summary["subtotal"],
        eta_minutes=summary["eta_minutes"],
        items_json=summary["items"],
    )
    conf.used = True
    db.add(order)
    for item in list(cart.items):
        db.delete(item)
    cart.restaurant_id = None
    db.commit()

    return {
        "order_id": order.id,
        "status": order.status,
        "total_amount": order.total_amount,
        "eta_minutes": order.eta_minutes,
        "items": order.items_json,
    }


def track_order(db: Session, user: User, order_id: str) -> dict:
    order = db.query(Order).filter(Order.id == order_id, Order.user_id == user.id).first()
    if not order:
        raise ValueError(f"Order {order_id} not found.")
    return {
        "order_id": order.id,
        "restaurant_id": order.restaurant_id,
        "status": order.status,
        "total_amount": order.total_amount,
        "eta_minutes": order.eta_minutes,
        "items": order.items_json,
    }


def cancel_order(db: Session, user: User, order_id: str) -> dict:
    order = db.query(Order).filter(Order.id == order_id, Order.user_id == user.id).first()
    if not order:
        raise ValueError(f"Order {order_id} not found.")
    if order.status not in CANCELLABLE_STATUSES:
        raise ValueError(f"CANNOT_CANCEL: Order is already {order.status}.")
    order.status = "CANCELLED"
    db.commit()
    return {"order_id": order.id, "status": order.status}


async def simulate_order_lifecycle(order_id: str):
    delays = [8, 12, 15, 12]
    for next_status, delay in zip(ORDER_LIFECYCLE[1:], delays):
        await asyncio.sleep(delay)
        db = SessionLocal()
        try:
            order = db.query(Order).filter(Order.id == order_id).first()
            if not order or order.status == "CANCELLED":
                return
            order.status = next_status
            db.commit()
        finally:
            db.close()
