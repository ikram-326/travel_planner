import time
import re
import json
import math
import random
from datetime import date, time, timedelta
from urllib.parse import quote_plus

import pandas as pd
import requests
import streamlit as st
from google import genai
from google.genai import types

MODEL = "gemini-3.5-flash-lite"

WEATHER_CODES = {
    0: ("Clear", "☀️"), 1: ("Mostly clear", "🌤️"), 2: ("Partly cloudy", "⛅"), 3: ("Cloudy", "☁️"),
    45: ("Fog", "🌫️"), 48: ("Fog", "🌫️"),
    51: ("Light drizzle", "🌦️"), 53: ("Drizzle", "🌦️"), 55: ("Heavy drizzle", "🌧️"),
    61: ("Light rain", "🌦️"), 63: ("Rain", "🌧️"), 65: ("Heavy rain", "🌧️"),
    71: ("Light snow", "🌨️"), 73: ("Snow", "❄️"), 75: ("Heavy snow", "❄️"),
    80: ("Rain showers", "🌦️"), 81: ("Rain showers", "🌧️"), 82: ("Violent showers", "⛈️"),
    95: ("Thunderstorm", "⛈️"), 96: ("Thunderstorm", "⛈️"), 99: ("Thunderstorm", "⛈️"),
}

OWN_TYPES = ["Hotel (per night)", "Restaurant (per person)", "Activity (per person)", "Other (total)"]

SCHEMA_OPTIONS = """Return ONLY valid JSON with this shape:
{"flight_options": [{"airline": "", "stops": 0, "duration": "", "price_per_person_round_trip": 0, "note": ""}],
 "transfer_options": [{"mode": "", "price_total_both_ways": 0, "duration": "", "details": ""}],
 "estimates": {"food_per_person_per_day": 0, "local_transport_per_person_per_day": 0},
 "hotels": [{"name": "", "area": "", "price_per_night_per_room": 0, "why": ""}],
 "restaurants": [{"name": "", "cuisine": "", "avg_price_per_person": 0, "why": ""}],
 "activities": [{"name": "", "price_per_person": 0, "indoor": false, "duration_hours": 2, "why": ""}]}
Give 3 flight options (airlines that really fly this route if you know them), 3 transfer options
from the airport to the hotel area (taxi, public transport, shuttle...), 3 hotels at different price
levels, 5 restaurants and 8 activities. All prices are estimates in the trip currency.
Use only real, well-known places. Fit the budget, the number of people and the interests."""

SCHEMA_PLAN = """Return ONLY valid JSON with this shape:
{"days": [{"date": "YYYY-MM-DD", "weather_note": "", "morning": "", "afternoon": "", "evening": "", "tip": ""}]}
Rules: one entry per day of the trip. Use ONLY the chosen hotel, restaurants and activities.
Put outdoor activities on the days with the lowest rain chance and indoor ones on rainy days.
On the first day, start after the arrival time. On the last day, finish before the departure time.
Keep each text short (one or two sentences)."""

