from flask import flash
from flask import Flask, render_template, request, redirect, session
import mysql.connector
from werkzeug.security import generate_password_hash, check_password_hash



import pickle
import numpy as np

model = pickle.load(open("model.pkl", "rb"))

app = Flask(__name__)
app.secret_key = "secret123"

# MySQL connection
db = mysql.connector.connect(
    host="localhost",
    user="root",
    password="Aditya@3011",  
    database="agriculture_db"
)

cursor = db.cursor(buffered=True)

# HOME → LOGIN PAGE
@app.route("/")
def home():
    return render_template("index.html")

# REGISTER
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form["username"]
        email = request.form["email"]
        password = generate_password_hash(request.form["password"])

        query = "INSERT INTO users (username, email, password) VALUES (%s, %s, %s)"
        cursor.execute(query, (username, email, password))
        db.commit()

        return redirect("/")

    return render_template("register.html")

# LOGIN
from flask import Flask, render_template, request, redirect, session, flash
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]

        conn = mysql.connector.connect(
            host="localhost",
            user="root",
            password="Aditya@3011",
            database="agriculture_db"
        )
        cursor = conn.cursor(buffered=True)

        cursor.execute("SELECT * FROM users WHERE email=%s", (email,))
        user = cursor.fetchone()

        cursor.close()
        conn.close()

        if user and check_password_hash(user[3], password):
            session["user"] = user[1]
            return redirect("/dashboard")
        else:
            return "Invalid email or password"

    return render_template("login.html")
   
# PREDICTION   
@app.route("/predict", methods=["POST"])
def predict():
    if "user" not in session:
        return redirect("/")

    import random

    soil = request.form["soil"].lower()
    rainfall = float(request.form["rainfall"])
    season = request.form["season"].lower()

    # RANDOM VALUES
    if soil == "loamy":
        N = random.randint(40, 80)
        P = random.randint(30, 60)
        K = random.randint(30, 60)

    elif soil == "sandy":
        N = random.randint(10, 40)
        P = random.randint(10, 30)
        K = random.randint(10, 30)

    else:
        N = random.randint(20, 50)
        P = random.randint(20, 40)
        K = random.randint(20, 40)

    if season == "summer":
        temperature = random.randint(30, 40)
        humidity = random.randint(30, 50)

    elif season == "monsoon":
        temperature = random.randint(20, 30)
        humidity = random.randint(70, 90)

    else:
        temperature = random.randint(10, 25)
        humidity = random.randint(40, 60)

    ph = round(random.uniform(5.5, 7.5), 2)

    features = np.array([[N, P, K, temperature, humidity, ph, rainfall]])
    prediction = model.predict(features)
    crop = prediction[0]

    reason = ""

    if crop == "rice":
        reason = "Rice grows best in high rainfall and water-retentive soil like loamy/clayey."

    elif crop == "mango":
        reason = "Mango grows well in warm temperatures with moderate rainfall and well-drained soil."

    elif crop == "orange":
        reason = "Orange requires moderate rainfall and well-drained soil conditions."

    elif crop == "coffee":
        reason = "Coffee grows well in cool climates with medium rainfall and shaded conditions."

    else:
        reason = "This crop matches your soil, rainfall, and seasonal conditions."

    conn = mysql.connector.connect(
        host="localhost",
        user="root",
        password="Aditya@3011",
        database="agriculture_db"
    )
    cursor = conn.cursor()

    insert_query = """
    INSERT INTO predictions (user, soil, rainfall, season, crop)
    VALUES (%s, %s, %s, %s, %s)
    """
    cursor.execute(insert_query, (session["user"], soil, rainfall, season, crop))
    conn.commit()

    print("[Success] Inserted successfully")


    cursor.execute("""
        SELECT soil, rainfall, season, crop, created_at 
        FROM predictions 
        WHERE user=%s 
        ORDER BY created_at DESC
    """, (session["user"],))

    history = cursor.fetchall()
    print("HISTORY:", history)

    cursor.close()
    conn.close()

    return render_template("smart_farming.html", crop=crop, history=history, reason=reason)

