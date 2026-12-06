from hmac import compare_digest

from bson import ObjectId
from flask import Blueprint, abort, current_app, redirect, render_template, request, url_for
from flask_login import UserMixin, login_user, logout_user
from pymongo.errors import DuplicateKeyError
from werkzeug.security import check_password_hash, generate_password_hash

from db import data

bp = Blueprint("account", __name__, url_prefix="/account")


class User(UserMixin):
    def __init__(self, member):
        self.id = str(member["_id"])
        self.name = member["name"]


def load_user(user_id):
    if ObjectId.is_valid(user_id):
        member = data().members.find_one({"_id": ObjectId(user_id)})
        if member and member.get("password"):
            return User(member)
    return None


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("account/account.html", register=True)
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    invite = request.form.get("invite", "")
    expected = current_app.config["INVITE"]
    if not expected or not compare_digest(invite.encode(), expected.encode()):
        abort(400, "Invalid invite code.")
    if not name or "@" not in email or not password:
        abort(400, "Name, email and password are required.")
    member = {
        "name": name, "email": email, "password": generate_password_hash(password),
        "github": None, "discord": None, "recording": None, "voice": None,
    }
    members = data().members
    members.create_index("email", unique=True)
    try:
        members.insert_one(member)
    except DuplicateKeyError:
        abort(400, "Email is already registered.")
    login_user(User(member))
    return redirect(url_for("members.consent"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("account/account.html", register=False)
    email = request.form.get("email", "").strip().lower()
    member = data().members.find_one({"email": email})
    if not member or not member.get("password") or not check_password_hash(
        member["password"], request.form.get("password", "")
    ):
        abort(400, "Invalid email or password.")
    login_user(User(member))
    return redirect(url_for("meetings.index"))


@bp.post("/logout")
def logout():
    logout_user()
    return redirect(url_for("account.login"))