CSS = """<style>
.stApp, [data-testid="stAppViewContainer"] {
  background-color: #eaf4ff !important;
  background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='180' height='180'><text x='15' y='55' font-size='34' opacity='0.14'>✈️</text><text x='100' y='80' font-size='30' opacity='0.14'>🌍</text><text x='40' y='150' font-size='30' opacity='0.14'>🧳</text><text x='125' y='160' font-size='28' opacity='0.14'>🏝️</text></svg>"), linear-gradient(160deg, #dff0ff 0%, #fff1e0 100%) !important;
}
[data-testid="stHeader"] { background: transparent !important; }
h2, h3 { color: #12355b; }
.hero { border-radius: 20px; padding: 48px 32px; margin-bottom: 18px; color: white; }
.hero h1 { color: white; margin: 0; font-size: 2.4rem; }
.hero p { margin: 6px 0 0 0; font-size: 1.1rem; opacity: 0.95; }
.daycard { background: white; border-radius: 14px; padding: 10px; text-align: center;
  box-shadow: 0 2px 8px rgba(0,0,0,0.08); margin-bottom: 10px; font-size: 0.9rem; }
.daycard .emoji { font-size: 2rem; }
[data-testid="stFormSubmitButton"] button, .stButton button {
  border-radius: 999px; border: none; font-weight: 700; color: white;
  background: linear-gradient(90deg, #ff7e5f, #feb47b); }
[data-testid="stFormSubmitButton"] button:hover, .stButton button:hover { color: white; opacity: 0.9; }
.flake { position: fixed; top: -30px; color: #8fc1ff; animation: fall linear infinite;
  z-index: 5; pointer-events: none; text-shadow: 0 0 4px #ffffff; }
.drop { position: fixed; top: -30px; width: 2px; height: 18px; background: rgba(60,110,200,0.55);
  animation: fall linear infinite; z-index: 5; pointer-events: none; }
@keyframes fall { to { transform: translateY(110vh); } }
.sun { position: fixed; top: -70px; right: -70px; width: 260px; height: 260px; border-radius: 50%;
  background: radial-gradient(circle, #fff3a0 0%, #ffd34d 40%, rgba(255,170,50,0.0) 70%);
  animation: pulse 4s ease-in-out infinite; z-index: 5; pointer-events: none; }
@keyframes pulse { 0%, 100% { transform: scale(1); } 50% { transform: scale(1.15); } }
</style>"""


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def avg(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def fmt(v):
    return "-" if v is None else str(round(v))


def ask_gemini(prompt):
    client = genai.Client()
    last_error = None
    for attempt in range(4):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.4,
                ),
            )
            text = response.text.strip().replace("```json", "").replace("```", "")
            start, end = text.find("{"), text.rfind("}")
            if start != -1 and end != -1:
                text = text[start:end + 1]
            text = re.sub(r",\s*([}\]])", r"\1", text)
            return json.loads(text)
        except json.JSONDecodeError as e:
            last_error = e
        except Exception as e:
            last_error = e
            busy = "503" in str(e) or "UNAVAILABLE" in str(e)
            if not busy:
                raise
            time.sleep(3 * (attempt + 1))
    raise last_error

def show_ai_error(e):
    if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
        st.error("The free AI limit is reached for now. Wait a minute and try again.")
    else:
        st.error("The AI request failed. Wait a moment and try again.")
    st.caption(str(e)[:200])


def get_weather(city, start, end):
    try:
        geo = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1}, timeout=10,
        ).json()
        place = geo["results"][0]
        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"], "longitude": place["longitude"],
                "daily": "weathercode,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "timezone": "auto", "start_date": str(start), "end_date": str(end),
            }, timeout=10,
        )
        r.raise_for_status()
        d = r.json()["daily"]
        rows = []
        for i, day in enumerate(d["time"]):
            label, icon = WEATHER_CODES.get(d["weathercode"][i], ("Unknown", "🌡️"))
            rows.append({
                "date": day, "weather": label, "icon": icon,
                "temp_max": d["temperature_2m_max"][i],
                "temp_min": d["temperature_2m_min"][i],
                "rain_chance": d["precipitation_probability_max"][i],
            })
        return rows
    except Exception:
        return []


@st.cache_data(show_spinner=False, ttl=86400)
def get_photo(name, city, size=500):
    headers = {"User-Agent": "SmartTravelPlanner/1.0 (hackathon project)"}
    for query in (name + " " + city, name):
        try:
            r = requests.get(
                "https://en.wikipedia.org/w/api.php",
                params={
                    "action": "query", "generator": "search", "gsrsearch": query.strip(),
                    "gsrlimit": 2, "prop": "pageimages", "piprop": "thumbnail",
                    "pithumbsize": size, "format": "json",
                },
                headers=headers, timeout=8,
            )
            pages = r.json().get("query", {}).get("pages", {})
            for page in sorted(pages.values(), key=lambda p: p.get("index", 0)):
                if "thumbnail" in page:
                    return page["thumbnail"]["source"]
        except Exception:
            pass
    return None


def weather_effect(weather):
    if not weather:
        return ""
    hot = avg([d["temp_max"] for d in weather])
    rain = avg([d["rain_chance"] for d in weather])
    rng = random.Random(7)
    parts = []
    if hot is not None and hot <= 8:
        for _ in range(35):
            parts.append('<span class="flake" style="left:' + str(rng.randint(0, 98)) + '%;font-size:'
                         + str(rng.randint(12, 26)) + 'px;animation-duration:' + str(rng.randint(7, 14))
                         + 's;animation-delay:-' + str(rng.randint(0, 12)) + 's">❄</span>')
    elif rain is not None and rain >= 50:
        for _ in range(45):
            parts.append('<span class="drop" style="left:' + str(rng.randint(0, 99)) + '%;animation-duration:'
                         + str(rng.randint(1, 2)) + 's;animation-delay:-' + str(rng.randint(0, 3)) + 's"></span>')
    elif hot is not None and hot >= 27:
        parts.append('<div class="sun"></div>')
    return "".join(parts)


