import io
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image

if "TEST_MONGO_URL" not in os.environ:
    pytest.skip("Defina TEST_MONGO_URL para executar com MongoDB real.", allow_module_level=True)

os.environ.update({
    "MONGO_URL": os.environ["TEST_MONGO_URL"],
    "DB_NAME": f"evotech_test_{uuid4().hex}",
    "APP_ENV": "development",
    "SEED_DEMO_DATA": "true",
    "ADMIN_EMAIL": "admin@example.invalid",
    "ADMIN_PASSWORD": "test-only-password-very-long",
    "DEMO_ACCESS_PASSWORD": "",
    "DEMO_PUBLIC_ACCESS": "false",
})

from backend.main import ZONE, app, change_entry, client, db, lookup, now


@pytest.fixture(scope="module")
def seeded_database():
    with TestClient(app):
        yield {name: list(db[name].find()) for name in db.list_collection_names()}
    client.drop_database(db.name)


@pytest.fixture
def http(seeded_database):
    test = TestClient(app)
    try:
        yield test
    finally:
        test.close()
        for name in db.list_collection_names():
            db[name].delete_many({})
            if records := seeded_database.get(name):
                db[name].insert_many(records)


def admin_login(http):
    result = http.post("/api/admin/login", json={
        "email": "admin@example.invalid", "password": "test-only-password-very-long",
    })
    assert result.status_code == 200


def future(days=3):
    date = now().astimezone(ZONE).date() + timedelta(days=days)
    return (date + timedelta(days=date.weekday() == 6)).isoformat()


def reservation(date, professional=0, time="09:00"):
    return {"date": date, "professional": f"demo-professional-{professional}", "service": "demo-service-0",
            "time": time, "name": "Cliente Teste", "phone": "00000000000", "consent": True}


def image():
    output = io.BytesIO()
    Image.new("RGB", (120, 90), "#c89595").save(output, "PNG")
    return output.getvalue()


def test_public_and_authorization(http):
    assert http.get("/health").json() == {"status": "ok"}
    data = http.get("/api/public").json()
    assert data["demo"] and len(data["services"]) == 11 and len(data["team"]) == 2
    assert data["settings"]["deposit"]["pix"] == ""
    assert http.get("/api/admin/settings").status_code == 401
    assert http.get("/api/admin/clients.csv").status_code == 401
    assert http.get("/api/bookings/" + "X" * 43).status_code == 404
    assert http.post("/api/bookings", headers={"Origin": "https://unrelated.invalid"}, json={}).status_code == 403


def test_public_contacts_are_scoped_to_josy(http, monkeypatch):
    monkeypatch.setenv("DEMO_PUBLIC_ACCESS", "true")
    public_settings = http.get("/api/public").json()["settings"]
    assert public_settings["name"] == "Josy Charrine"
    assert public_settings["profession"] == "Nail Designer"
    assert public_settings["whatsapp"] == public_settings["bookingWhatsapp"] == "5561993612172"
    assert public_settings["instagram"] == "josy_charrine_nails"
    assert public_settings["whatsappMessage"] == (
        "Olá, Josy! Conheci seu aplicativo e gostaria de saber mais sobre seus serviços e horários disponíveis."
    )
    assert db.config.find_one({"_id": "settings"}) is None
    assert http.get("/api/admin/settings").status_code == 401

    db.config.insert_one({"_id": "settings", "name": "Talita"})
    other_settings = http.get("/api/public").json()["settings"]
    assert other_settings["name"] == "Talita"
    assert other_settings["whatsapp"] == other_settings["instagram"] == ""
    assert {"profession", "whatsappMessage", "bookingWhatsapp"}.isdisjoint(other_settings)


