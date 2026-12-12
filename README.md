# ✈️ Smart Travel Planner

An AI travel planner that adapts to the weather and respects your budget.

## The problem
Planning a trip means checking weather, prices, hotels and activities on many sites.

## What it does
- Takes your destination, dates, budget, group size and interests
- Checks the weather forecast and adapts the plan (outdoor on dry days, indoor on rainy days)
- Suggests flights, transfers, hotels, restaurants and activities, with photos
- Lets you choose, and add your own items
- Calculates the total cost and shows what is left of your budget
- Gives links to check real prices and book

## Built with
Python, Streamlit, Google Gemini API, Open-Meteo, Wikipedia API

## How to run
1. pip install -r requirements.txt
2. Get a free key in Google AI Studio and set GEMINI_API_KEY
3. streamlit run app.py

## Limits
Prices are AI estimates. Always check real prices on the linked sites.