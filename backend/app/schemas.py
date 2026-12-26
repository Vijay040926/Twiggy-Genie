from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]


class ProfileInput(BaseModel):
    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: int = Field(gt=0)
    address: str = ""


class DishOutput(BaseModel):
    id: str
    restaurant_id: str
    name: str
    diet: Diet
    spice_level: str
    allergens: list[str]
    prep_minutes: int
    price_paise: int
    description: str


class RestaurantOutput(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    is_open: bool
    rating: float
    distance_km: float
    description: str
    eta_minutes: int | None = None


class MenuOutput(BaseModel):
    restaurant: RestaurantOutput
    dishes: list[DishOutput]


class AddInput(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=99)


class CartItemOutput(DishOutput):
    quantity: int


class CartOutput(BaseModel):
    id: int
    version: int
    restaurant_id: str | None
    items: list[CartItemOutput]
    total_paise: int


class PreviewOutput(BaseModel):
    confirmation_id: str
    eta_minutes: int | None = None
    expires_at: datetime
    secondary_confirmation_required: bool
    cart: CartOutput


class PlaceInput(BaseModel):
    confirmation_id: str
    secondary_confirmed: bool = False


class OrderOutput(BaseModel):
    id: int
    status: str
    total_paise: int
    eta_minutes: int
    created_at: datetime
