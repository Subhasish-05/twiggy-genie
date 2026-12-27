from __future__ import annotations
from pydantic import BaseModel, Field


class SearchDish(BaseModel):
    id: str
    name: str
    price: float
    spice_level: int
    prep_minutes: int


class RestaurantSearchItem(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str
    price_band: int
    delivery_eta_minutes: int
    distance_km: float
    travel_minutes: int
    matching_dish_count: int
    sample_dishes: list[SearchDish]


class SearchRestaurantsOutput(BaseModel):
    count: int
    restaurants: list[RestaurantSearchItem]


class MenuRestaurant(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    open_hours: str


class MenuDish(BaseModel):
    id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: float
    prep_minutes: int
    rating: float
    eligible_for_user: bool
    ineligibility_reason: str | None = None


class GetMenuOutput(BaseModel):
    restaurant: MenuRestaurant
    ordering_allowed: bool
    dishes: list[MenuDish]


class CartRestaurant(BaseModel):
    id: str
    name: str
    city: str


class CartItemOutput(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: float
    line_total: float
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    spice_level: int


class CartOutput(BaseModel):
    restaurant: CartRestaurant | None = None
    items: list[CartItemOutput]
    total: float
    max_total_limit: float | None = None
    budget_exceeded: bool = False
    over_budget_by: float = 0


class BudgetIncreaseRequestOutput(BaseModel):
    budget_confirmation_id: str
    current_budget: float
    requested_budget: float
    cart_total: float
    expires_in_seconds: int
    message: str


class HighValueApprovalOutput(BaseModel):
    approved: bool
    confirmation_id: str
    message: str


class PreviewOutput(BaseModel):
    confirmation_id: str
    expires_in_seconds: int
    restaurant: dict[str, str]
    items: list[CartItemOutput]
    subtotal: float
    total: float
    currency: str
    delivery_eta_minutes: int
    distance_km: float
    travel_minutes: int
    requires_additional_confirmation: bool
    message: str


class PlaceOrderOutput(BaseModel):
    order_id: str
    status: str
    restaurant: str
    total: float
    delivery_eta_minutes: int
    message: str


class TrackOrderItem(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: float


class TrackOrderOutput(BaseModel):
    order_id: str
    status: str
    restaurant: str | None = None
    total: float
    delivery_eta_minutes: int
    items: list[TrackOrderItem]


class CancelOrderOutput(BaseModel):
    order_id: str
    status: str
    message: str


class UsualOrderItem(BaseModel):
    restaurant_id: str
    restaurant: str
    dish_id: str
    dish_name: str
    order_count: int
    total_quantity: int


class UsualOrdersOutput(BaseModel):
    count: int
    items: list[UsualOrderItem]