def test_josy_portfolio_preserves_gallery_records(http):
    saved_gallery = list(db.gallery.find().sort("_id"))
    gallery = http.get("/api/public").json()["gallery"]
    assert [row["photo"] for row in gallery] == [
        "/images/josy-unhas-04.jpg", "/images/josy-unhas-03.jpg", "/images/josy-unhas-02.jpg",
        "/images/josy-unhas-01.png",
    ]
    assert len({row["id"] for row in gallery}) == len(gallery)
    assert list(db.gallery.find().sort("_id")) == saved_gallery

    db.gallery.update_one({"_id": "demo-image-0"}, {"$set": {"photo": "/images/custom.jpg"}})
    gallery = http.get("/api/public").json()["gallery"]
    assert gallery[-1]["photo"] == "/images/custom.jpg"

    db.config.insert_one({"_id": "settings", "name": "Talita"})
    gallery = http.get("/api/public").json()["gallery"]
    assert [row["photo"] for row in gallery] == [
        "/images/custom.jpg", "/images/pink.webp", "/images/gold.webp",
    ]


def test_parallel_booking_blocks_overlaps_but_not_other_professionals(http):
    day = future()
    entries = [reservation(day, time="09:00" if i % 2 == 0 else "09:15") for i in range(10)]
    with ThreadPoolExecutor(max_workers=10) as pool:
        responses = list(pool.map(lambda data: http.post("/api/bookings", json=data), entries))
    assert sorted(result.status_code for result in responses) == [201] + [409] * 9
    created = next(result.json() for result in responses if result.status_code == 201)
    token = created["token"]
    visible = http.get(f"/api/bookings/{token}")
    assert visible.headers["cache-control"] == "no-store"
    assert "phone" not in visible.json()
    assert http.post("/api/bookings", json=reservation(day, 1)).status_code == 201
    assert http.post(f"/api/bookings/{token}/reschedule", json={"preference": "Sábado à tarde"}).status_code == 200
    assert http.post(f"/api/bookings/{token}/cancel").json()["status"] == "cancelado"
    assert http.post("/api/bookings", json=reservation(day)).status_code == 201


def test_deposit_gridfs_and_finance(http):
    admin_login(http)
    conf = http.get("/api/admin/settings").json()
    conf["title"] = "Título alterado"
    conf["deposit"].update(required=True, pix="dados privados")
    assert http.put("/api/admin/settings", json=conf).status_code == 200
    assert http.get("/api/public").json()["settings"]["title"] == "Título alterado"
    day = future(8)
    draft = reservation(day)
    first = http.post("/api/bookings", json=draft).json()
    assert first["status"] == "aguardando_sinal"
    assert http.get("/api/bookings/" + first["token"]).json()["pix"] == ""
    change_entry(lookup(first["token"]), lambda row: {**row, "expires": 0})
    assert http.get("/api/bookings/" + first["token"]).json()["status"] == "expirado"
    second = http.post("/api/bookings", json=draft).json()
    proof = "/api/bookings/" + second["token"] + "/proof"
    assert http.post(proof, files={"file": ("bad.png", b"not an image", "image/png")}).status_code == 422
    assert http.post(proof, files={"file": ("valid.png", image(), "image/png")}).json()["status"] == "em_analise"
    assert http.post("/api/bookings", json=draft).status_code == 409
    assert http.get(f"/api/admin/reports?start={day}&end={day}").json()["income"] == 0
    path = f"/api/admin/bookings/{draft['professional']}/{day}/{second['id']}"
    assert http.patch(path, json={"status": "confirmado"}).json()["paid"] == 1050
    assert http.patch(path, json={"status": "confirmado"}).status_code == 409
    assert http.patch(path, json={"status": "concluido"}).status_code == 200
    assert http.get(f"/api/admin/reports?start={day}&end={day}").json()["income"] == 3500
    record = lookup(second["token"])
    assert http.get("/api/media/" + record["proof"]).status_code == 404
    assert http.get("/api/admin/media/" + record["proof"]).headers["content-type"] == "image/webp"
    media = http.post("/api/admin/media", files={"file": ("photo.png", image(), "image/png")}).json()["url"]
    assert http.get(media + "?thumb=true").headers["content-type"] == "image/webp"
    assert http.post("/api/admin/settings/reset").json()["deposit"]["required"] is True
    assert http.get(f"/api/admin/reports?start={day}&end={day}").json()["income"] == 3500