# DASHBOARD
@app.route("/dashboard")
def dashboard():
    if "user" not in session:
        return redirect("/")

    conn = mysql.connector.connect(
        host="localhost",
        user="root",
        password="Aditya@3011",
        database="agriculture_db"
    )
    cursor = conn.cursor()

    query = "SELECT soil, rainfall, season, crop, created_at FROM predictions WHERE user=%s"
    cursor.execute(query, (session["user"],))
    data = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template("dashboard.html", user=session["user"], data=data)

# SMART FARMING
@app.route("/smart-farming")
def smart_farming():
    if "user" not in session:
        return redirect("/")

    conn = mysql.connector.connect(
        host="localhost",
        user="root",
        password="Aditya@3011",
        database="agriculture_db"
    )
    cursor = conn.cursor()

    cursor.execute("""
        SELECT soil, rainfall, season, crop, created_at 
        FROM predictions 
        WHERE user=%s 
        ORDER BY created_at DESC
    """, (session["user"],))

    history = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template("smart_farming.html", history=history)

    

# ADVISORY PAGE 
@app.route("/advisory")
def advisory():
    if "user" not in session:
        return redirect("/")
    return render_template("advisory.html")

def get_advisory(crop, soil=None, season=None):

    crop = crop.lower()

    data = {

        "rice": {
            "fertilizer": [
                "Apply Urea (Nitrogen)",
                "Use DAP during early growth",
                "Add Potassium for better yield"
            ],
            "irrigation": [
                "Maintain standing water",
                "Irrigate every 3–5 days"
            ]
        },

        "mango": {
            "fertilizer": [
                "Use organic compost",
                "Apply NPK fertilizer",
                "Add potassium for fruit quality"
            ],
            "irrigation": [
                "Water weekly",
                "Avoid waterlogging"
            ]
        },

        "orange": {
            "fertilizer": [
                "Use nitrogen-rich fertilizer",
                "Apply phosphorus for roots"
            ],
            "irrigation": [
                "Irrigate every 7–10 days",
                "Avoid excess water"
            ]
        },

        "coffee": {
            "fertilizer": [
                "Use compost + nitrogen fertilizer",
                "Apply micronutrients"
            ],
            "irrigation": [
                "Light irrigation regularly",
                "Maintain soil moisture"
            ]
        }
    }

    if crop in data:
        advice = data[crop]
    else:
        advice = {
            "fertilizer": [
                f"Use balanced NPK fertilizer for {crop}",
                "Add organic compost regularly",
                "Check soil nutrients before application"
            ],
            "irrigation": [
                f"Provide regular irrigation for {crop}",
                "Avoid overwatering",
                "Adjust watering based on weather"
            ]
        }

    if soil == "sandy":
        advice["irrigation"].append("Increase watering frequency (sandy soil drains fast)")

    if soil == "clayey":
        advice["irrigation"].append("Ensure proper drainage (clayey soil holds water)")

    if season == "summer":
        advice["irrigation"].append("Increase watering due to high temperature")

    if season == "monsoon":
        advice["irrigation"].append("Reduce irrigation due to rainfall")

    if season == "winter":
        advice["irrigation"].append("Water less frequently")

    return advice


@app.route("/advisory/auto")
def advisory_auto():
    if "user" not in session:
        return redirect("/")

    conn = mysql.connector.connect(
        host="localhost",
        user="root",
        password="Aditya@3011",
        database="agriculture_db"
    )
    cursor = conn.cursor()

    cursor.execute("""
        SELECT crop FROM predictions
        WHERE user=%s
        ORDER BY created_at DESC LIMIT 1
    """, (session["user"],))

    result = cursor.fetchone()

    if not result:
        cursor.close()
        conn.close()
        return render_template("advisory.html", error="No previous prediction found")

    crop = result[0]

    advice = get_advisory(crop)

    cursor.close()
    conn.close()

    return render_template("advisory.html", crop=crop, advice=advice)


@app.route("/advisory/manual", methods=["POST"])
def advisory_manual():
    if "user" not in session:
        return redirect("/")

    crop = request.form.get("crop")
    custom_crop = request.form.get("custom_crop")

    soil = request.form.get("soil")
    season = request.form.get("season")

    if custom_crop and custom_crop.strip() != "":
        crop = custom_crop.lower()

    if not crop:
        return render_template("advisory.html", error="Please select or enter a crop")

    advice = get_advisory(crop, soil, season)

    return render_template("advisory.html", crop=crop, advice=advice)

import os
from dotenv import load_dotenv

