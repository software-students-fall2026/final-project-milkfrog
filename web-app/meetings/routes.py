from flask import Blueprint, redirect, url_for

bp = Blueprint("meetings", __name__, url_prefix="/meetings")
DELETE_STATES = set()


@bp.get("")
def index():
    return redirect(url_for("members.index"))