def test_blocks_pagination_and_manifest(http):
    admin_login(http)
    chosen = future(15)
    data = {"professional": "demo-professional-0", "date": chosen,
            "start": "09:00", "end": "10:00", "name": "Folga"}
    assert http.post("/api/admin/blocks", json=data).status_code == 200
    assert http.post("/api/bookings", json=reservation(chosen)).status_code == 409
    slots = http.get("/api/slots", params={key: reservation(chosen)[key] for key in ("service", "professional", "date")}).json()
    assert "09:00" not in slots and "10:00" in slots
    report = http.get(f"/api/admin/bookings?start={chosen}&end={chosen}").json()
    assert report["total"] == 1 and report["items"][0]["status"] == "bloqueado"
    manifest = http.get("/manifest.webmanifest").json()
    assert manifest["display"] == "standalone" and len(manifest["icons"]) == 2


def test_move_and_privacy(http):
    admin_login(http)
    settings = http.get("/api/admin/settings").json()
    settings["deposit"]["required"] = False
    assert http.put("/api/admin/settings", json=settings).status_code == 200
    chosen = future(23)
    created = http.post("/api/bookings", json=reservation(chosen)).json()
    path = f"/api/admin/bookings/{created['professional']}/{chosen}/{created['id']}/move"
    assert http.post(path, json={"time": "12:00"}).status_code == 409
    assert http.post(path, json={"time": "10:00"}).json()["time"] == "10:00"
    token = created["token"]
    assert http.get("/api/bookings/" + token).json()["time"] == "10:00"
    assert http.delete("/api/admin/clients/00000000000").status_code == 200
    assert http.get("/api/bookings/" + token).status_code == 404


def test_account_reauth_and_expense_idempotency(http):
    admin_login(http)
    expense = {"date": future(), "name": "Teste de despesa", "amount": 500}
    assert http.put("/api/admin/catalog/expenses/one", json=expense).status_code == 200
    assert http.put("/api/admin/catalog/expenses/one", json=expense).status_code == 200
    assert http.put("/api/admin/catalog/expenses/two", json=expense).status_code == 409
    response = http.put("/api/admin/account", json={
        "email": "admin@example.invalid", "password": "test-only-password-very-long",
        "newEmail": "new@example.invalid", "newPassword": "test-only-new-password-long",
    })
    assert response.status_code == 200
    assert http.get("/api/admin/settings").status_code == 401


def competing(*jobs):
    start = Barrier(len(jobs))
    def run(job):
        start.wait(timeout=10)
        return job()
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        return list(pool.map(run, jobs))


def move_path(booking):
    return f"/api/admin/bookings/{booking['professional']}/{booking['date']}/{booking['id']}/move"


def book(http, date, professional=0, time="09:00", **extra):
    result = http.post("/api/bookings", json={**reservation(date, professional, time), **extra})
    assert result.status_code == 201, result.text
    return result.json()


def test_move_preserves_link_payment_and_attachments(http):
    admin_login(http)
    config = http.get("/api/admin/settings").json()
    config["deposit"].update(required=True, kind="fixed", value=1200)
    assert http.put("/api/admin/settings", json=config).status_code == 200
    source_day, target_day = future(6), future(10)
    booking = book(http, source_day)
    original = lookup(booking["token"])
    private_url = "/api/bookings/" + booking["token"]
    for kind in ("inspiration", "proof"):
        response = http.post(private_url + "/" + kind, files={"file": ("sample.png", image(), "image/png")})
        assert response.status_code == 200
    before = lookup(booking["token"])
    path = move_path(booking)
    destination = {"date": target_day, "time": "10:00", "professional": "demo-professional-1"}
    options = http.get(path, params={"target_date": target_day, "target_professional": destination["professional"]})
    assert "10:00" in options.json() and "12:00" not in options.json()
    moved = http.post(path, json=destination)
    assert moved.status_code == 200, moved.text
    assert http.post(path, json=destination).status_code == 404
    visible = http.get(private_url).json()
    assert (visible["id"], visible["date"], visible["professional"], visible["time"], visible["status"]) == (
        booking["id"], target_day, destination["professional"], "10:00", "em_analise")
    after = lookup(booking["token"])
    for field in ("phone", "proof", "photo", "signal", "price", "token"):
        assert before[field] == after[field]
    assert db.calendars.count_documents({"entries.token": original["token"]}) == 1
    assert http.get(move_path(moved.json()), params={
        "target_date": target_day, "target_professional": destination["professional"]
    }).status_code == 200
    path = move_path(moved.json()).removesuffix("/move")
    assert http.patch(path, json={"status": "confirmado"}).json()["paid"] == 1200
    assert http.post(private_url + "/cancel").json()["status"] == "cancelado"
    report = http.get("/api/admin/reports", params={"start": target_day, "end": target_day}).json()
    assert report["signals"] == report["income"] == 1200
    book(http, source_day)
    book(http, target_day, 1, "10:00")