def hero(title, subtitle, image=None):
    bg = "linear-gradient(120deg,#1f6feb,#7b61ff)"
    if image:
        bg = ("linear-gradient(rgba(10,30,60,0.45),rgba(10,30,60,0.45)),url('"
              + image.replace("'", "%27") + "')")
    st.markdown('<div class="hero" style="background:' + bg + ';background-size:cover;background-position:center">'
                + "<h1>" + title + "</h1><p>" + subtitle + "</p></div>", unsafe_allow_html=True)


def show_weather(weather):
    for i in range(0, len(weather), 4):
        cols = st.columns(4)
        for col, d in zip(cols, weather[i:i + 4]):
            with col:
                st.markdown(
                    '<div class="daycard"><div class="emoji">' + d["icon"] + "</div><b>" + d["date"][5:]
                    + "</b><br>" + d["weather"] + "<br>" + fmt(d["temp_min"]) + "° / " + fmt(d["temp_max"])
                    + "°C<br>💧 " + fmt(d["rain_chance"]) + "%</div>", unsafe_allow_html=True)


def show_cards(items, subtitle_fn, destination):
    for i in range(0, len(items), 3):
        cols = st.columns(3)
        for col, item in zip(cols, items[i:i + 3]):
            with col:
                url = get_photo(item.get("name", ""), destination)
                if url:
                    st.image(url)
                else:
                    st.markdown("🖼️ *No photo found*")
                st.markdown("**" + item.get("name", "") + "**")
                st.caption(subtitle_fn(item))
                st.write(item.get("why", ""))
                st.link_button("📷 More photos", "https://www.google.com/search?tbm=isch&q="
                               + quote_plus(item.get("name", "") + " " + destination))


def maps_link(name, city):
    return "https://www.google.com/maps/search/?api=1&query=" + quote_plus(name + " " + city)


def booking_link(name, city, start, end, adults):
    return ("https://www.booking.com/searchresults.html?ss=" + quote_plus(name + " " + city)
            + "&checkin=" + str(start) + "&checkout=" + str(end) + "&group_adults=" + str(adults))


def flights_link(origin, destination, start, end):
    q = "Flights from " + origin + " to " + destination + " on " + str(start) + " returning " + str(end)
    return "https://www.google.com/travel/flights?q=" + quote_plus(q)


st.set_page_config(page_title="Smart Travel Planner", page_icon="✈️", layout="wide")
st.markdown(CSS, unsafe_allow_html=True)

if "options" in st.session_state:
    st.markdown(weather_effect(st.session_state["weather"]), unsafe_allow_html=True)
    hero("Your trip to " + st.session_state["trip"]["destination"],
         "Weather-aware plan, real choices, budget under control", st.session_state.get("hero_image"))
else:
    hero("✈️ Smart Travel Planner", "Plans that follow the weather and respect your budget")

with st.form("trip_form"):
    origin = st.text_input("Departure city", "Algiers")
    destination = st.text_input("Destination", "Istanbul")

    col1, col2 = st.columns(2)
    start = col1.date_input("Departure date", date.today() + timedelta(days=7))
    end = col2.date_input("Return date", date.today() + timedelta(days=10))
    arrival_time = col1.time_input("Arrival time at destination", time(14, 0))
    departure_time = col2.time_input("Departure time on the last day", time(18, 0))

    col3, col4 = st.columns(2)
    budget = col3.number_input("Total budget", min_value=0, value=1000, step=50)
    currency = col4.selectbox("Currency", ["EUR", "USD", "DZD"])

    col5, col6 = st.columns(2)
    adults = col5.number_input("Adults", min_value=1, value=2)
    children = col6.number_input("Children", min_value=0, value=0)

    interests = st.multiselect(
        "Interests",
        ["Culture and museums", "Nature", "Beach", "Food", "Shopping", "Nightlife"],
        default=["Culture and museums", "Food"],
    )
    pace = st.select_slider("Pace", ["Relaxed", "Balanced", "Packed"], value="Balanced")
    submitted = st.form_submit_button("Find options")

