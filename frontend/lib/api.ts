export const API_BASE = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

export type UserProfile = {
  id: string;
  name: string;
  email: string | null;
  diet: "veg" | "jain" | "eggetarian" | "nonveg";
  allergens: string[];
  city: string;
  budget: number;
  address: string | null;
};

export type Restaurant = {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  is_open: boolean;
  open_hours: string;
  price_band: number;
  delivery_eta_minutes: number;
  distance_km: number;
  travel_minutes: number;
  matching_dish_count: number;
  total_dish_count?: number;
  can_order?: boolean;
  sample_dishes: Array<{
    id: string;
    name: string;
    price: number;
    spice_level: number;
    prep_minutes: number;
  }>;
};

export type Dish = {
  id: string;
  name: string;
  veg_type: "veg" | "egg" | "nonveg";
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  eligible_for_user: boolean;
  ineligibility_reason: string | null;
};

export type RestaurantMenu = {
  restaurant: {
    id: string;
    name: string;
    city: string;
    cuisine: string;
    rating: number;
    is_open: boolean;
    open_hours: string;
  };
  ordering_allowed: boolean;
  dishes: Dish[];
};

export type CartItem = {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  veg_type?: string;
  jain_friendly?: boolean;
  allergens?: string[];
  spice_level?: number;
};

export type CartData = {
  restaurant: { id: string; name: string; city: string } | null;
  items: CartItem[];
  total: number;
  max_total_limit: number | null;
  budget_exceeded: boolean;
  over_budget_by: number;
};

export type OrderPreview = {
  confirmation_id: string;
  expires_in_seconds: number;
  restaurant: { id: string; name: string };
  items: CartItem[];
  subtotal: number;
  total: number;
  currency: string;
  delivery_eta_minutes: number;
  distance_km: number;
  travel_minutes: number;
  requires_additional_confirmation: boolean;
  message: string;
};

export type OrderRecord = {
  order_id: string;
  status: string;
  restaurant: string | null;
  total: number;
  delivery_eta_minutes: number;
  items?: CartItem[];
  created_at?: string | null;
  delivery_address?: string | null;
};

export async function apiRequest<T>(
  path: string,
  token?: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });

  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json")
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    const detail =
      typeof payload === "object" && payload !== null && "detail" in payload
        ? String((payload as { detail: unknown }).detail)
        : typeof payload === "string" && payload
          ? payload
          : `Request failed (${response.status})`;
    throw new Error(detail);
  }

  return payload as T;
}

export const jsonBody = (value: unknown): RequestInit => ({
  method: "POST",
  body: JSON.stringify(value),
});