def test_transfer_contends_with_booking(http):
    admin_login(http)
    source_day, target_day = future(3), future(8)
    booking = book(http, source_day)
    destination = {"date": target_day, "time": "09:15", "professional": "demo-professional-1"}
    move, create = competing(
        lambda: http.post(move_path(booking), json=destination),
        lambda: http.post("/api/bookings", json=reservation(target_day, 1)),
    )
    assert (move.status_code, create.status_code) in {(200, 409), (409, 201)}, (move.text, create.text)
    record = lookup(booking["token"])
    assert record["date"] == (target_day if move.status_code == 200 else source_day)
    assert db.calendars.count_documents({"entries.id": booking["id"]}) == 1


def test_two_transfers_compete_for_destination_and_same_source(http):
    admin_login(http)
    first = book(http, future(3))
    second = book(http, future(6))
    destination = {"date": future(12), "time": "09:00", "professional": "demo-professional-1"}
    one, two = competing(lambda: http.post(move_path(first), json=destination),
                         lambda: http.post(move_path(second), json={**destination, "time": "09:15"}))
    assert sorted([one.status_code, two.status_code]) == [200, 409], (one.text, two.text)
    losing = first if one.status_code == 409 else second
    assert lookup(losing["token"])["date"] == losing["date"]
    options = [future(15), future(17)]
    requests = [lambda day=day: http.post(move_path(losing), json={**destination, "date": day}) for day in options]
    responses = competing(*requests)
    assert sorted(response.status_code for response in responses) == [200, 404]
    assert db.calendars.count_documents({"entries.id": losing["id"]}) == 1


def test_cancellation_concurrent_with_transfer_leaves_no_live_reservation(http):
    admin_login(http)
    booking = book(http, future(3))
    moved, cancelled = competing(
        lambda: http.post(move_path(booking), json={"date": future(8), "professional": "demo-professional-1", "time": "09:00"}),
        lambda: http.post("/api/bookings/" + booking["token"] + "/cancel"),
    )
    assert cancelled.status_code == 200, cancelled.text
    assert moved.status_code in {200, 409}, moved.text
    assert lookup(booking["token"])["status"] == "cancelado"
    assert db.calendars.count_documents({"entries.id": booking["id"]}) == 1


def test_optional_payment_concurrent_proofs_and_confirmation(http):
    admin_login(http)
    config = http.get("/api/admin/settings").json()
    config["deposit"].update(optional=True, kind="fixed", value=800)
    assert http.put("/api/admin/settings", json=config).status_code == 200
    selected = book(http, future(), optionalSignal=True)
    declined = book(http, future(), 1)
    assert selected["signal"] == 800 and declined["signal"] == 0
    proof = "/api/bookings/" + selected["token"] + "/proof"
    def upload_proof():
        return http.post(proof, files={"file": ("proof.png", image(), "image/png")})
    assert sorted(result.status_code for result in competing(upload_proof, upload_proof)) == [200, 409]
    assert db.fs.files.count_documents({"public": False}) == 1
    path = move_path(selected).removesuffix("/move")
    def confirm():
        return http.patch(path, json={"status": "confirmado"})
    assert sorted(result.status_code for result in competing(confirm, confirm)) == [200, 409]
    assert lookup(selected["token"])["paid"] == 800