if submitted:
    if end < start:
        st.error("The return date must be after the departure date.")
    else:
        trip = {
            "origin": origin, "destination": destination,
            "start": str(start), "end": str(end), "days": (end - start).days + 1,
            "arrival_time": str(arrival_time), "departure_time": str(departure_time),
            "budget": budget, "currency": currency,
            "adults": adults, "children": children,
            "interests": interests, "pace": pace,
        }
        with st.spinner("Checking the weather and asking the AI..."):
            weather = get_weather(destination, start, end)
            try:
                prompt = ("You are a travel planner. Trip:\n" + json.dumps(trip)
                          + "\nWeather forecast:\n" + json.dumps(weather) + "\n" + SCHEMA_OPTIONS)
                options = ask_gemini(prompt)
                st.session_state["trip"] = trip
                st.session_state["weather"] = weather
                st.session_state["options"] = options
                st.session_state["hero_image"] = get_photo(destination, "", 1000)
                st.session_state.pop("result", None)
                st.rerun()
            except Exception as e:
                show_ai_error(e)

if "options" in st.session_state:
    trip = st.session_state["trip"]
    options = st.session_state["options"]
    weather = st.session_state["weather"]
    cur = trip["currency"]
    dest = trip["destination"]
    flights = options.get("flight_options", [])
    transfers = options.get("transfer_options", [])
    hotels = options.get("hotels", [])
    restaurants = options.get("restaurants", [])
    activities = options.get("activities", [])

    if not (flights and transfers and hotels and restaurants and activities):
        st.error("The AI answer was incomplete. Click 'Find options' again.")
        st.stop()

    tabs = st.tabs(["🌦️ Weather", "✈️ Transport", "🏨 Hotel", "🍽️ Food", "🎟️ Activities", "➕ My own"])

    with tabs[0]:
        if weather:
            show_weather(weather)
        else:
            st.info("No forecast available (forecasts only cover about 16 days ahead). "
                    "The plan will use typical weather instead.")

    with tabs[1]:
        st.subheader("Flights")
        have_flights = st.checkbox("I already have my flight tickets")
        flight_idx = st.radio(
            "Choose a flight", range(len(flights)),
            format_func=lambda i: flights[i].get("airline", "") + " - "
            + str(flights[i].get("duration", "")) + ", " + str(flights[i].get("stops", 0)) + " stop(s) - "
            + str(flights[i].get("price_per_person_round_trip", 0)) + " " + cur + "/person (round trip)",
            key="flight_choice",
        )
        st.caption(flights[flight_idx].get("note", "") + " (estimated price)")
        st.link_button("🔎 Check real flight prices",
                       flights_link(trip["origin"], dest, trip["start"], trip["end"]))
        st.subheader("From the airport to your hotel")
        transfer_idx = st.radio(
            "Choose a transfer", range(len(transfers)),
            format_func=lambda i: transfers[i].get("mode", "") + " - "
            + str(transfers[i].get("duration", "")) + " - "
            + str(transfers[i].get("price_total_both_ways", 0)) + " " + cur + " (both ways, whole group)",
            key="transfer_choice",
        )
        st.caption(transfers[transfer_idx].get("details", ""))

    with tabs[2]:
        show_cards(hotels, lambda h: h.get("area", "") + " - " + str(h.get("price_per_night_per_room", 0))
                   + " " + cur + "/night", dest)
        hotel_idx = st.radio(
            "Choose your hotel", range(len(hotels)),
            format_func=lambda i: hotels[i].get("name", ""), key="hotel_choice",
        )

    with tabs[3]:
        show_cards(restaurants, lambda r: str(r.get("cuisine", "")) + " - about "
                   + str(r.get("avg_price_per_person", 0)) + " " + cur + "/person", dest)
        rest_idx = st.multiselect(
            "Choose your restaurants", range(len(restaurants)),
            format_func=lambda i: restaurants[i].get("name", ""), key="rest_choice",
        )

    with tabs[4]:
        show_cards(activities, lambda a: ("Indoor" if a.get("indoor") else "Outdoor") + " - "
                   + str(a.get("price_per_person", 0)) + " " + cur + "/person", dest)
        act_idx = st.multiselect(
            "Choose your activities", range(len(activities)),
            format_func=lambda i: activities[i].get("name", ""), key="act_choice",
        )

    with tabs[5]:
        st.write("Add your own hotel, restaurant, activity or any other cost. "
                 "Click the last row to add a line. If you add a hotel, it replaces the suggested one.")
        own_df = st.data_editor(
            pd.DataFrame({"Type": pd.Series(dtype="str"), "Name": pd.Series(dtype="str"),
                          "Price": pd.Series(dtype="float")}),
            num_rows="dynamic", key="own_items",
            column_config={
                "Type": st.column_config.SelectboxColumn("Type", options=OWN_TYPES, required=True),
                "Name": st.column_config.TextColumn("Name"),
                "Price": st.column_config.NumberColumn("Price (" + cur + ")", min_value=0),
            },
        )

    if st.button("Build my final plan"):
        own = []
        for _, row in own_df.iterrows():
            if isinstance(row["Name"], str) and row["Name"].strip() and isinstance(row["Type"], str):
                own.append({"type": row["Type"], "name": row["Name"].strip(), "price": num(row["Price"])})

        people = trip["adults"] + trip["children"]
        nights = max(trip["days"] - 1, 1)
        rooms = math.ceil(trip["adults"] / 2)
        est = options.get("estimates", {})

        own_hotels = [o for o in own if o["type"] == OWN_TYPES[0]]
        if own_hotels:
            hotel = {"name": own_hotels[0]["name"], "area": "your choice",
                     "price_per_night_per_room": own_hotels[0]["price"]}
        else:
            hotel = hotels[hotel_idx]

        chosen_r = [restaurants[i] for i in rest_idx] + [
            {"name": o["name"], "avg_price_per_person": o["price"]} for o in own if o["type"] == OWN_TYPES[1]]
        chosen_a = [activities[i] for i in act_idx] + [
            {"name": o["name"], "price_per_person": o["price"]} for o in own if o["type"] == OWN_TYPES[2]]

        own_cost = 0.0
        for o in own:
            if o["type"] in (OWN_TYPES[1], OWN_TYPES[2]):
                own_cost += o["price"] * people
            elif o["type"] == OWN_TYPES[3]:
                own_cost += o["price"]

        costs = {
            "Flights": 0 if have_flights else num(flights[flight_idx].get("price_per_person_round_trip")) * people,
            "Airport transfers": num(transfers[transfer_idx].get("price_total_both_ways")),
            "Hotel": num(hotel.get("price_per_night_per_room")) * nights * rooms,
            "Food": num(est.get("food_per_person_per_day")) * people * trip["days"],
            "Local transport": num(est.get("local_transport_per_person_per_day")) * people * trip["days"],
            "Suggested activities": sum(num(a.get("price_per_person")) for a in [activities[i] for i in act_idx]) * people,
            "Your own items": own_cost,
        }
        total = sum(costs.values())

        with st.spinner("Building your day-by-day plan..."):
            try:
                prompt = ("You are a travel planner. Trip:\n" + json.dumps(trip)
                          + "\nWeather forecast:\n" + json.dumps(weather)
                          + "\nChosen transfer from airport:\n" + json.dumps(transfers[transfer_idx])
                          + "\nChosen hotel:\n" + json.dumps(hotel)
                          + "\nChosen restaurants:\n" + json.dumps(chosen_r)
                          + "\nChosen activities:\n" + json.dumps(chosen_a)
                          + "\n" + SCHEMA_PLAN)
                plan = ask_gemini(prompt)
                st.session_state["result"] = {
                    "plan": plan, "costs": costs, "total": total, "hotel": hotel,
                    "restaurants": chosen_r, "activities": chosen_a,
                }
            except Exception as e:
                show_ai_error(e)

