from app import create_app


def test_health_and_login_required():
    client = create_app({"TESTING": True, "SECRET_KEY": "unit-test"}).test_client()
    assert client.get("/health").json == {"ok": True}
    assert client.get("/meetings").location.startswith("/account/login")
    assert client.get("/account/login").status_code == 200
    assert client.post("/account/register").status_code == 400


def test_registration(anon, db):
    assert anon.get("/account/register").status_code == 200
    form = {"name": "Cai", "email": "CAI@example.test", "password": "test-password"}
    assert anon.post("/account/register", data=form).status_code == 400
    form["invite"] = "test-invite"
    assert anon.post("/account/register", data=form).location == "/consent"
    assert anon.post("/account/register", data=form).status_code == 400
    member = db.members.find_one({"email": "cai@example.test"})
    assert member["password"] != form["password"]
    assert anon.get("/consent").status_code == 200
    assert anon.post("/account/logout").location == "/account/login"
    assert anon.post("/account/login", data={"email": form["email"], "password": "wrong"}).status_code == 400


def test_csrf_token_is_required():
    client = create_app({"TESTING": True, "SECRET_KEY": "unit-test"}).test_client()
    response = client.post("/account/register", data={"name": "Missing token"})
    assert response.status_code == 400
    assert b"CSRF token is missing" in response.data