def test_personalization_assets_and_legacy_defaults(http):
    admin_login(http)
    stored = http.get("/api/admin/settings").json()
    db.config.replace_one({"_id": "settings"}, {
        "_id": "settings", **{key: value for key, value in stored.items() if key != "sectionTitles"},
        "colors": {key: value for key, value in stored["colors"].items() if key != "berry"},
    }, upsert=True)
    assert http.get("/api/public").json()["settings"]["colors"]["berry"] == stored["colors"]["berry"]
    assert http.get("/api/public").json()["settings"]["sectionTitles"] == stored["sectionTitles"]
    png = io.BytesIO()
    Image.new("RGBA", (1300, 800), (120, 30, 90, 100)).save(png, "PNG")
    media = http.post("/api/admin/media", files={"file": ("logo.png", png.getvalue(), "image/png")})
    assert media.status_code == 201, media.text
    url = media.json()["url"]
    for path, maximum in [(url, 1300), (url + "?size=960", 960), (url + "?thumb=true", 480)]:
        response = http.get(path)
        asset = Image.open(io.BytesIO(response.content))
        assert max(asset.size) == maximum and asset.mode == "RGBA"
        assert "immutable" in response.headers["cache-control"]
        assert http.get(path, headers={"If-None-Match": response.headers["etag"]}).status_code == 304
    stored.update(name="Salão em revisão", title="Texto editado", cover=url, logo=url, icon=url,
                  sections=["gallery", "services"], about="Apresentação atualizada")
    stored["colors"]["berry"] = "#241421"
    stored["sectionTitles"]["gallery"] = "Trabalhos selecionados"
    assert http.put("/api/admin/settings", json=stored).status_code == 200
    public = http.get("/api/public").json()["settings"]
    assert public["sectionTitles"]["gallery"] == "Trabalhos selecionados"
    assert public["sections"] == ["gallery", "services"] and public["colors"]["berry"] == "#241421"
    assert [public[key] for key in ("cover", "logo", "icon")] == [url] * 3
    for item in http.get("/manifest.webmanifest").json()["icons"]:
        icon = Image.open(io.BytesIO(http.get(item["src"]).content))
        size = int(item["sizes"].split("x")[0])
        assert icon.size == (size, size)
    restored = http.post("/api/admin/settings/reset").json()
    assert restored["logo"] == "" and restored["sectionTitles"]["gallery"] != public["sectionTitles"]["gallery"]


def test_admin_permissions_and_redacted_errors(http):
    for route in ("settings", "catalog/clients", "reports?start=2026-01-01&end=2026-01-01",
                  "bookings?start=2026-01-01&end=2026-01-01", "media/000000000000000000000000"):
        assert http.get("/api/admin/" + route).status_code == 401
    invalid = http.post("/api/bookings", json={**reservation(future()), "phone": "sensitive-identifier"})
    assert invalid.status_code == 422 and "sensitive-identifier" not in invalid.text
    denied = http.post("/api/admin/login", headers={"Sec-Fetch-Site": "cross-site"}, json={})
    assert denied.status_code == 403
    admin_login(http)
    cookie = http.cookies.get("session")
    assert not db.sessions.find_one({"_id": cookie})
    assert http.post("/api/admin/logout").status_code == 200
    http.cookies.set("session", cookie)
    assert http.get("/api/admin/settings").status_code == 401


