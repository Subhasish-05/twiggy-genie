"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { useVoice } from "../hooks/useVoice";
import { watchOrder } from "../lib/orderTracking";
import {
  API_BASE,
  apiRequest,
  jsonBody,
  type CartData,
  type Dish,
  type OrderPreview,
  type OrderRecord,
  type Restaurant,
  type RestaurantMenu,
  type UserProfile,
} from "../lib/api";

type AuthMode = "login" | "signup" | "demo";
type View = "explore" | "orders" | "profile";
type TraceItem = { tool: string; arguments?: unknown; result?: unknown };
type ChatMessage = { role: "user" | "assistant"; text: string; trace?: TraceItem[] };
type CheckoutStep = "preview" | "high-value" | null;

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const DIETS = ["veg", "jain", "eggetarian", "nonveg"] as const;
const EMPTY_CART: CartData = {
  restaurant: null,
  items: [],
  total: 0,
  max_total_limit: null,
  budget_exceeded: false,
  over_budget_by: 0,
};

function currency(value: number) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(value || 0);
}

function cuisineEmoji(cuisine: string) {
  const value = cuisine.toLowerCase();
  if (value.includes("south")) return "🥞";
  if (value.includes("north") || value.includes("punjabi")) return "🫓";
  if (value.includes("biryani") || value.includes("mughlai")) return "🍛";
  if (value.includes("chinese") || value.includes("asian")) return "🥡";
  if (value.includes("italian") || value.includes("pizza")) return "🍕";
  if (value.includes("dessert") || value.includes("sweet")) return "🍰";
  if (value.includes("cafe") || value.includes("beverage")) return "☕";
  return "🍽️";
}

function dishEmoji(name: string) {
  const value = name.toLowerCase();
  if (value.includes("biryani") || value.includes("rice")) return "🍚";
  if (value.includes("dosa") || value.includes("uttapam")) return "🥞";
  if (value.includes("paneer") || value.includes("tikka")) return "🍢";
  if (value.includes("burger")) return "🍔";
  if (value.includes("pizza")) return "🍕";
  if (value.includes("cake") || value.includes("sweet") || value.includes("gulab")) return "🍰";
  if (value.includes("noodle") || value.includes("manchurian")) return "🍜";
  if (value.includes("roll") || value.includes("wrap")) return "🌯";
  if (value.includes("chicken") || value.includes("fish") || value.includes("mutton")) return "🍗";
  return "🥘";
}

function foodTypeLabel(type: string) {
  if (type === "veg") return "Vegetarian";
  if (type === "egg") return "Contains egg";
  return "Non-vegetarian";
}

