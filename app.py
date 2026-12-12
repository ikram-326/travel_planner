import json
import math
from datetime import date, time, timedelta
from urllib.parse import quote_plus

import requests
import streamlit as st
from google import genai
from google.genai import types

MODEL = "gemini-3.5-flash-lite"

WEATHER_CODES = {
    0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy",
    45: "Fog", 48: "Fog", 51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain", 71: "Light snow",
    73: "Snow", 75: "Heavy snow", 80: "Rain showers", 81: "Rain showers",
    82: "Violent showers", 95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm",
}

SCHEMA_OPTIONS = """Return ONLY valid JSON with this shape:
{"transport": {"airport_to_hotel": "short advice", "local_transport_tip": "short advice"},
 "estimates": {"flight_price_per_person_round_trip": 0, "food_per_person_per_day": 0, "local_transport_per_person_per_day": 0},
 "hotels": [{"name": "", "area": "", "price_per_night_per_room": 0, "why": ""}],
 "restaurants": [{"name": "", "cuisine": "", "avg_price_per_person": 0, "why": ""}],
 "activities": [{"name": "", "price_per_person": 0, "indoor": false, "duration_hours": 2, "why": ""}]}
Give 3 hotels at different price levels, 5 restaurants and 8 activities.
All prices are estimates in the trip currency. Use only real, well-known places.
Fit the budget, the number of people and the interests."""

SCHEMA_PLAN = """Return ONLY valid JSON with this shape:
{"days": [{"date": "YYYY-MM-DD", "weather_note": "", "morning": "", "afternoon": "", "evening": "", "tip": ""}]}
Rules: one entry per day of the trip. Use ONLY the chosen hotel, restaurants and activities.
Put outdoor activities on the days with the lowest rain chance and indoor ones on rainy days.
On the first day, start after the arrival time. On the last day, finish before the departure time.
Keep each text short (one or two sentences)."""


def ask_gemini(prompt):
    client = genai.Client()
    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    text = response.text.strip().replace("```json", "").replace("```", "")
    return json.loads(text)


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
            rows.append({
                "date": day,
                "weather": WEATHER_CODES.get(d["weathercode"][i], "Unknown"),
                "temp_max": d["temperature_2m_max"][i],
                "temp_min": d["temperature_2m_min"][i],
                "rain_chance_%": d["precipitation_probability_max"][i],
            })
        return rows
    except Exception:
        return []


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def maps_link(name, city):
    return "https://www.google.com/maps/search/?api=1&query=" + quote_plus(name + " " + city)


def booking_link(name, city, start, end, adults):
    return ("https://www.booking.com/searchresults.html?ss=" + quote_plus(name + " " + city)
            + "&checkin=" + str(start) + "&checkout=" + str(end) + "&group_adults=" + str(adults))


def flights_link(origin, destination, start, end):
    q = "Flights from " + origin + " to " + destination + " on " + str(start) + " returning " + str(end)
    return "https://www.google.com/travel/flights?q=" + quote_plus(q)


st.set_page_config(page_title="Smart Travel Planner", page_icon="✈️")
st.title("✈️ Smart Travel Planner")
st.write("Tell us about your trip and get a plan adapted to the weather and your budget.")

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
                st.session_state.pop("result", None)
            except Exception as e:
                st.error("The AI request failed. Wait a minute and try again.")
                st.caption(str(e)[:200])

if "options" in st.session_state:
    trip = st.session_state["trip"]
    options = st.session_state["options"]
    weather = st.session_state["weather"]
    cur = trip["currency"]
    hotels = options.get("hotels", [])
    restaurants = options.get("restaurants", [])
    activities = options.get("activities", [])

    st.header("🌦️ Weather during your stay")
    if weather:
        st.table(weather)
    else:
        st.info("No forecast available (forecasts only cover about 16 days ahead). "
                "The plan will use typical weather instead.")

    st.header("🚕 Getting there")
    st.write(options.get("transport", {}).get("airport_to_hotel", ""))
    st.write(options.get("transport", {}).get("local_transport_tip", ""))
    st.link_button("Search flights", flights_link(trip["origin"], trip["destination"], trip["start"], trip["end"]))

    st.header("🏨 Choose your hotel")
    hotel_idx = st.radio(
        "Hotel", range(len(hotels)),
        format_func=lambda i: hotels[i]["name"] + " (" + hotels[i]["area"] + ") - "
        + str(hotels[i]["price_per_night_per_room"]) + " " + cur + "/night",
    )
    st.caption(hotels[hotel_idx].get("why", ""))

    st.header("🍽️ Choose your restaurants")
    rest_idx = st.multiselect(
        "Restaurants", range(len(restaurants)),
        format_func=lambda i: restaurants[i]["name"] + " (" + restaurants[i]["cuisine"] + ") - about "
        + str(restaurants[i]["avg_price_per_person"]) + " " + cur + "/person",
    )

    st.header("🎟️ Choose your activities")
    act_idx = st.multiselect(
        "Activities", range(len(activities)),
        format_func=lambda i: activities[i]["name"] + (" (indoor)" if activities[i].get("indoor") else " (outdoor)")
        + " - " + str(activities[i]["price_per_person"]) + " " + cur + "/person",
    )

    if st.button("Build my final plan"):
        hotel = hotels[hotel_idx]
        chosen_r = [restaurants[i] for i in rest_idx]
        chosen_a = [activities[i] for i in act_idx]
        est = options.get("estimates", {})
        people = trip["adults"] + trip["children"]
        nights = max(trip["days"] - 1, 1)
        rooms = math.ceil(trip["adults"] / 2)

        costs = {
            "Flights (estimate)": num(est.get("flight_price_per_person_round_trip")) * people,
            "Hotel": num(hotel.get("price_per_night_per_room")) * nights * rooms,
            "Food": num(est.get("food_per_person_per_day")) * people * trip["days"],
            "Local transport": num(est.get("local_transport_per_person_per_day")) * people * trip["days"],
            "Activities": sum(num(a["price_per_person"]) for a in chosen_a) * people,
        }
        total = sum(costs.values())

        with st.spinner("Building your day-by-day plan..."):
            try:
                prompt = ("You are a travel planner. Trip:\n" + json.dumps(trip)
                          + "\nWeather forecast:\n" + json.dumps(weather)
                          + "\nChosen hotel:\n" + json.dumps(hotel)
                          + "\nChosen restaurants:\n" + json.dumps(chosen_r)
                          + "\nChosen activities:\n" + json.dumps(chosen_a)
                          + "\n" + SCHEMA_PLAN)
                plan = ask_gemini(prompt)
                st.session_state["result"] = {
                    "plan": plan, "costs": costs, "total": total,
                    "hotel": hotel, "restaurants": chosen_r, "activities": chosen_a,
                }
            except Exception as e:
                st.error("The AI request failed. Wait a minute and try again.")
                st.caption(str(e)[:200])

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
    st.link_button("Hotel: " + res["hotel"]["name"],
                   booking_link(res["hotel"]["name"], trip["destination"], trip["start"], trip["end"], trip["adults"]))
    for r in res["restaurants"]:
        st.link_button("Restaurant: " + r["name"], maps_link(r["name"], trip["destination"]))
    for a in res["activities"]:
        st.link_button("Activity: " + a["name"], maps_link(a["name"], trip["destination"]))

    st.caption("Prices are AI estimates. Always check the real price on the linked sites before booking.")