def test_admin_catalog_workflow_reports_and_selective_cleanup(http):
    admin_login(http)
    target = future()
    upload = http.post("/api/admin/media", files={"file": ("photo.png", image(), "image/png")})
    photo = upload.json()["url"]
    entities = {
        "services": {"name": "Serviço novo", "category": "Unhas", "description": "Teste",
                     "duration": 30, "price": 4400, "photo": photo},
        "team": {"name": "Pessoa nova", "description": "Manicure", "photo": photo,
                 "services": ["review-item"], "days": [0, 1, 2, 3, 4, 5]},
        "clients": {"name": "Contato fictício", "phone": "00111111111", "notes": "Nota de teste"},
        "gallery": {"name": "Imagem nova", "category": "Revisão", "photo": photo,
                    "order": 10, "featured": True},
        "promotions": {"name": "Desconto novo", "description": "Ilustrativo",
                       "discount": 15, "until": target},
        "expenses": {"name": "Custo novo", "amount": 1280, "date": target},
    }
    for kind, payload in entities.items():
        url = f"/api/admin/catalog/{kind}/review-item"
        assert http.put(url, json=payload).status_code == 200
        assert any(row["id"] == "review-item" for row in http.get(f"/api/admin/catalog/{kind}").json())
    manual = http.post("/api/admin/bookings", json={
        **reservation(target), "professional": "review-item", "service": "review-item",
        "name": "=formula", "phone": "00111111111",
    })
    assert manual.status_code == 201
    dates = {"start": target, "end": target}
    assert "'=formula" in http.get("/api/admin/clients.csv", params=dates).text
    path = move_path(manual.json()).removesuffix("/move")
    for status in ("confirmado", "concluido"):
        assert http.patch(path, json={"status": status}).status_code == 200
    assert "4400" in http.get("/api/admin/finance.csv", params={**dates, "professional": "review-item"}).text
    assert "4400" not in http.get("/api/admin/finance.csv", params={**dates, "professional": "demo-professional-0"}).text
    assert http.delete("/api/admin/catalog/gallery/review-item").status_code == 200
    assert all(row["id"] != "review-item" for row in http.get("/api/public").json()["gallery"])
    assert http.put("/api/admin/catalog/services/review-item", json={
        **entities["services"], "active": False,
    }).status_code == 200
    assert all(row["id"] != "review-item" for row in http.get("/api/public").json()["services"])
    db.clients.update_one({"_id": "real-control"}, {"$set": {"phone": "00999999999", "demo": False}}, upsert=True)
    assert http.post("/api/admin/demo/cleanup", json={"confirmation": "LIMPAR DEMONSTRAÇÃO"}).status_code == 200
    assert db.clients.find_one({"_id": "real-control"})
    assert not db.clients.find_one({"_id": "review-item"})
    assert http.get("/api/bookings/" + manual.json()["token"]).status_code == 404


def test_account_recovery_single_use_and_login_throttle(http, monkeypatch):
    from backend import main

    assert http.post("/api/admin/recovery", json={"email": "admin@example.invalid"}).status_code == 404
    monkeypatch.setattr(main, "DEMO", False)
    monkeypatch.setenv("SMTP_HOST", "smtp.example.invalid")
    monkeypatch.setenv("SMTP_FROM", "system@example.invalid")
    monkeypatch.setenv("APP_ORIGIN", "https://app.example.invalid")
    deliveries = []
    monkeypatch.setattr(main, "send_recovery", lambda email, token: deliveries.append((email, token)))
    admin_login(http)
    assert http.post("/api/admin/recovery", json={"email": "other@example.invalid"}).json() == {"ok": True}
    assert deliveries == []
    assert http.post("/api/admin/recovery", json={"email": "admin@example.invalid"}).json() == {"ok": True}
    email, token = deliveries.pop()
    assert email == "admin@example.invalid" and not db.recoveries.find_one({"_id": token})
    credentials = {"token": token, "password": "replacement-test-password"}
    assert http.post("/api/admin/recovery/confirm", json=credentials).status_code == 200
    assert http.post("/api/admin/recovery/confirm", json=credentials).status_code == 400
    assert http.get("/api/admin/settings").status_code == 401
    login = {"email": email, "password": credentials["password"]}
    assert http.post("/api/admin/login", json=login).status_code == 200
    for _ in range(12):
        assert http.post("/api/admin/login", json={**login, "password": "wrong"}).status_code == 401
    assert http.post("/api/admin/login", json=login).status_code == 429


