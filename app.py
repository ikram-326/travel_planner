import streamlit as st
from datetime import date, time, timedelta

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

    submitted = st.form_submit_button("Create my plan")

if submitted:
    if end < start:
        st.error("The return date must be after the departure date.")
    else:
        days = (end - start).days + 1
        st.session_state["trip"] = {
            "origin": origin, "destination": destination,
            "start": str(start), "end": str(end), "days": days,
            "arrival_time": str(arrival_time), "departure_time": str(departure_time),
            "budget": budget, "currency": currency,
            "adults": adults, "children": children,
            "interests": interests, "pace": pace,
        }
        st.success(f"Trip saved: {days} days in {destination}.")
        st.json(st.session_state["trip"])