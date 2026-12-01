import io
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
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
})

from backend.main import ZONE, app, change_entry, client, db, lookup, now


@pytest.fixture(scope="module")
def http():
    with TestClient(app) as test:
        yield test
    client.drop_database(db.name)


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
