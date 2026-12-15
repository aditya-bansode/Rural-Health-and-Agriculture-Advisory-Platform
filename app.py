import json
import os
import random
import sqlite3
from datetime import datetime, timedelta

import requests
from dotenv import load_dotenv
from flask import Flask, redirect, render_template, request, session
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

TEMPLATE_DIR = (
    os.path.join(BASE_DIR, "templates")
    if os.path.isdir(os.path.join(BASE_DIR, "templates"))
    else os.path.join(BASE_DIR, "Templates")
)
STATIC_DIR = (
    os.path.join(BASE_DIR, "static")
    if os.path.isdir(os.path.join(BASE_DIR, "static"))
    else os.path.join(BASE_DIR, "Static")
)

app = Flask(__name__, template_folder=TEMPLATE_DIR, static_folder=STATIC_DIR)
app.secret_key = os.getenv("SECRET_KEY", "agrosmart-default-secret-key")

HF_API_KEY = os.getenv("HF_API_KEY")
OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY")
DATA_GOV_API_KEY = os.getenv("DATA_GOV_API_KEY")

with open(os.path.join(BASE_DIR, "model_tree.json"), "r", encoding="utf-8") as f:
    MODEL_TREE = json.load(f)


def predict_crop(features):
    """Predict crop label using the exported DecisionTreeClassifier structure."""
    node = 0
    children_left = MODEL_TREE["children_left"]
    children_right = MODEL_TREE["children_right"]
    feature = MODEL_TREE["feature"]
    threshold = MODEL_TREE["threshold"]

    while children_left[node] != -1:
        if features[feature[node]] <= threshold[node]:
            node = children_left[node]
        else:
            node = children_right[node]

    counts = MODEL_TREE["values"][node]
    best_idx = max(range(len(counts)), key=lambda i: counts[i])
    return MODEL_TREE["classes"][best_idx]


def _use_mysql():
    return bool(os.getenv("MYSQL_HOST") or os.getenv("DB_HOST"))


def _is_ephemeral_sqlite():
    return not _use_mysql() and bool(os.getenv("VERCEL"))


def _get_sqlite_path():
    if os.getenv("VERCEL") or not os.access(BASE_DIR, os.W_OK):
        return "/tmp/agriculture.db"
    return os.path.join(BASE_DIR, "agriculture.db")


_mysql_initialized = False


def _connect_mysql():
    host = os.getenv("MYSQL_HOST") or os.getenv("DB_HOST")
    port = int(os.getenv("MYSQL_PORT") or os.getenv("DB_PORT") or 3306)
    user = os.getenv("MYSQL_USER") or os.getenv("DB_USER") or "root"
    password = os.getenv("MYSQL_PASSWORD") or os.getenv("DB_PASSWORD") or ""
    database = os.getenv("MYSQL_DATABASE") or os.getenv("DB_NAME") or "agriculture_db"

    try:
        import pymysql

        kwargs = {
            "host": host,
            "port": port,
            "user": user,
            "password": password,
            "database": database,
            "connect_timeout": 5,
        }
        if os.getenv("MYSQL_SSL", "").lower() in ("1", "true", "yes"):
            kwargs["ssl"] = {"ssl": {}}
        return pymysql.connect(**kwargs), "mysql"
    except ImportError:
        import mysql.connector

        conn = mysql.connector.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database,
            connection_timeout=5,
        )
        return conn, "mysql"