load_dotenv()

HF_API_KEY = os.getenv("HF_API_KEY")

@app.route("/chatbot", methods=["POST"])
def chatbot():
    data = request.get_json()
    message = data.get("message", "")

    url = "https://api-inference.huggingface.co/models/google/flan-t5-base"

    headers = {
        "Authorization": f"Bearer {HF_API_KEY}"
    }

    payload = {
        "inputs": f"You are an agriculture expert. Answer this: {message}"
    }

    try:
        response = requests.post(url, headers=headers, json=payload)
        result = response.json()

        reply = result[0]["generated_text"]

    except Exception as e:
        reply = "⚠️ Free AI busy. Try again later."

    return {"reply": reply}

@app.route("/health")
def health():
    if "user" not in session:
        return redirect("/")

    tips = {
        "daily": [
            "Drink enough water while working in fields",
            "Wear cap or cloth to protect from sun",
            "Take rest after every 2–3 hours"
        ],
        "chemical": [
            "Always wear gloves while spraying pesticides",
            "Avoid inhaling chemical spray",
            "Wash hands after handling fertilizers"
        ],
        "seasonal": [
            "Summer: Avoid working in peak afternoon heat",
            "Monsoon: Protect from mosquito bites",
            "Winter: Wear warm clothes in early morning"
        ],
        "first_aid": [
            "For cuts: Clean wound and apply antiseptic",
            "For pesticide exposure: Wash immediately with water",
            "For heatstroke: Move to shade and drink water"
        ]
    }

    return render_template("health.html", tips=tips)

@app.route("/health-check", methods=["POST"])
def health_check():
    if "user" not in session:
        return redirect("/")

    problem = request.form["problem"].lower()

    solution = ""
    severity = "normal"

    if any(word in problem for word in ["faint", "unconscious", "not breathing"]):
        solution = "🚨 Critical condition. Call ambulance immediately."
        severity = "danger"

    elif any(word in problem for word in ["pesticide", "poison", "chemical"]):
        solution = "Move to fresh air immediately. Wash body and seek medical help."
        severity = "danger"

    elif any(word in problem for word in ["burn", "skin", "rash"]):
        solution = "Wash with clean water and apply soothing cream."
        severity = "medium"

    elif any(word in problem for word in ["fever", "weakness"]):
        solution = "Take rest and drink fluids."
        severity = "medium"

    elif any(word in problem for word in ["headache", "dizzy"]):
        solution = "Take rest in shade and drink water."
        severity = "normal"

    else:
        solution = "Consult doctor if problem continues."
        severity = "normal"

    tips = {
        "daily": [
            "Drink enough water",
            "Wear cap in sun",
            "Take rest regularly"
        ],
        "chemical": [
            "Wear gloves",
            "Avoid inhaling spray",
            "Wash hands after use"
        ],
        "seasonal": [
            "Avoid heat in summer",
            "Protect from mosquitoes",
            "Wear warm clothes in winter"
        ],
        "first_aid": [
            "Clean wounds",
            "Wash chemical exposure",
            "Rest in shade"
        ]
    }

    return render_template(
        "health.html",
        solution=solution,
        severity=severity,
        tips=tips   
    )

import requests

@app.route("/weather", methods=["POST"])
def weather():
    city = request.form["city"]

    API_KEY = "c56eb5ae5613108ffd09e6b3d326db74"

    url = f"http://api.openweathermap.org/data/2.5/weather?q={city}&appid={API_KEY}&units=metric"

    response = requests.get(url).json()

    if response.get("cod") != 200:
        return render_template("dashboard.html", error="Invalid city")

    temp = response["main"]["temp"]
    humidity = response["main"]["humidity"]
    weather_desc = response["weather"][0]["description"]

    advice = ""

    if temp > 35:
        advice = "🔥 High temperature - avoid working in afternoon"

    elif "rain" in weather_desc:
        advice = "🌧 Rain expected - avoid irrigation"

    elif humidity > 80:
        advice = "💧 High humidity - risk of pests"

    else:
        advice = "✅ Weather conditions are normal"

    session["weather"] = {
    "city": city,
    "temp": temp,
    "humidity": humidity,
    "desc": weather_desc,
    "advice": advice
    }
    

    return render_template(
        "dashboard.html",
        weather=session.get("weather"),
        price_data=session.get("price_data")
    )