if "result" in st.session_state:
    res = st.session_state["result"]
    trip = st.session_state["trip"]
    cur = trip["currency"]

    st.header("🗓️ Your plan")
    for day in res["plan"].get("days", []):
        with st.expander(day.get("date", "") + " - " + day.get("weather_note", "")):
            st.write("**Morning:** " + day.get("morning", ""))
            st.write("**Afternoon:** " + day.get("afternoon", ""))
            st.write("**Evening:** " + day.get("evening", ""))
            st.caption("Tip: " + day.get("tip", ""))

    st.header("💰 Budget")
    st.table([{"Item": k, "Estimated cost (" + cur + ")": round(v)} for k, v in res["costs"].items()])
    st.metric("Estimated total", str(round(res["total"])) + " " + cur,
              delta=str(round(trip["budget"] - res["total"])) + " " + cur + " left")
    if res["total"] > trip["budget"]:
        st.warning("This plan is over your budget. Try a cheaper hotel or fewer activities.")

    st.header("🔗 Links to check prices and book")
    st.link_button("Flights", flights_link(trip["origin"], trip["destination"], trip["start"], trip["end"]))
    st.link_button("Hotel: " + res["hotel"]["name"],
                   booking_link(res["hotel"]["name"], trip["destination"], trip["start"], trip["end"], trip["adults"]))
    for r in res["restaurants"]:
        st.link_button("Restaurant: " + r["name"], maps_link(r["name"], trip["destination"]))
    for a in res["activities"]:
        st.link_button("Activity: " + a["name"], maps_link(a["name"], trip["destination"]))

    st.caption("Prices are AI estimates. Always check the real price on the linked sites before booking.")