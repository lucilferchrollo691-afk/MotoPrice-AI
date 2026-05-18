from flask import Flask, render_template, request, redirect, session, flash
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv
import joblib
import requests
import os
from datetime import datetime

load_dotenv()

app = Flask(__name__)

app.secret_key = os.getenv("SECRET_KEY")

app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)

model = joblib.load("best_motorcycle_price_model.pkl")
label_encoders = joblib.load("label_encoders.pkl")

UNSPLASH_ACCESS_KEY = os.getenv("UNSPLASH_ACCESS_KEY")


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    fullname = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)


class PredictionHistory(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False)
    bike_name = db.Column(db.String(120))
    year = db.Column(db.Integer)
    km_driven = db.Column(db.Integer)
    seller_type = db.Column(db.String(50))
    owner = db.Column(db.String(50))
    ex_showroom_price = db.Column(db.Float)
    predicted_price = db.Column(db.Float)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


def encode_input(column, value):
    if column in label_encoders:
        encoder = label_encoders[column]

        if value in encoder.classes_:
            return encoder.transform([value])[0]

        return 0

    return value


def get_motorcycle_image(query):
    try:
        if UNSPLASH_ACCESS_KEY:
            url = "https://api.unsplash.com/search/photos"

            params = {
                "query": f"{query} motorcycle",
                "client_id": UNSPLASH_ACCESS_KEY,
                "per_page": 1
            }

            response = requests.get(url, params=params, timeout=10)
            data = response.json()

            if data.get("results"):
                return data["results"][0]["urls"]["regular"]

    except Exception as e:
        print("Image API error:", e)

    return "/static/images/motorcycles/default.jpg"


def convert_currency(peso_price):
    try:
        url = "https://open.er-api.com/v6/latest/PHP"

        response = requests.get(url, timeout=10)
        data = response.json()

        if data.get("result") != "success":
            raise Exception("Currency API failed")

        rates = data["rates"]

        return {
            "PHP": round(peso_price, 2),
            "USD": round(peso_price * rates["USD"], 2),
            "EUR": round(peso_price * rates["EUR"], 2),
            "JPY": round(peso_price * rates["JPY"], 2),
            "GBP": round(peso_price * rates["GBP"], 2)
        }

    except Exception as e:
        print("Currency error:", e)

        return {
            "PHP": round(peso_price, 2),
            "USD": "Unavailable",
            "EUR": "Unavailable",
            "JPY": "Unavailable",
            "GBP": "Unavailable"
        }

@app.route("/")
def landing():
    motorcycles = [
        {"name": "Yamaha NMAX", "image": "/static/images/motorcycles/nmax.jpg"},
        {"name": "Yamaha Aerox", "image": "/static/images/motorcycles/aerox.jpg"},
        {"name": "Honda Click 125", "image": "/static/images/motorcycles/click.jpg"},
        {"name": "Honda ADV 160", "image": "/static/images/motorcycles/adv.jpg"},
        {"name": "Honda PCX 160", "image": "/static/images/motorcycles/pcx.jpg"},
        {"name": "Suzuki Raider 150", "image": "/static/images/motorcycles/raider.jpg"},
        {"name": "Yamaha Sniper 155", "image": "/static/images/motorcycles/sniper.jpg"},
        {"name": "Yamaha MT-15", "image": "/static/images/motorcycles/mt15.jpg"},
        {"name": "Yamaha R15", "image": "/static/images/motorcycles/r15.jpg"}
    ]

    return render_template("landing.html", motorcycles=motorcycles)


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        fullname = request.form["fullname"]
        email = request.form["email"]
        password = request.form["password"]

        existing_user = User.query.filter_by(email=email).first()

        if existing_user:
            flash("Email already exists.")
            return redirect("/signup")

        new_user = User(
            fullname=fullname,
            email=email,
            password=generate_password_hash(password)
        )

        db.session.add(new_user)
        db.session.commit()

        flash("Account created successfully. Please login.")
        return redirect("/login")

    return render_template("signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]

        user = User.query.filter_by(email=email).first()

        if user and check_password_hash(user.password, password):
            session["user_id"] = user.id
            session["fullname"] = user.fullname
            flash("Login successful.")
            return redirect("/predict")

        flash("Invalid email or password.")

    return render_template("login.html")


@app.route("/predict", methods=["GET", "POST"])
def predict():
    if "user_id" not in session:
        return redirect("/login")

    result = None
    conversions = None
    bike_image = None
    recommendations = []

    if request.method == "POST":
        bike_name = request.form["name"]
        year = int(request.form["year"])
        km_driven = int(request.form["km_driven"])
        seller_type = request.form["seller_type"]
        owner = request.form["owner"]
        ex_showroom_price = float(request.form["ex_showroom_price"])

        input_data = [[
            encode_input("name", bike_name),
            year,
            km_driven,
            encode_input("seller_type", seller_type),
            encode_input("owner", owner),
            ex_showroom_price
        ]]

        predicted_price = float(model.predict(input_data)[0])
        result = round(predicted_price, 2)

        conversions = convert_currency(result)
        bike_image = get_motorcycle_image(bike_name)

        history = PredictionHistory(
            user_id=session["user_id"],
            bike_name=bike_name,
            year=year,
            km_driven=km_driven,
            seller_type=seller_type,
            owner=owner,
            ex_showroom_price=ex_showroom_price,
            predicted_price=result
        )

        db.session.add(history)
        db.session.commit()

        if km_driven > 50000:
            recommendations.append("High mileage detected. Consider lowering the resale price slightly.")
        else:
            recommendations.append("Mileage is reasonable. This may increase buyer interest.")

        if year < 2018:
            recommendations.append("Older motorcycle detected. Highlight maintenance history and good condition.")
        else:
            recommendations.append("Recent model detected. You can market it as a modern resale option.")

        recommendations.append("Use clear photos, complete documents, and updated registration to attract buyers.")

    return render_template(
        "predict.html",
        result=result,
        conversions=conversions,
        bike_image=bike_image,
        recommendations=recommendations
    )


@app.route("/history")
def history():
    if "user_id" not in session:
        return redirect("/login")

    records = PredictionHistory.query.filter_by(
        user_id=session["user_id"]
    ).order_by(PredictionHistory.created_at.desc()).all()

    return render_template("history.html", records=records)


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.")
    return redirect("/login")


with app.app_context():
    db.create_all()


if __name__ == "__main__":
    app.run(debug=True)