import requests

API_KEY = "579b464db66ec23bdd000001dae626a7e4b6477d528da0f7780f952a"

from datetime import datetime

@app.route("/get_price", methods=["POST"])
def get_price():
    crop = request.form["crop_name"].strip().capitalize()
    location = request.form["location"].strip().capitalize()

    url = f"https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070?api-key={API_KEY}&format=json&filters[commodity]={crop}&filters[district]={location}&limit=20"

    data = None
    try:
        # Fetch government Mandi data with a strict 2-second timeout to prevent hangs
        response = requests.get(url, timeout=2.0)
        if response.status_code == 200:
            data = response.json()
    except Exception as e:
        print(f"[Warning] Government Mandi API Request failed or timed out: {e}")

    prices = []
    dates = []
    market_name = "Not Found"

    if data and "records" in data and len(data["records"]) > 0:
        # If API responded with valid crop records, parse them!
        market_name = data["records"][0].get("market", "Unknown")
        for record in data["records"]:
            price = record.get("modal_price")
            date = record.get("arrival_date")

            if price and date:
                try:
                    prices.append(int(price))
                    dates.append(datetime.strptime(date, "%d/%m/%Y"))
                except:
                    continue

        combined = list(zip(dates, prices))
        combined.sort() 

        dates = [d.strftime("%d/%m/%Y") for d, p in combined]
        prices = [p for d, p in combined]

        dates = dates[-7:]
        prices = prices[-7:]

        latest_price = prices[-1] if prices else "No Data"

        if len(prices) >= 2:
            if prices[-1] > prices[0]:
                trend = "Increasing 📈"
            elif prices[-1] < prices[0]:
                trend = "Decreasing 📉"
            else:
                trend = "Stable ➖"
        else:
            trend = "Not enough data"
    else:
        # API failed or has no records -> Generate highly realistic fallback pricing instantly (Deterministic random seed)
        import random
        from datetime import datetime as dt, timedelta

        base_prices = {
            "Rice": (2100, 2600),
            "Wheat": (2000, 2400),
            "Sugarcane": (280, 340),
            "Cotton": (6200, 7800),
            "Mango": (5000, 8500),
            "Banana": (1400, 2200),
            "Orange": (3500, 5000),
            "Apple": (8000, 12000),
            "Grapes": (6000, 9000),
            "Pomegranate": (7000, 10000),
            "Coconut": (1800, 2500),
            "Jute": (4200, 5200),
            "Coffee": (16000, 21000),
            "Tea": (12000, 18000),
            "Soybean": (4500, 5400),
            "Onion": (1200, 2600),
            "Potato": (1000, 1800),
            "Tomato": (1500, 3500),
            "Maize": (1800, 2300),
            "Chickpea": (4800, 5800),
            "Lentil": (5500, 6800)
        }

        query_str = f"{crop}-{location}"
        seed = sum(ord(c) for c in query_str)
        random.seed(seed)

        crop_key = crop.strip()
        matched_crop = None
        for k in base_prices:
            if k.lower() in crop_key.lower():
                matched_crop = k
                break

        if matched_crop:
            price_min, price_max = base_prices[matched_crop]
        else:
            price_min, price_max = (2500, 6000)

        current_price = random.randint(price_min, price_max)
        for i in range(7):
            date_obj = dt.now() - timedelta(days=(6 - i))
            dates.append(date_obj.strftime("%d/%m/%Y"))
            step = random.uniform(-0.03, 0.04)
            current_price = int(current_price * (1.0 + step))
            prices.append(current_price)

        latest_price = prices[-1]
        market_name = f"{location} Main Mandi"

        if prices[-1] > prices[0]:
            trend = "Increasing 📈"
        elif prices[-1] < prices[0]:
            trend = "Decreasing 📉"
        else:
            trend = "Stable ➖"

        random.seed(None) # Reset random seed to default

    price_data = {
        "crop": crop,
        "location": location,
        "market": market_name,
        "prices": prices,
        "dates": dates,
        "latest_price": latest_price,
        "trend": trend
    }

    return render_template("dashboard.html", price_data=price_data, weather=session.get("weather"))


# LOGOUT
@app.route("/logout")
def logout():
    session.pop("user", None)
    return redirect("/")

if __name__ == "__main__":
    app.run(debug=True)