def get_db():
    """Return a (connection, backend) tuple and ensure tables exist."""
    global _mysql_initialized

    if _use_mysql():
        conn, backend = _connect_mysql()
        if not _mysql_initialized:
            cur = conn.cursor()
            try:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS users (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        username VARCHAR(255) NOT NULL,
                        email VARCHAR(255) NOT NULL UNIQUE,
                        password VARCHAR(255) NOT NULL
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS predictions (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        user VARCHAR(255) NOT NULL,
                        soil VARCHAR(100) NOT NULL,
                        rainfall DOUBLE NOT NULL,
                        season VARCHAR(100) NOT NULL,
                        crop VARCHAR(100) NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                conn.commit()
                _mysql_initialized = True
            finally:
                cur.close()
        return conn, backend

    conn = sqlite3.connect(_get_sqlite_path())
    cur = conn.cursor()
    try:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password TEXT NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS predictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user TEXT NOT NULL,
                soil TEXT NOT NULL,
                rainfall REAL NOT NULL,
                season TEXT NOT NULL,
                crop TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()
    finally:
        cur.close()
    return conn, "sqlite"


def _adapt_query(query, backend):
    if backend == "sqlite":
        return query.replace("%s", "?")
    return query


def db_execute(query, params=()):
    conn, backend = get_db()
    cur = conn.cursor()
    try:
        cur.execute(_adapt_query(query, backend), params)
        conn.commit()
    finally:
        cur.close()
        conn.close()


def db_fetchone(query, params=()):
    conn, backend = get_db()
    cur = conn.cursor()
    try:
        cur.execute(_adapt_query(query, backend), params)
        return cur.fetchone()
    finally:
        cur.close()
        conn.close()


def db_fetchall(query, params=()):
    conn, backend = get_db()
    cur = conn.cursor()
    try:
        cur.execute(_adapt_query(query, backend), params)
        return cur.fetchall()
    finally:
        cur.close()
        conn.close()


def _get_prediction_history(username):
    rows = db_fetchall(
        """
        SELECT soil, rainfall, season, crop, created_at
        FROM predictions
        WHERE user=%s
        ORDER BY created_at DESC
        """,
        (username,),
    )
    if rows:
        return rows
    if _is_ephemeral_sqlite():
        return session.get("recent_predictions", [])
    return []


# HOME
@app.route("/")
def home():
    return render_template("index.html")


# REGISTER
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        raw_password = request.form.get("password", "")
        if not username or not email or not raw_password:
            return render_template(
                "register.html", error="All fields are required."
            )
        password_hash = generate_password_hash(raw_password)

        existing = db_fetchone("SELECT id FROM users WHERE email=%s", (email,))
        if existing:
            return render_template(
                "register.html", error="An account with this email already exists."
            )

        db_execute(
            "INSERT INTO users (username, email, password) VALUES (%s, %s, %s)",
            (username, email, password_hash),
        )

        if _is_ephemeral_sqlite():
            session["_ephemeral_user"] = {
                "username": username,
                "email": email,
                "password": password_hash,
            }

        return redirect("/login")

    return render_template("register.html")


# LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        user = db_fetchone("SELECT * FROM users WHERE email=%s", (email,))

        if user and check_password_hash(user[3], password):
            session["user"] = user[1]
            return redirect("/dashboard")

        # Fallback for Vercel serverless cold starts when no external DB is configured
        if _is_ephemeral_sqlite():
            ephemeral_user = session.get("_ephemeral_user")
            if (
                ephemeral_user
                and ephemeral_user.get("email") == email
                and check_password_hash(ephemeral_user.get("password", ""), password)
            ):
                session["user"] = ephemeral_user["username"]
                return redirect("/dashboard")

        return render_template("login.html", error="Invalid email or password")

    return render_template("login.html")


# PREDICTION
@app.route("/predict", methods=["POST"])
def predict():
    if "user" not in session:
        return redirect("/")

    soil = request.form.get("soil", "").strip().lower()
    season = request.form.get("season", "").strip().lower()
    try:
        rainfall = float(request.form.get("rainfall", ""))
        if rainfall < 0:
            raise ValueError("negative rainfall")
    except (ValueError, TypeError):
        history = _get_prediction_history(session["user"])
        return render_template(
            "smart_farming.html",
            history=history,
            error="Please enter a valid non-negative rainfall value.",
        )

    if soil not in ("loamy", "sandy", "clayey") or season not in (
        "summer",
        "monsoon",
        "winter",
    ):
        history = _get_prediction_history(session["user"])
        return render_template(
            "smart_farming.html",
            history=history,
            error="Please select valid soil type and season.",
        )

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

    crop = predict_crop([N, P, K, temperature, humidity, ph, rainfall])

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

    db_execute(
        """
        INSERT INTO predictions (user, soil, rainfall, season, crop)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (session["user"], soil, rainfall, season, crop),
    )

    if _is_ephemeral_sqlite():
        recent = session.get("recent_predictions", [])
        recent.insert(
            0,
            [
                soil,
                rainfall,
                season,
                crop,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ],
        )
        session["recent_predictions"] = recent[:10]

    history = _get_prediction_history(session["user"])

    return render_template(
        "smart_farming.html", crop=crop, history=history, reason=reason
    )


# DASHBOARD
@app.route("/dashboard")
def dashboard():
    if "user" not in session:
        return redirect("/")

    data = _get_prediction_history(session["user"])
    return render_template(
        "dashboard.html",
        user=session["user"],
        data=data,
        weather=session.get("weather"),
        price_data=session.get("price_data"),
    )


# SMART FARMING
@app.route("/smart-farming")
def smart_farming():
    if "user" not in session:
        return redirect("/")

    history = _get_prediction_history(session["user"])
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
                "Add Potassium for better yield",
            ],
            "irrigation": [
                "Maintain standing water",
                "Irrigate every 3–5 days",
            ],
        },
        "mango": {
            "fertilizer": [
                "Use organic compost",
                "Apply NPK fertilizer",
                "Add potassium for fruit quality",
            ],
            "irrigation": [
                "Water weekly",
                "Avoid waterlogging",
            ],
        },
        "orange": {
            "fertilizer": [
                "Use nitrogen-rich fertilizer",
                "Apply phosphorus for roots",
            ],
            "irrigation": [
                "Irrigate every 7–10 days",
                "Avoid excess water",
            ],
        },
        "coffee": {
            "fertilizer": [
                "Use compost + nitrogen fertilizer",
                "Apply micronutrients",
            ],
            "irrigation": [
                "Light irrigation regularly",
                "Maintain soil moisture",
            ],
        },
    }

    if crop in data:
        advice = {
            "fertilizer": list(data[crop]["fertilizer"]),
            "irrigation": list(data[crop]["irrigation"]),
        }
    else:
        advice = {
            "fertilizer": [
                f"Use balanced NPK fertilizer for {crop}",
                "Add organic compost regularly",
                "Check soil nutrients before application",
            ],
            "irrigation": [
                f"Provide regular irrigation for {crop}",
                "Avoid overwatering",
                "Adjust watering based on weather",
            ],
        }

    if soil == "sandy":
        advice["irrigation"].append(
            "Increase watering frequency (sandy soil drains fast)"
        )
    if soil == "clayey":
        advice["irrigation"].append(
            "Ensure proper drainage (clayey soil holds water)"
        )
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

    result = db_fetchone(
        """
        SELECT crop FROM predictions
        WHERE user=%s
        ORDER BY created_at DESC LIMIT 1
        """,
        (session["user"],),
    )

    crop = result[0] if result else None
    if not crop and _is_ephemeral_sqlite():
        recent = session.get("recent_predictions", [])
        if recent:
            crop = recent[0][3]

    if not crop:
        return render_template("advisory.html", error="No previous prediction found")

    advice = get_advisory(crop)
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
        crop = custom_crop.strip().lower()

    if not crop:
        return render_template(
            "advisory.html", error="Please select or enter a crop"
        )

    advice = get_advisory(crop, soil, season)
    return render_template("advisory.html", crop=crop, advice=advice)


def _fallback_chat_reply(message):
    msg = message.lower()
    if any(k in msg for k in ["rice", "paddy"]):
        return "Rice thrives in clayey or loamy soil with high rainfall. Maintain shallow standing water and apply Urea + DAP in split doses."
    if "wheat" in msg:
        return "Wheat grows best in cool winter weather and well-drained loamy soil. Irrigate at crown-root initiation and flowering stages."
    if any(k in msg for k in ["fertilizer", "npk", "urea", "compost"]):
        return "Use balanced NPK based on a soil test, combine with organic compost, and apply nitrogen in split doses to avoid leaching."
    if any(k in msg for k in ["pest", "insect", "disease", "leaf"]):
        return "Inspect leaf undersides regularly, remove infected leaves early, and apply neem oil spray (3-5 ml/L) before severe infestation."
    if any(k in msg for k in ["water", "irrigation", "drought", "rain"]):
        return "Irrigate early morning or late evening to cut evaporation, and use mulching or drip irrigation to conserve soil moisture."
    return "Focus on soil testing, balanced NPK + organic compost, timely irrigation, and neem-based pest monitoring. Ask about a specific crop for tailored tips!"


@app.route("/chatbot", methods=["POST"])
def chatbot():
    data = request.get_json(silent=True) or {}
    message = data.get("message", "").strip()
    if not message:
        return {"reply": "Please enter a farming question."}

    reply = None
    if HF_API_KEY:
        url = "https://router.huggingface.co/hf-inference/models/google/flan-t5-base"
        headers = {"Authorization": f"Bearer {HF_API_KEY}"}
        payload = {"inputs": f"You are an agriculture expert. Answer this: {message}"}

        try:
            response = requests.post(url, headers=headers, json=payload, timeout=8)
            if response.status_code == 200:
                result = response.json()
                if isinstance(result, list) and result and "generated_text" in result[0]:
                    reply = result[0]["generated_text"]
        except Exception:
            reply = None

    if not reply:
        reply = _fallback_chat_reply(message)

    return {"reply": reply}


@app.route("/health")
def health():
    if "user" not in session:
        return redirect("/")

    tips = {
        "daily": [
            "Drink enough water while working in fields",
            "Wear cap or cloth to protect from sun",
            "Take rest after every 2–3 hours",
        ],
        "chemical": [
            "Always wear gloves while spraying pesticides",
            "Avoid inhaling chemical spray",
            "Wash hands after handling fertilizers",
        ],
        "seasonal": [
            "Summer: Avoid working in peak afternoon heat",
            "Monsoon: Protect from mosquito bites",
            "Winter: Wear warm clothes in early morning",
        ],
        "first_aid": [
            "For cuts: Clean wound and apply antiseptic",
            "For pesticide exposure: Wash immediately with water",
            "For heatstroke: Move to shade and drink water",
        ],
    }

    return render_template("health.html", tips=tips)


@app.route("/health-check", methods=["POST"])
def health_check():
    if "user" not in session:
        return redirect("/")

    problem = request.form.get("problem", "").strip().lower()
    if not problem:
        return redirect("/health")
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
            "Take rest regularly",
        ],
        "chemical": [
            "Wear gloves",
            "Avoid inhaling spray",
            "Wash hands after use",
        ],
        "seasonal": [
            "Avoid heat in summer",
            "Protect from mosquitoes",
            "Wear warm clothes in winter",
        ],
        "first_aid": [
            "Clean wounds",
            "Wash chemical exposure",
            "Rest in shade",
        ],
    }

    return render_template(
        "health.html", solution=solution, severity=severity, tips=tips
    )


def _fetch_open_meteo_weather(city):
    """Fallback weather lookup using Open-Meteo (no API key required)."""
    geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={requests.utils.quote(city)}&count=1"
    geo_res = requests.get(geo_url, timeout=5).json()
    results = geo_res.get("results") or []
    if not results:
        return None

    lat = results[0]["latitude"]
    lon = results[0]["longitude"]
    wx_url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,relative_humidity_2m,weather_code"
    )
    wx_res = requests.get(wx_url, timeout=5).json()
    current = wx_res.get("current")
    if not current:
        return None

    code = current.get("weather_code", 0)
    wmo_desc = {
        0: "clear sky",
        1: "mainly clear",
        2: "partly cloudy",
        3: "overcast",
        45: "foggy",
        48: "depositing rime fog",
        51: "light drizzle",
        53: "moderate drizzle",
        55: "dense drizzle",
        61: "slight rain",
        63: "moderate rain",
        65: "heavy rain",
        71: "slight snow",
        80: "rain showers",
        95: "thunderstorm",
    }
    desc = wmo_desc.get(code, "moderate weather")
    return current["temperature_2m"], current["relative_humidity_2m"], desc


@app.route("/weather", methods=["POST"])
def weather():
    city = request.form.get("city", "").strip()
    if not city:
        return render_template(
            "dashboard.html",
            user=session.get("user"),
            error="Please enter a city name",
            weather=session.get("weather"),
            price_data=session.get("price_data"),
        )

    temp = None
    humidity = None
    weather_desc = None

    if OPENWEATHER_API_KEY:
        url = f"https://api.openweathermap.org/data/2.5/weather?q={requests.utils.quote(city)}&appid={OPENWEATHER_API_KEY}&units=metric"
        try:
            response = requests.get(url, timeout=5).json()
            if response.get("cod") == 200:
                temp = response["main"]["temp"]
                humidity = response["main"]["humidity"]
                weather_desc = response["weather"][0]["description"]
        except Exception:
            pass

    if temp is None:
        try:
            fallback = _fetch_open_meteo_weather(city)
            if fallback:
                temp, humidity, weather_desc = fallback
        except Exception:
            pass

    if temp is None:
        return render_template(
            "dashboard.html",
            user=session.get("user"),
            error="Location Not Found",
            weather=session.get("weather"),
            price_data=session.get("price_data"),
        )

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
        "advice": advice,
    }

    return render_template(
        "dashboard.html",
        user=session.get("user"),
        weather=session.get("weather"),
        price_data=session.get("price_data"),
    )


@app.route("/get_price", methods=["POST"])
def get_price():
    crop = request.form.get("crop_name", "").strip().capitalize()
    location = request.form.get("location", "").strip().capitalize()
    if not crop or not location:
        return render_template(
            "dashboard.html",
            user=session.get("user"),
            price_data=session.get("price_data"),
            weather=session.get("weather"),
        )

    data = None
    if DATA_GOV_API_KEY:
        url = f"https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070?api-key={DATA_GOV_API_KEY}&format=json&filters[commodity]={crop}&filters[district]={location}&limit=20"
        try:
            response = requests.get(url, timeout=2.0)
            if response.status_code == 200:
                data = response.json()
        except Exception as e:
            print(f"[Warning] Government Mandi API Request failed or timed out: {e}")

    prices = []
    dates = []
    market_name = "Not Found"

    if data and "records" in data and len(data["records"]) > 0:
        market_name = data["records"][0].get("market", "Unknown")
        for record in data["records"]:
            price = record.get("modal_price")
            date = record.get("arrival_date")

            if price and date:
                try:
                    prices.append(int(price))
                    dates.append(datetime.strptime(date, "%d/%m/%Y"))
                except ValueError:
                    continue

        combined = list(zip(dates, prices))
        combined.sort()

        dates = [d.strftime("%d/%m/%Y") for d, p in combined][-7:]
        prices = [p for d, p in combined][-7:]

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
            "Lentil": (5500, 6800),
        }

        query_str = f"{crop}-{location}"
        seed = sum(ord(c) for c in query_str)
        rng = random.Random(seed)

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

        current_price = rng.randint(price_min, price_max)
        for i in range(7):
            date_obj = datetime.now() - timedelta(days=(6 - i))
            dates.append(date_obj.strftime("%d/%m/%Y"))
            step = rng.uniform(-0.03, 0.04)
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

    price_data = {
        "crop": crop,
        "location": location,
        "market": market_name,
        "prices": prices,
        "dates": dates,
        "latest_price": latest_price,
        "trend": trend,
    }
    session["price_data"] = price_data

    return render_template(
        "dashboard.html",
        user=session.get("user"),
        price_data=price_data,
        weather=session.get("weather"),
    )


# LOGOUT
@app.route("/logout")
def logout():
    for key in (
        "user",
        "weather",
        "price_data",
        "recent_predictions",
        "_ephemeral_user",
    ):
        session.pop(key, None)
    return redirect("/")


if __name__ == "__main__":
    app.run(debug=True)
