from mcp.server.fastmcp import FastMCP

from backend.app import commerce
from backend.app.database import SessionLocal
from backend.app.demo import demo_user_id
from backend.app.schemas import CartOutput, MenuOutput, OrderOutput, PreviewOutput, RestaurantOutput


def create_mcp_server():
    server = FastMCP("Twiggy Genie", streamable_http_path="/mcp", stateless_http=True)

    @server.tool()
    def search_restaurants(city: str, cuisine: str | None = None, veg: bool = False,
                           max_price_paise: int | None = None, min_rating: float = 0,
                           max_eta: int | None = None) -> list[RestaurantOutput]:
        """Find restaurants matching the supplied filters."""
        with SessionLocal() as db:
            return [RestaurantOutput.model_validate(r) for r in commerce.search_restaurants(
                db, city, cuisine, veg, max_price_paise, min_rating, max_eta)]

    @server.tool()
    def get_menu(restaurant_id: str) -> MenuOutput:
        """List a restaurant's menu."""
        with SessionLocal() as db:
            return MenuOutput.model_validate(commerce.get_menu(db, restaurant_id))

    @server.tool()
    def add_to_cart(dish_id: str, quantity: int = 1, set_quantity: bool = False) -> CartOutput:
        """Add a dish to the cart. Set set_quantity=true to set an existing item quantity, or remove it with quantity=0."""
        with SessionLocal.begin() as db:
            return CartOutput.model_validate(commerce.set_cart_quantity(db, demo_user_id(db), dish_id, quantity) if set_quantity else commerce.add_to_cart(db, demo_user_id(db), dish_id, quantity))

    @server.tool()
    def view_cart() -> CartOutput:
        """Show the local demo cart."""
        with SessionLocal.begin() as db:
            return CartOutput.model_validate(commerce.view_cart(db, demo_user_id(db)))

    @server.tool()
    def preview_order() -> PreviewOutput:
        """Preview the cart and obtain a confirmation ID."""
        with SessionLocal.begin() as db:
            return PreviewOutput.model_validate(commerce.preview_order(db, demo_user_id(db)))

    @server.tool()
    def place_order(confirmation_id: str, secondary_confirmed: bool = False) -> OrderOutput:
        """Place the previewed order after user confirmation."""
        with SessionLocal.begin() as db:
            return OrderOutput.model_validate(commerce.place_order(db, demo_user_id(db), confirmation_id, secondary_confirmed))

    @server.tool()
    def track_order(order_id: int) -> OrderOutput:
        """Get the current order status."""
        with SessionLocal.begin() as db:
            return OrderOutput.model_validate(commerce.track_order(db, demo_user_id(db), order_id))

    @server.tool()
    def cancel_order(order_id: int) -> OrderOutput:
        """Cancel an eligible order."""
        with SessionLocal.begin() as db:
            return OrderOutput.model_validate(commerce.cancel_order(db, demo_user_id(db), order_id))

    return server


def create_mcp_app():
    return create_mcp_server().streamable_http_app()
