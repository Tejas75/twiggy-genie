import contextvars
import json
from mcp.server.fastmcp import FastMCP
from app.db import SessionLocal, User
from app import service

current_user_token: contextvars.ContextVar[str] = contextvars.ContextVar("current_user_token", default="")

mcp = FastMCP("Twiggy MCP", stateless_http=True)


def _with_user(fn):
    db = SessionLocal()
    try:
        token = current_user_token.get()
        if not token:
            raise ValueError("UNAUTHORIZED: Missing bearer token.")
        user = db.query(User).filter(User.token == token).first()
        if not user:
            raise ValueError("UNAUTHORIZED: Invalid bearer token.")
        return json.dumps(fn(db, user), ensure_ascii=False)
    finally:
        db.close()


@mcp.tool()
def search_restaurants(
    cuisine: str | None = None,
    query: str | None = None,
    min_rating: float | None = None,
    max_price_band: int | None = None,
    only_open: bool = True,
) -> str:
    """Search restaurants in the user's city with ETA, rating, and cuisine filters."""
    return _with_user(
        lambda db, u: service.search_restaurants(db, u, cuisine, query, min_rating, max_price_band, only_open)
    )


@mcp.tool()
def get_menu(
    restaurant_id: str,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
) -> str:
    """Get safe menu dishes for a restaurant (e.g. R001), filtered for the user's diet and allergens."""
    return _with_user(
        lambda db, u: service.get_menu(db, u, restaurant_id, max_price, min_spice, max_spice)
    )


@mcp.tool()
def add_to_cart(dish_id: str, quantity: int = 1) -> str:
    """Add a dish (e.g. D0001) to the cart. Enforces diet, allergen, and closed-restaurant rules in code."""
    return _with_user(lambda db, u: service.add_to_cart(db, u, dish_id, quantity))


@mcp.tool()
def view_cart() -> str:
    """View current cart items, subtotal, and estimated delivery time."""
    return _with_user(lambda db, u: service.view_cart(db, u))


@mcp.tool()
def preview_order() -> str:
    """Preview the cart and generate a confirmation_id required to call place_order."""
    return _with_user(lambda db, u: service.preview_order(db, u))


@mcp.tool()
def place_order(confirmation_id: str, confirm_high_value: bool = False) -> str:
    """Place an order using a valid confirmation_id from preview_order."""
    return _with_user(lambda db, u: service.place_order(db, u, confirmation_id, confirm_high_value))


@mcp.tool()
def track_order(order_id: str) -> str:
    """Check current delivery status of an order."""
    return _with_user(lambda db, u: service.track_order(db, u, order_id))


@mcp.tool()
def cancel_order(order_id: str) -> str:
    """Cancel an order if it is still in PLACED or ACCEPTED status."""
    return _with_user(lambda db, u: service.cancel_order(db, u, order_id))