export default function Home() {
  const [token, setToken] = useState("");
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [booting, setBooting] = useState(true);
  const [authMode, setAuthMode] = useState<AuthMode>("demo");
  const [view, setView] = useState<View>("explore");
  const [authBusy, setAuthBusy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [address, setAddress] = useState("");
  const [authCity, setAuthCity] = useState("Bengaluru");
  const [authDiet, setAuthDiet] = useState<UserProfile["diet"]>("veg");
  const [authAllergens, setAuthAllergens] = useState("peanut");
  const [authBudget, setAuthBudget] = useState("500");

  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [restaurantsLoading, setRestaurantsLoading] = useState(false);
  const [searchText, setSearchText] = useState("");
  const [cuisineFilter, setCuisineFilter] = useState("all");
  const [foodFilter, setFoodFilter] = useState("all");
  const [restaurantMenu, setRestaurantMenu] = useState<RestaurantMenu | null>(null);
  const [menuLoading, setMenuLoading] = useState(false);

  const [cart, setCart] = useState<CartData>(EMPTY_CART);
  const [cartOpen, setCartOpen] = useState(false);
  const [budgetDialogOpen, setBudgetDialogOpen] = useState(false);
  const [budgetInput, setBudgetInput] = useState("500");
  const [budgetBusy, setBudgetBusy] = useState(false);
  const [checkoutPreview, setCheckoutPreview] = useState<OrderPreview | null>(null);
  const [checkoutStep, setCheckoutStep] = useState<CheckoutStep>(null);
  const [checkoutBusy, setCheckoutBusy] = useState(false);

  const [orders, setOrders] = useState<OrderRecord[]>([]);
  const [activeOrder, setActiveOrder] = useState<OrderRecord | null>(null);
  const [profileDraft, setProfileDraft] = useState({
    name: "",
    address: "",
    city: "Bengaluru",
    diet: "veg" as UserProfile["diet"],
    allergens: "",
    budget: "500",
  });
  const [profileBusy, setProfileBusy] = useState(false);

  const [genieOpen, setGenieOpen] = useState(false);
  const [sessionId] = useState(() => {
    if (typeof globalThis.crypto !== "undefined" && "randomUUID" in globalThis.crypto) {
      return globalThis.crypto.randomUUID();
    }
    return `twiggy-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  });
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [voiceError, setVoiceError] = useState("");
  const [speakingIndex, setSpeakingIndex] = useState<number | null>(null);

  const trackerAbortRef = useRef<AbortController | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const streamTraceRef = useRef<TraceItem[]>([]);
  const streamReplyRef = useRef("");
  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const {
    listening,
    error: hookVoiceError,
    startListening,
    stopListening,
    speak,
    stopSpeaking,
  } = useVoice((transcript) => {
    setDraft(transcript);
    setGenieOpen(true);
  });

  const cuisineOptions = [
    "Biryani", "Chinese", "Desserts", "Healthy",
    "North Indian", "Seafood", "South Indian", "Street Food",
  ];

  const notify = useCallback((message: string) => {
    setToast(message);
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setToast(""), 3500);
  }, []);

  const handleApiError = useCallback((reason: unknown) => {
    const message = reason instanceof Error ? reason.message : "Something went wrong.";
    setError(message);
    notify(message);
  }, [notify]);

  const refreshCart = useCallback(async (authToken = token) => {
    if (!authToken) return;
    const data = await apiRequest<CartData>("/api/cart", authToken);
    setCart(data);
    return data;
  }, [token]);

  const loadRestaurants = useCallback(async (authToken = token, selectedCity = profile?.city) => {
    if (!authToken || !selectedCity) return;
    setRestaurantsLoading(true);
    try {
      const params = new URLSearchParams({
        city: selectedCity,
        limit: "50",
      });
      if (searchText.trim()) params.set("query", searchText.trim());
      if (cuisineFilter !== "all") params.set("cuisine", cuisineFilter);
      if (foodFilter !== "all") params.set("veg_type", foodFilter);
      const result = await apiRequest<{ count: number; restaurants: Restaurant[] }>(
        `/api/storefront/restaurants?${params.toString()}`,
        authToken,
      );
      setRestaurants(result.restaurants || []);
    } catch (reason) {
      handleApiError(reason);
    } finally {
      setRestaurantsLoading(false);
    }
  }, [token, profile?.city, searchText, cuisineFilter, foodFilter, handleApiError]);

  const loadOrders = useCallback(async (authToken = token) => {
    if (!authToken) return;
    const result = await apiRequest<{ count: number; orders: OrderRecord[] }>(
      "/api/orders?limit=50",
      authToken,
    );
    setOrders(result.orders || []);
  }, [token]);

  const setProfileState = useCallback((user: UserProfile) => {
    setProfile(user);
    setProfileDraft({
      name: user.name || "",
      address: user.address || "",
      city: user.city,
      diet: user.diet,
      allergens: (user.allergens || []).join(", "),
      budget: String(user.budget),
    });
    setAuthCity(user.city);
    setAuthDiet(user.diet);
    setAuthAllergens((user.allergens || []).join(", "));
    setAuthBudget(String(user.budget));
  }, []);

  const finishLogin = useCallback(async (authToken: string, user?: UserProfile) => {
    sessionStorage.setItem("twiggy_token", authToken);
    setToken(authToken);
    const currentUser = user || await apiRequest<UserProfile>("/api/me", authToken);
    setProfileState(currentUser);
    setView("explore");
    setGenieOpen(false);
    setMessages([
      {
        role: "assistant",
        text: `Welcome to Twiggy, ${currentUser.name || "foodie"}! Browse restaurants and dishes, or open Genie whenever you'd like a conversational ordering experience.`,
      },
    ]);
    await Promise.all([
      refreshCart(authToken),
      loadRestaurants(authToken, currentUser.city),
      loadOrders(authToken),
    ]);
  }, [loadOrders, loadRestaurants, refreshCart, setProfileState]);

  useEffect(() => {
    const storedToken = sessionStorage.getItem("twiggy_token");
    if (!storedToken) {
      queueMicrotask(() => setBooting(false));
      return;
    }
    apiRequest<UserProfile>("/api/me", storedToken)
      .then(async (user) => {
        setToken(storedToken);
        setProfileState(user);
        await Promise.all([
          refreshCart(storedToken),
          loadRestaurants(storedToken, user.city),
          loadOrders(storedToken),
        ]);
      })
      .catch(() => {
        sessionStorage.removeItem("twiggy_token");
        setToken("");
        setProfile(null);
      })
      .finally(() => setBooting(false));
    return () => trackerAbortRef.current?.abort();
    // This runs once to restore the current browser session.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, genieOpen]);

  useEffect(() => () => {
    trackerAbortRef.current?.abort();
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
  }, []);

  async function submitAuth(event: FormEvent) {
    event.preventDefault();
    setAuthBusy(true);
    setError("");
    try {
      let endpoint = "/api/eval/token";
      let body: Record<string, unknown>;
      if (authMode === "signup") {
        endpoint = "/api/auth/signup";
        body = {
          name: fullName.trim(),
          email: email.trim().toLowerCase(),
          password,
          address: address.trim(),
          city: authCity,
          diet: authDiet,
          allergens: authAllergens.split(",").map((value) => value.trim()).filter(Boolean),
          budget: Number(authBudget),
        };
      } else if (authMode === "login") {
        endpoint = "/api/auth/login";
        body = { email: email.trim().toLowerCase(), password };
      } else {
        body = {
          diet: authDiet,
          allergens: authAllergens.split(",").map((value) => value.trim()).filter(Boolean),
          city: authCity,
          budget: Number(authBudget),
        };
      }

      const data = await apiRequest<{ token: string; user?: UserProfile }>(
        endpoint,
        undefined,
        jsonBody(body),
      );
      await finishLogin(data.token, data.user);
    } catch (reason) {
      handleApiError(reason);
    } finally {
      setAuthBusy(false);
    }
  }

  function logout() {
    trackerAbortRef.current?.abort();
    sessionStorage.removeItem("twiggy_token");
    stopSpeaking();
    setToken("");
    setProfile(null);
    setCart(EMPTY_CART);
    setOrders([]);
    setActiveOrder(null);
    setMessages([]);
    setView("explore");
    setGenieOpen(false);
    setCartOpen(false);
    setRestaurantMenu(null);
  }

  async function openMenu(restaurant: Restaurant) {
    setMenuLoading(true);
    setRestaurantMenu(null);
    try {
      const menu = await apiRequest<RestaurantMenu>(
        `/api/restaurants/${encodeURIComponent(restaurant.id)}/menu`,
        token,
      );
      setRestaurantMenu(menu);
    } catch (reason) {
      handleApiError(reason);
    } finally {
      setMenuLoading(false);
    }
  }

  async function addDish(dish: Dish) {
    if (!dish.eligible_for_user) return;
    setBusy(true);
    setError("");
    try {
      let updated: CartData;
      try {
        updated = await apiRequest<CartData>("/api/cart/items", token, jsonBody({ dish_id: dish.id, quantity: 1 }));
      } catch (reason) {
        const message = reason instanceof Error ? reason.message : "";
        if (!message.toLowerCase().includes("another restaurant")) throw reason;
        const replace = window.confirm("Your cart contains dishes from another restaurant. Clear it and add this dish?");
        if (!replace) return;
        for (const item of cart.items) {
          await apiRequest(`/api/cart/items/${encodeURIComponent(item.dish_id)}`, token, { method: "DELETE" });
        }
        updated = await apiRequest<CartData>("/api/cart/items", token, jsonBody({ dish_id: dish.id, quantity: 1 }));
      }
      setCart(updated);
      setRestaurantMenu(null);
      notify(`${dish.name} added to your cart`);
      if (updated.budget_exceeded) {
        setBudgetInput(String(Math.ceil(updated.total)));
        setBudgetDialogOpen(true);
      }
    } catch (reason) {
      handleApiError(reason);
    } finally {
      setBusy(false);
    }
  }

  async function changeQuantity(dishId: string, quantity: number) {
    try {
      const updated = await apiRequest<CartData>(
        `/api/cart/items/${encodeURIComponent(dishId)}`,
        token,
        { method: "PATCH", body: JSON.stringify({ quantity }) },
      );
      setCart(updated);
      if (updated.budget_exceeded) {
        setBudgetInput(String(Math.ceil(updated.total)));
        setBudgetDialogOpen(true);
      }
    } catch (reason) {
      handleApiError(reason);
    }
  }

  async function removeDish(dishId: string) {
    try {
      const updated = await apiRequest<CartData>(
        `/api/cart/items/${encodeURIComponent(dishId)}`,
        token,
        { method: "DELETE" },
      );
      setCart(updated);
    } catch (reason) {
      handleApiError(reason);
    }
  }

  async function approveBudgetIncrease() {
    const proposed = Number(budgetInput);
    if (!Number.isFinite(proposed) || proposed < cart.total) {
      setError(`Enter a budget of at least ${currency(cart.total)}.`);
      return;
    }
    setBudgetBusy(true);
    setError("");
    try {
      const request = await apiRequest<{ budget_confirmation_id: string }>(
        "/api/cart/budget/request",
        token,
        jsonBody({ requested_limit: proposed }),
      );
      const updated = await apiRequest<CartData>(
        "/api/cart/budget/approve",
        token,
        jsonBody({ confirmation_id: request.budget_confirmation_id }),
      );
      setCart(updated);
      setBudgetDialogOpen(false);
      notify(`Your cart budget is now ${currency(proposed)}.`);
    } catch (reason) {
      handleApiError(reason);
    } finally {
      setBudgetBusy(false);
    }
  }

  async function beginCheckout() {
    if (!cart.items.length) return;
    if (cart.budget_exceeded) {
      setBudgetInput(String(Math.ceil(cart.total)));
      setBudgetDialogOpen(true);
      return;
    }
    setCheckoutBusy(true);
    setError("");
    try {
      const preview = await apiRequest<OrderPreview>("/api/orders/preview", token, { method: "POST" });
      setCheckoutPreview(preview);
      setCheckoutStep("preview");
    } catch (reason) {
      handleApiError(reason);
    } finally {
      setCheckoutBusy(false);
    }
  }

  async function completePlacement() {
    if (!checkoutPreview) return;
    setCheckoutBusy(true);
    try {
      const placed = await apiRequest<OrderRecord>(
        "/api/orders/place",
        token,
        jsonBody({ confirmation_id: checkoutPreview.confirmation_id }),
      );
      setCheckoutStep(null);
      setCheckoutPreview(null);
      setCart(EMPTY_CART);
      setActiveOrder(placed);
      setCartOpen(false);
      setView("orders");
      notify("Your order has been placed successfully!");
      await Promise.all([refreshCart(), loadOrders()]);
      startOrderTracking(placed.order_id);
    } catch (reason) {
      handleApiError(reason);
      setCheckoutStep(null);
      setCheckoutPreview(null);
    } finally {
      setCheckoutBusy(false);
    }
  }

  async function confirmCheckout() {
    if (!checkoutPreview) return;
    if (checkoutPreview.requires_additional_confirmation) {
      setCheckoutStep("high-value");
      return;
    }
    await completePlacement();
  }

  async function confirmHighValueCheckout() {
    if (!checkoutPreview) return;
    setCheckoutBusy(true);
    try {
      await apiRequest(
        "/api/orders/high-value/approve",
        token,
        jsonBody({ confirmation_id: checkoutPreview.confirmation_id }),
      );
      await completePlacement();
    } catch (reason) {
      handleApiError(reason);
      setCheckoutBusy(false);
    }
  }

  function startOrderTracking(orderId: string) {
    if (!token) return;
    trackerAbortRef.current?.abort();
    const controller = new AbortController();
    trackerAbortRef.current = controller;
    watchOrder(orderId, token, (update) => {
      setActiveOrder(update);
      setOrders((previous) => previous.map((order) => order.order_id === update.order_id ? { ...order, ...update } : order));
    }, controller.signal).catch((reason) => {
      if (reason instanceof Error && reason.name !== "AbortError") {
        console.warn("Order tracking stopped:", reason.message);
      }
    });
  }

  async function trackExistingOrder(order: OrderRecord) {
    setActiveOrder(order);
    setView("orders");
    startOrderTracking(order.order_id);
  }

  async function cancelOrder(orderId: string) {
    if (!window.confirm("Cancel this order? This is only possible before preparation begins.")) return;
    try {
      await apiRequest(`/api/orders/${encodeURIComponent(orderId)}/cancel`, token, { method: "POST" });
      await loadOrders();
      notify("Order cancelled.");
    } catch (reason) {
      handleApiError(reason);
    }
  }

  async function reorder(orderId: string) {
    try {
      const updated = await apiRequest<CartData>(
        `/api/orders/${encodeURIComponent(orderId)}/reorder`,
        token,
        { method: "POST" },
      );
      setCart(updated);
      setView("explore");
      setCartOpen(true);
      if (updated.budget_exceeded) {
        setBudgetInput(String(Math.ceil(updated.total)));
        setBudgetDialogOpen(true);
      } else {
        notify("Previous items added to your cart. Review before checkout.");
      }
    } catch (reason) {
      handleApiError(reason);
    }
  }

  async function saveProfile(event: FormEvent) {
    event.preventDefault();
    setProfileBusy(true);
    try {
      const updated = await apiRequest<UserProfile>("/api/me", token, {
        method: "PATCH",
        body: JSON.stringify({
          name: profileDraft.name.trim(),
          address: profileDraft.address.trim(),
          city: profileDraft.city,
          diet: profileDraft.diet,
          allergens: profileDraft.allergens.split(",").map((value) => value.trim()).filter(Boolean),
          budget: Number(profileDraft.budget),
        }),
      });
      setProfileState(updated);
      await loadRestaurants(token, updated.city);
      notify("Profile updated successfully.");
    } catch (reason) {
      handleApiError(reason);
    } finally {
      setProfileBusy(false);
    }
  }

  async function sendGenieMessage(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || !token || !sessionId || busy) return;
    setDraft("");
    setError("");
    setBusy(true);
    setMessages((previous) => [
      ...previous,
      { role: "user", text },
      { role: "assistant", text: "", trace: [] },
    ]);

    try {
      const response = await fetch(`${API_BASE}/api/chat/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ session_id: sessionId, message: text }),
      });
      if (!response.ok || !response.body) {
        const failure = await response.json().catch(() => ({}));
        throw new Error(failure.detail || "Genie could not process this message.");
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      streamTraceRef.current = [];
      streamReplyRef.current = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const blocks = buffer.split(/\r?\n\r?\n/);
        buffer = blocks.pop() ?? "";

        for (const block of blocks) {
          const lines = block.split(/\r?\n/);
          const eventName = lines.find((line) => line.startsWith("event:"));
          const dataLine = lines.find((line) => line.startsWith("data:"));
          if (!dataLine) continue;
          const eventType = eventName?.slice(6).trim() || "message";
          const payload = JSON.parse(dataLine.slice(5).trim());

          if (eventType === "token" && payload.text) {
            streamReplyRef.current += payload.text;
            setMessages((previous) => {
              const next = [...previous];
              const last = next[next.length - 1];
              if (last?.role === "assistant") next[next.length - 1] = { ...last, text: last.text + payload.text };
              return next;
            });
          } else if (eventType === "tool_call") {
            streamTraceRef.current = [...streamTraceRef.current, payload as TraceItem];
            setMessages((previous) => {
              const next = [...previous];
              const last = next[next.length - 1];
              if (last?.role === "assistant") next[next.length - 1] = { ...last, trace: streamTraceRef.current };
              return next;
            });
          } else if (eventType === "done") {
            const finalTrace = (payload.tool_trace || streamTraceRef.current) as TraceItem[];
            const finalReply = payload.reply || streamReplyRef.current || "";
            streamReplyRef.current = finalReply;
            setMessages((previous) => {
              const next = [...previous];
              const last = next[next.length - 1];
              if (last?.role === "assistant") {
                next[next.length - 1] = {
                  ...last,
                  text: last.text || finalReply,
                  trace: finalTrace,
                };
              }
              return next;
            });
            await refreshCart();
            const placed = [...finalTrace].reverse().find((item) => {
              const result = item.result as { ok?: boolean; data?: { order_id?: string; status?: string; restaurant?: string; total?: number; delivery_eta_minutes?: number } } | undefined;
              return item.tool === "place_order" && result?.ok && result.data?.order_id;
            });
            const placedData = placed?.result as { data?: OrderRecord } | undefined;
            if (placedData?.data?.order_id) {
              setActiveOrder(placedData.data);
              await loadOrders();
              startOrderTracking(placedData.data.order_id);
            }
          } else if (eventType === "error") {
            throw new Error(payload.detail || payload.message || "Genie stream failed.");
          }
        }
      }
      if (streamReplyRef.current) speak(streamReplyRef.current, "en-IN");
    } catch (reason) {
      handleApiError(reason);
      setMessages((previous) => {
        const next = [...previous];
        const last = next[next.length - 1];
        if (last?.role === "assistant" && !last.text) {
          next[next.length - 1] = { ...last, text: "I couldn't complete that request. Please try again." };
        }
        return next;
      });
    } finally {
      setBusy(false);
    }
  }

  async function runSearch(event: FormEvent) {
    event.preventDefault();
    await loadRestaurants();
  }

  if (booting) {
    return <main className="boot-screen"><div className="brand-mark">TG</div><p>Preparing your table…</p></main>;
  }

  if (!token || !profile) {
    return (
      <main className="landing-page">
        <div className="landing-cover">
          <header className="landing-nav">
            <a className="brand-lockup" href="#top" aria-label="Twiggy Genie home">
              <span className="brand-mark">TG</span>
              <span><strong>Twiggy Genie</strong><small>Good food. Great mood.</small></span>
            </a>
            <div className="landing-nav-note"><span className="live-dot" /> AI-powered ordering, made easy</div>
          </header>
          <section className="landing-content" id="top">
            <div className="landing-copy">
              <span className="eyebrow">YOUR FOOD, YOUR WAY</span>
              <h1>Cravings called.<br /><em>Genie’s got it.</em></h1>
              <p>Discover local favourites, browse menus and get your next meal sorted — by a tap or a conversation.</p>
              <div className="landing-perks">
                <span>✦ 120 restaurants</span><span>✦ 3,000+ dishes</span><span>✦ AI ordering with Genie</span>
              </div>
              <div className="landing-sticker">A little magic<br />in every meal ✨</div>
            </div>

            <section className="auth-card">
              <div className="auth-card-heading">
                <span className="eyebrow">WELCOME TO TWIGGY</span>
                <h2>{authMode === "login" ? "Good to see you again" : authMode === "signup" ? "Create your account" : "Let’s get you started"}</h2>
                <p>{authMode === "login" ? "Sign in to pick up where you left off." : authMode === "signup" ? "A few details and your favourites are one tap away." : "Try Twiggy with a demo profile, no sign-up needed."}</p>
              </div>
              <div className="auth-switch" role="tablist" aria-label="Authentication options">
                <button type="button" className={authMode === "demo" ? "active" : ""} onClick={() => setAuthMode("demo")}>Demo</button>
                <button type="button" className={authMode === "login" ? "active" : ""} onClick={() => setAuthMode("login")}>Log in</button>
                <button type="button" className={authMode === "signup" ? "active" : ""} onClick={() => setAuthMode("signup")}>Sign up</button>
              </div>
              <form className="auth-form" onSubmit={submitAuth}>
                {authMode === "signup" && <>
                  <label>Full name<input value={fullName} onChange={(event) => setFullName(event.target.value)} placeholder="Your name" autoComplete="name" required /></label>
                  <label>Delivery address<input value={address} onChange={(event) => setAddress(event.target.value)} placeholder="House, street, area" autoComplete="street-address" minLength={4} required /></label>
                </>}
                {authMode !== "demo" && <>
                  <label>Email address<input value={email} onChange={(event) => setEmail(event.target.value)} type="email" placeholder="you@example.com" autoComplete="email" required /></label>
                  <label>Password<input value={password} onChange={(event) => setPassword(event.target.value)} type="password" placeholder="At least 8 characters" autoComplete={authMode === "signup" ? "new-password" : "current-password"} minLength={authMode === "signup" ? 8 : 1} required /></label>
                </>}
                {authMode !== "login" && <div className="auth-two-col">
                  <label>City<select value={authCity} onChange={(event) => setAuthCity(event.target.value)}>{CITIES.map((city) => <option key={city}>{city}</option>)}</select></label>
                  <label>Food preference<select value={authDiet} onChange={(event) => setAuthDiet(event.target.value as UserProfile["diet"])}>{DIETS.map((diet) => <option key={diet} value={diet}>{diet === "nonveg" ? "Non-vegetarian" : diet[0].toUpperCase() + diet.slice(1)}</option>)}</select></label>
                  <label>Allergens<input value={authAllergens} onChange={(event) => setAuthAllergens(event.target.value)} placeholder="peanut, dairy" /></label>
                  <label>Default budget<input type="number" min="1" value={authBudget} onChange={(event) => setAuthBudget(event.target.value)} required /></label>
                </div>}
                {error && <p className="form-error">{error}</p>}
                <button className="primary-button auth-submit" type="submit" disabled={authBusy}>
                  {authBusy ? "Please wait…" : authMode === "login" ? "Log in to Twiggy →" : authMode === "signup" ? "Create my account →" : "Explore with demo profile →"}
                </button>
              </form>
              <p className="auth-footnote">Your dietary preferences and allergens are checked before food can be added to your order.</p>
            </section>
          </section>
          <div className="cover-bottom"><span>Made for every craving.</span><span>Powered by AI + MCP</span></div>
        </div>
      </main>
    );
  }

  return (
    <main className="app-shell">
      <header className="app-header">
        <button className="brand-lockup app-brand" onClick={() => setView("explore")}>
          <span className="brand-mark">TG</span>
          <span><strong>Twiggy Genie</strong><small>Good food. Great mood.</small></span>
        </button>
        <div className="header-location"><span>⌖</span><div><small>DELIVERING TO</small><strong>{profile.city}</strong></div></div>
        <nav className="main-nav" aria-label="Main navigation">
          <button className={view === "explore" ? "selected" : ""} onClick={() => setView("explore")}>Explore</button>
          <button className={view === "orders" ? "selected" : ""} onClick={() => { setView("orders"); loadOrders(); }}>My orders</button>
          <button className={view === "profile" ? "selected" : ""} onClick={() => setView("profile")}>Profile</button>
        </nav>
        <div className="header-actions">
          <button className="genie-header-button" onClick={() => setGenieOpen(true)}>✦ <span>Ask Genie</span></button>
          <button className="cart-header-button" onClick={() => setCartOpen(true)} aria-label="Open cart">🛒<span>Cart</span><b>{cart.items.reduce((sum, item) => sum + item.quantity, 0)}</b></button>
          <button className="avatar-button" onClick={() => setView("profile")} aria-label="Open profile">{profile.name.slice(0, 1).toUpperCase()}</button>
        </div>
      </header>

      {view === "explore" && (
        <>
          <section className="store-hero">
            <div className="store-hero-copy">
              <span className="eyebrow">A GOOD DAY STARTS WITH GOOD FOOD</span>
              <h1>What are you<br /><em>craving today?</em></h1>
              <p>Discover the flavours around you. Your next favourite meal is just a few taps away.</p>
              <button className="hero-cta" onClick={() => document.getElementById("restaurant-search")?.focus()}>Explore restaurants <span>→</span></button>
            </div>
            <div className="hero-badge"><strong>120+</strong><span>restaurants<br />to explore</span></div>
          </section>

          <section className="explore-toolbar">
            <div><span className="eyebrow">DISCOVER YOUR NEXT MEAL</span><h2>Restaurants near you</h2><p>Showing profile-safe menus around {profile.city}.</p></div>
            <form className="catalogue-filters" onSubmit={runSearch}>
              <div className="search-box"><span>⌕</span><input id="restaurant-search" value={searchText} onChange={(event) => setSearchText(event.target.value)} placeholder="Search restaurants" /></div>
              <select value={cuisineFilter} onChange={(event) => setCuisineFilter(event.target.value)} aria-label="Filter cuisine"><option value="all">All cuisines</option>{cuisineOptions.map((cuisine) => <option key={cuisine}>{cuisine}</option>)}</select>
              <select value={foodFilter} onChange={(event) => setFoodFilter(event.target.value)} aria-label="Filter food type"><option value="all">All suitable food</option><option value="veg">Vegetarian</option><option value="egg">Contains egg</option><option value="nonveg">Non-vegetarian</option></select>
              <button type="submit" className="filter-button">Search</button>
            </form>
          </section>

          <section className="restaurant-grid-section">
            {restaurantsLoading ? <div className="loading-state">Finding good food around you…</div> : restaurants.length === 0 ? (
              <div className="empty-state"><span>🍽️</span><h3>No restaurants found</h3><p>Try a different search or select another cuisine.</p><button className="secondary-button" onClick={() => { setSearchText(""); setCuisineFilter("all"); setFoodFilter("all"); loadRestaurants(); }}>Clear filters</button></div>
            ) : (
              <div className="restaurant-grid">
                {restaurants.map((restaurant, index) => (
                  <button className={`restaurant-card ${!restaurant.is_open ? "is-closed" : ""}`} key={restaurant.id} onClick={() => openMenu(restaurant)}>
                    <div className={`restaurant-art art-${index % 6}`}><span className="restaurant-art-emoji">{cuisineEmoji(restaurant.cuisine)}</span><span className="restaurant-art-tag">{restaurant.cuisine}</span>{!restaurant.is_open && <span className="closed-ribbon">Currently closed</span>}</div>
                    <div className="restaurant-card-body">
                      <div className="restaurant-title-row"><h3>{restaurant.name}</h3><span className="rating-pill">★ {restaurant.rating.toFixed(1)}</span></div>
                      <p>{restaurant.cuisine} · {restaurant.city}</p>
                      <div className="restaurant-meta"><span>◷ {restaurant.delivery_eta_minutes} min</span><span>⌖ {restaurant.distance_km.toFixed(1)} km</span><span>{restaurant.matching_dish_count}/{restaurant.total_dish_count ?? restaurant.matching_dish_count} suitable</span></div>
                      {restaurant.sample_dishes?.length > 0 && <div className="sample-dishes">{restaurant.matching_dish_count > 0 ? "Popular: " : "Menu includes: "}{restaurant.sample_dishes.slice(0, 2).map((dish) => dish.name).join(" · ")}</div>}{restaurant.matching_dish_count === 0 && <div className="no-match-note">No dishes match your saved food preferences</div>}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </section>
        </>
      )}

      {view === "orders" && (
        <section className="content-page">
          <div className="page-heading"><span className="eyebrow">YOUR TWIGGY ACTIVITY</span><h1>My orders</h1><p>Track current deliveries or bring back a previous favourite.</p></div>
          {orders.length === 0 ? <div className="empty-state"><span>🧾</span><h3>No orders yet</h3><p>Your orders will appear here after you place one.</p><button className="primary-button" onClick={() => setView("explore")}>Explore restaurants</button></div> : <div className="orders-list">
            {orders.map((order) => (
              <article className="order-card" key={order.order_id}>
                <div className="order-card-top"><div><span className="eyebrow">{order.created_at ? new Date(order.created_at).toLocaleString() : "YOUR ORDER"}</span><h3>{order.restaurant || "Twiggy restaurant"}</h3><small>Order #{order.order_id.slice(0, 8)}</small></div><span className={`order-status status-${order.status.toLowerCase()}`}>{order.status.replaceAll("_", " ")}</span></div>
                <div className="order-items-summary">{(order.items || []).map((item) => `${item.name} × ${item.quantity}`).join(" · ")}</div>
                <div className="order-card-bottom"><strong>{currency(order.total)}</strong><span>Estimated {order.delivery_eta_minutes} min</span><div className="order-actions">{!["DELIVERED", "CANCELLED"].includes(order.status) && <button className="secondary-button" onClick={() => trackExistingOrder(order)}>Track live</button>}<button className="secondary-button" onClick={() => reorder(order.order_id)}>Reorder</button>{["PLACED", "ACCEPTED"].includes(order.status) && <button className="text-button danger-text" onClick={() => cancelOrder(order.order_id)}>Cancel</button>}</div></div>
                {activeOrder?.order_id === order.order_id && <div className="tracking-inline"><div className="tracking-line"><span className={order.status === "PLACED" ? "current" : "done"}>1</span><i /><span className={["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"].includes(activeOrder.status) ? "done" : ""}>2</span><i /><span className={["PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"].includes(activeOrder.status) ? "done" : ""}>3</span><i /><span className={["OUT_FOR_DELIVERY", "DELIVERED"].includes(activeOrder.status) ? "done" : ""}>4</span><i /><span className={activeOrder.status === "DELIVERED" ? "done" : ""}>5</span></div><p>Live status: <strong>{activeOrder.status.replaceAll("_", " ")}</strong></p></div>}
              </article>
            ))}
          </div>}
        </section>
      )}

      {view === "profile" && (
        <section className="content-page profile-page">
          <div className="page-heading"><span className="eyebrow">YOUR ACCOUNT</span><h1>Profile & preferences</h1><p>Keep your delivery details and food preferences up to date.</p></div>
          <div className="profile-layout">
            <form className="profile-card" onSubmit={saveProfile}>
              <div className="profile-avatar">{profile.name.slice(0, 1).toUpperCase()}</div>
              <h2>{profile.name}</h2><p>{profile.email || "Demo profile"}</p>
              <div className="profile-form-grid">
                <label>Full name<input value={profileDraft.name} onChange={(event) => setProfileDraft({ ...profileDraft, name: event.target.value })} required /></label>
                <label>Delivery address<input value={profileDraft.address} onChange={(event) => setProfileDraft({ ...profileDraft, address: event.target.value })} minLength={4} required /></label>
                <label>City<select value={profileDraft.city} onChange={(event) => setProfileDraft({ ...profileDraft, city: event.target.value })}>{CITIES.map((city) => <option key={city}>{city}</option>)}</select></label>
                <label>Diet preference<select value={profileDraft.diet} onChange={(event) => setProfileDraft({ ...profileDraft, diet: event.target.value as UserProfile["diet"] })}>{DIETS.map((diet) => <option key={diet} value={diet}>{diet}</option>)}</select></label>
                <label>Allergens<input value={profileDraft.allergens} onChange={(event) => setProfileDraft({ ...profileDraft, allergens: event.target.value })} placeholder="peanut, dairy" /></label>
                <label>Default budget (₹)<input type="number" min="1" value={profileDraft.budget} onChange={(event) => setProfileDraft({ ...profileDraft, budget: event.target.value })} required /></label>
              </div>
              <div className="profile-actions"><button className="primary-button" type="submit" disabled={profileBusy}>{profileBusy ? "Saving…" : "Save changes"}</button><button className="text-button danger-text" type="button" onClick={logout}>Log out</button></div>
            </form>
            <aside className="profile-side-card"><span className="eyebrow">YOUR FOOD PROFILE</span><h3>Preferences that travel with you.</h3><p>Genie and the storefront use these preferences when finding dishes. Allergy and diet rules are checked again by the backend before an item can be ordered.</p><div className="preference-pills"><span>{profile.diet}</span>{profile.allergens.map((allergen) => <span key={allergen}>No {allergen}</span>)}</div><div className="preference-stat"><small>Default budget</small><strong>{currency(profile.budget)}</strong></div><button className="secondary-button full-button" onClick={() => { setView("orders"); loadOrders(); }}>View order history →</button></aside>
          </div>
        </section>
      )}

      <footer className="app-footer">Twiggy Genie · Food ordering powered by AI + MCP · Prototype uses a simulated menu and delivery flow.</footer>

      {cartOpen && <div className="overlay" onMouseDown={(event) => { if (event.target === event.currentTarget) setCartOpen(false); }}><aside className="cart-drawer">
        <div className="drawer-heading"><div><span className="eyebrow">YOUR SELECTION</span><h2>Your cart</h2><p>{cart.restaurant?.name || "Choose a restaurant to get started"}</p></div><button className="icon-button" onClick={() => setCartOpen(false)} aria-label="Close cart">×</button></div>
        {cart.items.length === 0 ? <div className="empty-state drawer-empty"><span>🛍️</span><h3>Your cart is waiting</h3><p>Explore restaurants and add something delicious.</p><button className="primary-button" onClick={() => { setCartOpen(false); setView("explore"); }}>Browse food</button></div> : <>
          <div className="drawer-items">{cart.items.map((item) => <div className="drawer-item" key={item.dish_id}><div className="mini-food-thumb">{dishEmoji(item.name)}</div><div className="drawer-item-info"><strong>{item.name}</strong><small>{currency(item.unit_price)} each</small><div className="quantity-control"><button onClick={() => changeQuantity(item.dish_id, Math.max(0, item.quantity - 1))}>−</button><span>{item.quantity}</span><button onClick={() => changeQuantity(item.dish_id, Math.min(50, item.quantity + 1))}>+</button></div><button className="remove-item-button" onClick={() => removeDish(item.dish_id)}>Remove</button></div><strong>{currency(item.line_total)}</strong></div>)}</div>
          <div className="drawer-summary"><div><span>Item total</span><strong>{currency(cart.total)}</strong></div><div><span>Delivery & taxes</span><span>Calculated in prototype</span></div><div className="grand-total"><span>Grand total</span><strong>{currency(cart.total)}</strong></div>
            {cart.budget_exceeded && <div className="budget-warning">Your cart is {currency(cart.over_budget_by)} above your approved budget of {currency(cart.max_total_limit || profile.budget)}. Increase the budget or reduce your items.</div>}
            <button className="primary-button full-button" onClick={beginCheckout} disabled={checkoutBusy}>{checkoutBusy ? "Preparing preview…" : "Review & checkout →"}</button>
            <p className="tiny-note">Your order is placed only after you review the preview and confirm.</p>
          </div>
        </>}
      </aside></div>}

      {(restaurantMenu || menuLoading) && <div className="overlay menu-overlay" onMouseDown={(event) => { if (event.target === event.currentTarget) setRestaurantMenu(null); }}><section className="menu-modal">
        {menuLoading ? <div className="loading-state">Loading menu…</div> : restaurantMenu && <>
          <div className="menu-modal-heading"><div><span className="eyebrow">RESTAURANT MENU</span><h2>{restaurantMenu.restaurant.name}</h2><p>{restaurantMenu.restaurant.cuisine} · ★ {restaurantMenu.restaurant.rating.toFixed(1)} · {restaurantMenu.restaurant.city}</p></div><button className="icon-button" onClick={() => setRestaurantMenu(null)}>×</button></div>
          {!restaurantMenu.ordering_allowed && <div className="closed-notice">This restaurant is currently closed. You can browse the menu, but ordering is unavailable.</div>}
          <div className="menu-dish-list">{restaurantMenu.dishes.map((dish) => <article className="menu-dish-card" key={dish.id}><div className={`dish-art ${dish.veg_type}`}>{dishEmoji(dish.name)}</div><div className="dish-content"><div className="dish-name-row"><h3>{dish.name}</h3><strong>{currency(dish.price)}</strong></div><div className="dish-badges"><span className={`food-dot ${dish.veg_type}`} />{foodTypeLabel(dish.veg_type)}{dish.jain_friendly && <span>· Jain friendly</span>}<span>· 🌶 {dish.spice_level}/5</span><span>· ★ {dish.rating.toFixed(1)}</span></div><p>{dish.allergens.length ? `Contains: ${dish.allergens.join(", ")}` : "No allergens listed in the menu data"} · Prep {dish.prep_minutes} min</p>{!dish.eligible_for_user && <p className="ineligible-text">{dish.ineligibility_reason || "Not suitable for your profile"}</p>}</div><button className="add-button" disabled={!dish.eligible_for_user || !restaurantMenu.ordering_allowed || busy} onClick={() => addDish(dish)}>Add +</button></article>)}</div>
        </>}
      </section></div>}

      {budgetDialogOpen && <div className="modal-backdrop"><section className="confirm-modal"><div className="modal-icon amber-icon">₹</div><span className="eyebrow">BUDGET CONFIRMATION</span><h2>Your cart is over budget</h2><p>Your cart total is <strong>{currency(cart.total)}</strong>, which exceeds your current budget by <strong>{currency(cart.over_budget_by)}</strong>. Would you like to increase your budget?</p><label>New approved budget (₹)<input type="number" min={Math.ceil(cart.total)} value={budgetInput} onChange={(event) => setBudgetInput(event.target.value)} /></label><div className="modal-actions"><button className="secondary-button" onClick={() => setBudgetDialogOpen(false)}>Not now</button><button className="primary-button" onClick={approveBudgetIncrease} disabled={budgetBusy}>{budgetBusy ? "Approving…" : "Yes, increase budget"}</button></div><small>Your cart stays unchanged if you decline. You can reduce quantities instead.</small></section></div>}

      {checkoutStep && checkoutPreview && <div className="modal-backdrop"><section className="confirm-modal checkout-modal"><div className="modal-icon green-icon">✓</div><span className="eyebrow">{checkoutStep === "high-value" ? "ADDITIONAL CONFIRMATION" : "FINAL ORDER REVIEW"}</span><h2>{checkoutStep === "high-value" ? "Confirm this high-value order" : "Ready to place your order?"}</h2><p>{checkoutStep === "high-value" ? "This order is above ₹2,000. Please confirm once more before we place it." : `Please review your order from ${checkoutPreview.restaurant.name}.`}</p><div className="preview-items">{checkoutPreview.items.map((item) => <div key={item.dish_id}><span>{item.name} × {item.quantity}</span><strong>{currency(item.line_total)}</strong></div>)}<div><span>Delivery estimate</span><strong>{checkoutPreview.delivery_eta_minutes} min</strong></div><div className="preview-total"><span>Total payable</span><strong>{currency(checkoutPreview.total)}</strong></div></div><div className="modal-actions"><button className="secondary-button" onClick={() => { setCheckoutStep(null); setCheckoutPreview(null); }}>Go back</button><button className="primary-button" onClick={checkoutStep === "high-value" ? confirmHighValueCheckout : confirmCheckout} disabled={checkoutBusy}>{checkoutBusy ? "Placing…" : checkoutStep === "high-value" ? "Confirm again & place order" : "Confirm order"}</button></div><small>Confirmation ID expires in {checkoutPreview.expires_in_seconds} seconds. No real payment is collected.</small></section></div>}

      {genieOpen && <>
        <button className="genie-scrim" aria-label="Close Genie" onClick={() => setGenieOpen(false)} />
        <aside className="genie-drawer">
          <div className="genie-heading"><div className="genie-avatar">✦</div><div><h2>Chat with Genie</h2><p>Your AI food companion · MCP connected</p></div><button className="icon-button" onClick={() => setGenieOpen(false)}>×</button></div>
          <div className="genie-messages">{messages.map((message, index) => <article className={`genie-message ${message.role}`} key={`${index}-${message.role}`}><span className="message-author">{message.role === "user" ? "YOU" : "GENIE"}</span><div className="genie-bubble">{message.text || (busy ? "Genie is checking Twiggy…" : "")}</div>{message.role === "assistant" && message.text && <button className="listen-button" onClick={() => { if (speakingIndex === index) { stopSpeaking(); setSpeakingIndex(null); } else { setSpeakingIndex(index); speak(message.text, "en-IN", () => setSpeakingIndex(null)); } }}>{speakingIndex === index ? "Stop audio" : "Listen ↗"}</button>}{message.trace && message.trace.length > 0 && <div className="tool-trace"><strong>Tool activity</strong>{message.trace.map((item, traceIndex) => <details key={traceIndex}><summary>⚙ {item.tool}</summary><pre>{JSON.stringify({ arguments: item.arguments, result: item.result }, null, 2)}</pre></details>)}</div>}</article>)}<div ref={messagesEndRef} /></div>
          <form className="genie-composer" onSubmit={sendGenieMessage}><div className="genie-input-wrap"><input value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Ask Genie to find or order food…" disabled={busy} /><button type="button" className={listening ? "mic-button recording" : "mic-button"} onClick={() => { if (listening) { stopListening(); } else { setVoiceError(""); startListening("en-IN"); } }} title="Speak in English">🎙</button><button type="button" className="mic-button" onClick={() => { setVoiceError(""); startListening("hi-IN"); }} title="Speak in Hindi">हि</button></div><button className="send-button" type="submit" disabled={busy || !draft.trim()}>Send ↑</button>{(voiceError || hookVoiceError) && <small className="voice-error">{voiceError || hookVoiceError}</small>}</form>
        </aside>
      </>}

      {!genieOpen && <button className="floating-genie" onClick={() => setGenieOpen(true)}><span>✦</span><b>Ask Genie</b><small>Need a food idea?</small></button>}
      {toast && <div className="toast-message">{toast}</div>}
      {error && token && <div className="global-error" role="alert">{error}<button onClick={() => setError("")}>×</button></div>}
    </main>
  );
}