def test_production_demo_access_modes(http, monkeypatch, tmp_path):
    from backend import main

    (tmp_path / "index.html").write_text('<div id="root"></div>')
    monkeypatch.setattr(main, "ROOT", str(tmp_path))
    monkeypatch.setattr(main, "PROD", True)
    monkeypatch.delenv("DEMO_ACCESS_PASSWORD")
    with pytest.raises(RuntimeError, match="DEMO_ACCESS_PASSWORD"):
        with TestClient(app):
            pass

    monkeypatch.setenv("DEMO_PUBLIC_ACCESS", "true")
    with TestClient(app, base_url="https://testserver") as browser:
        home = browser.get("/")
        assert home.status_code == 200 and "id=\"root\"" in home.text
        assert "www-authenticate" not in home.headers
        assert home.headers["x-robots-tag"] == "noindex, nofollow"
        assert browser.get("/robots.txt").status_code == 200
        assert browser.get("/api/public").json()["demo"] is True
        assert browser.get("/api/admin/settings").status_code == 401
        admin_login(browser)
        assert browser.get("/api/admin/settings").status_code == 200

    monkeypatch.setenv("DEMO_ACCESS_PASSWORD", "private-demo-test-password")
    with TestClient(app) as browser:
        assert browser.get("/").status_code == 200

    monkeypatch.setenv("DEMO_PUBLIC_ACCESS", "false")
    with TestClient(app) as browser:
        blocked = browser.get("/")
        assert blocked.status_code == 401 and "Basic" in blocked.headers["www-authenticate"]
        assert blocked.headers["x-robots-tag"] == "noindex, nofollow"
        assert browser.get("/health").status_code == 200
        credentials = ("evotech", "private-demo-test-password")
        assert browser.get("/", auth=credentials).status_code == 200
        assert browser.get("/api/admin/settings", auth=credentials).status_code == 401


def test_public_demo_keeps_real_reservations_and_proofs_private(http, monkeypatch):
    from bson import ObjectId
    from backend import main

    chosen = future()
    admin_login(http)
    config = http.get("/api/admin/settings").json()
    config["deposit"].update(required=True, pix="private-configured-key", instructions="private-instructions")
    assert http.put("/api/admin/settings", json=config).status_code == 200

    monkeypatch.setattr(main, "DEMO", False)
    for kind, key in (("services", "demo-service-0"), ("team", "demo-professional-0")):
        record = db[kind].find_one({"_id": key})
        db[kind].insert_one({**record, "_id": "real-record", "demo": False,
                             **({"services": ["real-record"]} if kind == "team" else {})})
    original = http.post("/api/bookings", json={
        **reservation(chosen), "service": "real-record", "professional": "real-record",
    })
    assert original.status_code == 201
    real = original.json()

    monkeypatch.setattr(main, "DEMO", True)
    monkeypatch.setenv("DEMO_PUBLIC_ACCESS", "true")
    http.cookies.clear()
    public = http.get("/api/public").json()
    assert public["settings"]["deposit"]["pix"] == public["settings"]["deposit"]["instructions"] == ""
    assert all(row["demo"] for kind in ("services", "team") for row in public[kind])
    assert http.post("/api/bookings", json={
        **reservation(chosen), "service": "real-record", "professional": "real-record",
    }).status_code == 404
    assert http.post("/api/bookings/" + real["token"] + "/cancel").status_code == 404
    assert http.get("/api/bookings/" + real["token"]).status_code == 404

    demo = book(http, chosen)
    url = "/api/bookings/" + demo["token"]
    status = http.get(url)
    assert demo["demo"] is True and status.json()["pix"] == ""
    assert status.headers["cache-control"] == "no-store"
    assert http.post(url + "/proof", files={"file": ("proof.png", image(), "image/png")}).status_code == 200
    proof = lookup(demo["token"])["proof"]
    assert db.fs.files.find_one({"_id": ObjectId(proof)})["public"] is False
    assert http.get("/api/media/" + proof).status_code == 404
    assert http.get("/api/admin/media/" + proof).status_code == 401
    admin_login(http)
    attachment = http.get("/api/admin/media/" + proof)
    assert attachment.status_code == 200 and attachment.headers["cache-control"] == "no-store"
    rows = http.get("/api/admin/bookings", params={"start": chosen, "end": chosen}).json()["items"]
    assert [row["id"] for row in rows] == [demo["id"]]
