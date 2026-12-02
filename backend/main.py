import base64
import csv
import hashlib
import io
import os
import re
import secrets
import smtplib
import ssl
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from datetime import date as CalendarDate
from email.message import EmailMessage
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

import gridfs
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from bson import ObjectId
from dotenv import load_dotenv
from fastapi import BackgroundTasks, Cookie, Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pymongo import MongoClient, ReturnDocument
from pymongo.errors import ConnectionFailure, DuplicateKeyError, OperationFailure, PyMongoError
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from .defaults import DEFAULT, DEMO_GALLERY, JOSY_CONTACT, JOSY_COPY, JOSY_GALLERY, SERVICES

load_dotenv()
DEMO = os.getenv("SEED_DEMO_DATA", "true").lower() == "true"
PROD = os.getenv("APP_ENV") == "production"
ZONE = ZoneInfo("America/Sao_Paulo")
client = MongoClient(os.getenv("MONGO_URL", "mongodb://localhost:27017"), serverSelectionTimeoutMS=3500)
db = client[os.getenv("DB_NAME", "evotech_beauty")]
files = gridfs.GridFS(db)
hasher = PasswordHasher()
ROOT = os.getenv("STATIC_DIR", "frontend/dist")
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
IDENT = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,80}$")]
Asset = Annotated[str, StringConstraints(pattern=r"^(?:|/(?:images/[a-z0-9.-]+|icon-(?:192|512)\.png|api/media/[a-f0-9]{24}))$")]
Clock = Annotated[str, StringConstraints(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Service(Model):
    name: Name
    category: Name
    description: str = Field(max_length=1200)
    price: int = Field(ge=0, le=10000000)
    duration: int = Field(ge=5, le=480)
    active: bool = True
    photo: Asset = ""


class Professional(Model):
    name: Name
    description: str = Field(max_length=1200)
    services: list[IDENT] = Field(max_length=100)
    days: set[Literal[0, 1, 2, 3, 4, 5, 6]]
    start: Clock = "09:00"
    end: Clock = "18:00"
    breakStart: Clock = "12:00"
    breakEnd: Clock = "13:00"
    buffer: int = Field(default=0, ge=0, le=120)
    photo: Asset = ""
    active: bool = True


class Gallery(Model):
    name: Name
    photo: Asset
    category: Name
    order: int = 0
    featured: bool = False
    active: bool = True


class Promotion(Model):
    name: Name
    description: str = Field(max_length=1200)
    discount: int = Field(ge=1, le=100)
    until: date
    active: bool = True


class Expense(Model):
    name: Name
    amount: int = Field(gt=0, le=100000000)
    date: date


class ClientProfile(Model):
    name: Name
    phone: str = Field(pattern=r"^\d{10,15}$")
    notes: str = Field(max_length=1500)


class Deposit(Model):
    required: bool
    kind: Literal["percent", "fixed"]
    value: int = Field(ge=1, le=10000000)
    minutes: int = Field(ge=5, le=1440)
    optional: bool = False
    pix: str = Field(max_length=180)
    instructions: str = Field(max_length=1000)


class Settings(Model):
    name: Name
    title: str = Field(min_length=1, max_length=180)
    subtitle: str = Field(max_length=500)
    bookLabel: Name
    galleryLabel: Name
    about: str = Field(max_length=1500)
    address: str = Field(max_length=280)
    hours: str = Field(max_length=280)
    whatsapp: str = Field(pattern=r"^\d{0,15}$")
    instagram: str = Field(pattern=r"^[\w.]{0,30}$")
    footer: str = Field(max_length=180)
    cover: Asset
    logo: Asset
    icon: Asset
    colors: dict[Literal["nude", "bg", "rose", "gold", "ink", "white", "berry"],
                 Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]]
    sections: list[Literal["services", "gallery", "team", "promotions", "contact"]] = Field(max_length=5)
    sectionTitles: dict[Literal["services", "gallery", "team", "promotions", "contact"], Name] = Field(
        default_factory=lambda: DEFAULT["sectionTitles"].copy())
    cancelHours: int = Field(ge=0, le=720)
    cancelPolicy: str = Field(max_length=1500)
    deposit: Deposit


class Booking(Model):
    service: IDENT
    professional: IDENT
    date: date
    time: Clock
    name: Name
    phone: str = Field(pattern=r"^\+?[0-9 ()-]{10,22}$")
    notes: str = Field(default="", max_length=1000)
    consent: Literal[True]
    optionalSignal: bool = False


class Block(Model):
    professional: IDENT
    date: date
    start: Clock
    end: Clock
    name: Name


class Login(Model):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class Account(Login):
    newEmail: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)
    newPassword: str = Field(min_length=14, max_length=200)


MODELS = {"services": Service, "team": Professional, "gallery": Gallery,
          "promotions": Promotion, "expenses": Expense, "clients": ClientProfile}


def now():
    return datetime.now(UTC)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def settings():
    record = db.config.find_one({"_id": "settings"}, {"_id": 0}) or {}
    return Settings.model_validate({
        **DEFAULT, **record, "colors": {**DEFAULT["colors"], **record.get("colors", {})},
    }).model_dump(mode="json")


def public_demo_access():
    return DEMO and os.getenv("DEMO_PUBLIC_ACCESS", "false").strip().lower() == "true"


def demo_record_filter():
    if public_demo_access():
        return {"demo": True}
    return {} if DEMO else {"demo": {"$ne": True}}


def visible_booking(entry):
    return entry.get("demo") is True if public_demo_access() else DEMO or not entry.get("demo")


@asynccontextmanager
async def lifespan(app):
    if PROD and DEMO and not public_demo_access() and len(os.getenv("DEMO_ACCESS_PASSWORD", "")) < 16:
        raise RuntimeError("Configure DEMO_ACCESS_PASSWORD com pelo menos 16 caracteres.")
    db.command("ping")
    db.sessions.create_index("expiry", expireAfterSeconds=0)
    db.recoveries.create_index("expiry", expireAfterSeconds=0)
    db.attempts.create_index("expiry", expireAfterSeconds=0)
    db.calendars.create_index([("date", 1), ("professional", 1)])
    db.calendars.create_index("entries.token")
    db.calendars.create_index("entries.phone")
    db.clients.create_index("phone", unique=True)
    db.expenses.create_index([("date", 1), ("name", 1), ("amount", 1)], unique=True)
    email, password = os.getenv("ADMIN_EMAIL", ""), os.getenv("ADMIN_PASSWORD", "")
    if not db.users.find_one({"_id": "admin"}):
        if email and len(password) >= 14:
            login = Login(email=email.lower(), password=password)
            db.users.update_one({"_id": "admin"}, {"$setOnInsert": {
                "email": login.email, "hash": hasher.hash(login.password), "version": 0,
            }}, upsert=True)
        elif PROD:
            raise RuntimeError("Configure o e-mail e uma senha administrativa de pelo menos 14 caracteres.")
    if DEMO and not db.config.find_one({"_id": "seeded"}):
        for index, (name, category, price, duration, description) in enumerate(SERVICES):
            db.services.update_one({"_id": f"demo-service-{index}"}, {"$setOnInsert": {
                **Service(name=name, category=category, description=description,
                          price=price, duration=duration).model_dump(), "demo": True, "order": index,
            }}, upsert=True)
        for index, name in enumerate(("Marina Dias", "Clara Meireles")):
            db.team.update_one({"_id": f"demo-professional-{index}"}, {"$setOnInsert": {
                **Professional(name=name, description="Profissional fictícia da demonstração.",
                               days={0, 1, 2, 3, 4, 5}, services=[f"demo-service-{i}" for i in range(11)]
                               ).model_dump(mode="json"), "demo": True,
            }}, upsert=True)
        for index, (name, photo) in enumerate(DEMO_GALLERY):
            db.gallery.update_one({"_id": f"demo-image-{index}"}, {"$setOnInsert": {
                **Gallery(name=name, category="Inspirações", photo=photo, order=index).model_dump(),
                "demo": True,
            }}, upsert=True)
        today = datetime.now(ZONE).date().isoformat()
        db.promotions.update_one({"_id": "demo-promotion"}, {"$setOnInsert": {
            "name": "Combo mãos e pés", "description": "Exemplo de promoção para uma visita completa.",
            "discount": 10, "until": (datetime.now(ZONE).date() + timedelta(days=30)).isoformat(),
            "active": True, "demo": True,
        }}, upsert=True)
        db.expenses.update_one({"_id": "demo-expense"}, {"$setOnInsert": {
            "name": "Materiais ilustrativos", "amount": 4500, "date": today, "demo": True,
        }}, upsert=True)
        db.calendars.update_one({"_id": "demo-professional-0:" + today}, {"$setOnInsert": {
            "date": today, "professional": "demo-professional-0", "version": 0, "entries": [{
                "id": "demo-example", "date": today, "time": "10:00", "start": 600, "end": 660,
                "professional": "demo-professional-0", "professionalName": "Marina Dias",
                "service": "demo-service-2", "serviceName": "Esmaltação em gel", "status": "concluido",
                "price": 6500, "paid": 0, "name": "Cliente Exemplo", "phone": "00000000000", "demo": True,
            }],
        }}, upsert=True)
        db.config.update_one({"_id": "seeded"}, {"$set": {"done": True}}, upsert=True)
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def protect(request: Request, call_next):
    path = request.url.path
    password = os.getenv("DEMO_ACCESS_PASSWORD", "") if DEMO and not public_demo_access() else ""
    robots = {"X-Robots-Tag": "noindex, nofollow"} if DEMO else {}
    uncached = {**robots, "Cache-Control": "no-store"}
    if password and path not in {"/health", "/robots.txt"}:
        expected = "Basic " + base64.b64encode(f"evotech:{password}".encode()).decode()
        if not secrets.compare_digest(request.headers.get("authorization", "").encode(), expected.encode()):
            return Response("Acesso privado à demonstração.", status_code=401,
                            headers={**uncached, "WWW-Authenticate": 'Basic realm="EvoTech"'})
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        allowed = os.getenv("APP_ORIGIN")
        if (request.headers.get("sec-fetch-site") == "cross-site" or
                (origin and origin != (allowed or f"{request.url.scheme}://{request.headers.get('host')}"))):
            return Response(status_code=403, headers=uncached)
        if request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
            length = request.headers.get("content-length", "")
            if not length.isdecimal():
                return Response(status_code=411, headers=uncached)
            if len(length) > 9 or int(length) > 9 * 1024 * 1024:
                return JSONResponse({"detail": "O limite da imagem é 8 MB."}, status_code=413,
                                    headers=uncached)
    response = await call_next(request)
    response.headers.update(robots)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self'; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    )
    public_media = path.startswith("/api/media/") and response.status_code in {200, 304}
    if (password and path != "/offline.html") or (path.startswith("/api/") and not public_media):
        response.headers["Cache-Control"] = "no-store"
    elif path.startswith("/images/") and response.status_code in {200, 304}:
        response.headers["Cache-Control"] = "public, max-age=3600"
    elif path.startswith("/assets/") and response.status_code == 200:
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


@app.exception_handler(RequestValidationError)
async def invalid_request(request, error):
    safe_errors = [{"loc": item["loc"], "msg": item["msg"], "type": item["type"]}
                   for item in error.errors()]
    return JSONResponse({"detail": safe_errors}, status_code=422)


@app.exception_handler(PyMongoError)
async def database_error(request, error):
    return JSONResponse({"detail": "Banco de dados indisponível. Tente novamente."}, status_code=503)


@app.get("/robots.txt")
def robots_txt():
    rules = "User-agent: *\nDisallow: /api/admin/\n" if DEMO else "User-agent: *\nDisallow:\n"
    return Response(rules, media_type="text/plain", headers={"Cache-Control": "no-cache"})


@app.get("/health")
def health():
    db.command("ping")
    return {"status": "ok"}


def admin(session: Annotated[str | None, Cookie()] = None):
    record = db.sessions.find_one({"_id": digest(session), "expiry": {"$gt": now()}}) if session else None
    if not record or not db.users.find_one({"_id": "admin", "version": record["version"]}):
        raise HTTPException(401, "Entre com sua conta administrativa.")


@app.post("/api/admin/login")
def login(data: Login, request: Request, response: Response):
    key = digest("login:" + request.client.host)
    current = now()
    rate_limit(key, current, 12)
    user = db.users.find_one({"_id": "admin"})
    try:
        valid = user and hasher.verify(user["hash"], data.password)
    except VerificationError:
        valid = False
    if not valid or not secrets.compare_digest(user["email"].encode(), data.email.lower().encode()):
        raise HTTPException(401, "E-mail ou senha inválidos.")
    db.attempts.delete_one({"_id": key})
    token = secrets.token_urlsafe(32)
    db.sessions.insert_one({"_id": digest(token), "version": user["version"],
                            "expiry": current + timedelta(hours=8)})
    response.set_cookie("session", token, httponly=True, secure=PROD, samesite="strict", max_age=28800)
    return {"email": user["email"]}


def rate_limit(key, current, limit):
    try:
        attempt = db.attempts.find_one_and_update(
            {"_id": key},
            [{"$set": {
                "count": {"$cond": [{"$gt": ["$expiry", current]}, {"$add": ["$count", 1]}, 1]},
                "expiry": {"$cond": [{"$gt": ["$expiry", current]}, "$expiry", current + timedelta(minutes=15)]},
            }}], upsert=True, return_document=ReturnDocument.AFTER)
    except DuplicateKeyError:
        raise HTTPException(429, "Tente novamente em 15 minutos.") from None
    if attempt["count"] > limit:
        raise HTTPException(429, "Tente novamente em 15 minutos.")


class RecoveryRequest(Model):
    email: str = Field(min_length=3, max_length=254)


class RecoveryConfirm(Model):
    token: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{43}$")]
    password: str = Field(min_length=14, max_length=200)


def recovery_enabled():
    return not DEMO and all(os.getenv(key) for key in ("SMTP_HOST", "SMTP_FROM", "APP_ORIGIN"))


def send_recovery(email, token):
    message = EmailMessage()
    message["Subject"] = "Recuperação de acesso administrativo"
    message["From"] = os.environ["SMTP_FROM"]
    message["To"] = email
    message.set_content("Use este link em até 20 minutos para trocar sua senha:\n" +
                        os.environ["APP_ORIGIN"].rstrip("/") + "/#/admin?recuperar=" + token)
    try:
        with smtplib.SMTP_SSL(os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "465")),
                              context=ssl.create_default_context(), timeout=10) as smtp:
            if os.getenv("SMTP_USER"):
                smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            smtp.send_message(message)
    except (OSError, ValueError, KeyError, smtplib.SMTPException):
        import logging
        logging.getLogger(__name__).warning("Não foi possível enviar o e-mail de recuperação.")


@app.post("/api/admin/recovery")
def request_recovery(data: RecoveryRequest, request: Request, tasks: BackgroundTasks):
    if not recovery_enabled():
        raise HTTPException(404, "Recuperação por e-mail indisponível.")
    current = now()
    rate_limit(digest("recovery:" + request.client.host), current, 4)
    user = db.users.find_one({"_id": "admin", "email": data.email.lower()})
    if user:
        token = secrets.token_urlsafe(32)
        db.recoveries.insert_one({"_id": digest(token), "version": user["version"],
                                  "expiry": current + timedelta(minutes=20)})
        tasks.add_task(send_recovery, user["email"], token)
    return {"ok": True}


@app.post("/api/admin/recovery/confirm")
def confirm_recovery(data: RecoveryConfirm, request: Request):
    if not recovery_enabled():
        raise HTTPException(404, "Recuperação por e-mail indisponível.")
    rate_limit(digest("reset:" + request.client.host), now(), 8)
    record = db.recoveries.find_one({"_id": digest(data.token), "expiry": {"$gt": now()}})
    if not record:
        raise HTTPException(400, "Link inválido ou expirado.")
    result = db.users.update_one({"_id": "admin", "version": record["version"]}, {
        "$set": {"hash": hasher.hash(data.password)}, "$inc": {"version": 1},
    })
    if not result.modified_count:
        raise HTTPException(400, "Link inválido ou expirado.")
    db.recoveries.delete_one({"_id": record["_id"]})
    return {"ok": True}


@app.post("/api/admin/logout")
def logout(response: Response, session: Annotated[str | None, Cookie()] = None):
    if session:
        db.sessions.delete_one({"_id": digest(session)})
    response.delete_cookie("session", secure=PROD, httponly=True, samesite="strict")
    return {"ok": True}


@app.put("/api/admin/account", dependencies=[Depends(admin)])
def account(data: Account):
    user = db.users.find_one({"_id": "admin"})
    try:
        if user["email"] != data.email.lower() or not hasher.verify(user["hash"], data.password):
            raise HTTPException(403, "Credenciais atuais inválidas.")
    except VerificationError:
        raise HTTPException(403, "Credenciais atuais inválidas.") from None
    result = db.users.update_one({"_id": "admin", "version": user["version"]}, {
        "$set": {"email": data.newEmail.lower(), "hash": hasher.hash(data.newPassword)},
        "$inc": {"version": 1},
    })
    if not result.modified_count:
        raise HTTPException(409, "A conta mudou. Entre novamente.")
    return {"ok": True}


def list_records(kind, query, page=0):
    return [{"id": row.pop("_id"), **row} for row in (
        db[kind].find(query).sort([("order", 1), ("_id", 1)]).skip(page * 60).limit(60)
    )]


def is_josy(name):
    return name.strip().casefold() in {"josy charrine", "josy charrine – nail designer"}


def josy_gallery(records):
    examples = {f"demo-image-{index}": photo for index, (_, photo) in enumerate(DEMO_GALLERY)}
    portfolio = [
        {"id": photo.rsplit("/", 1)[-1].rsplit(".", 1)[0],
         **Gallery(name=name, category="Trabalhos da Josy", photo=photo, order=index,
                   featured=True).model_dump()}
        for index, (name, photo) in enumerate(JOSY_GALLERY)
    ]
    return portfolio + [row for row in records if examples.get(row["id"]) != row["photo"]]


@app.get("/api/public")
def public():
    conf = settings()
    conf["deposit"]["pix"] = ""
    if DEMO:
        conf["whatsapp"] = conf["instagram"] = ""
        conf["deposit"]["instructions"] = ""
    josy = is_josy(conf["name"])
    if josy:
        conf.update(JOSY_CONTACT)
        conf["bookingWhatsapp"] = JOSY_CONTACT["whatsapp"]
        conf["name"] = "Josy Charrine"
        conf["profession"] = "Nail Designer"
        conf.update({key: value for key, value in JOSY_COPY.items() if conf[key] == DEFAULT[key]})
    catalog = {
        kind: list_records(kind, {"active": True, **demo_record_filter(),
                                  **({"until": {"$gte": datetime.now(ZONE).date().isoformat()}} if kind == "promotions" else {})})
        for kind in ("services", "team", "gallery", "promotions")
    }
    if josy:
        catalog["gallery"] = josy_gallery(catalog["gallery"])
    return {"settings": conf, "demo": DEMO, "recovery": recovery_enabled(), **catalog}


@app.get("/api/admin/settings", dependencies=[Depends(admin)])
def read_settings():
    return settings()


@app.put("/api/admin/settings", dependencies=[Depends(admin)])
def save_settings(data: Settings):
    if (len(set(data.sections)) != len(data.sections) or set(data.sectionTitles) != set(DEFAULT["sectionTitles"])
            or set(data.colors) - set(DEFAULT["colors"]) or set(DEFAULT["colors"]) - set(data.colors) - {"berry"}):
        raise HTTPException(422, "Revise as seções e as cores.")
    if data.deposit.kind == "percent" and data.deposit.value > 100:
        raise HTTPException(422, "O percentual deve ser de até 100%.")
    if not DEMO and (data.deposit.required or data.deposit.optional) and not data.deposit.pix.strip():
        raise HTTPException(422, "Configure a chave Pix para exigir sinal.")
    db.config.replace_one({"_id": "settings"}, {"_id": "settings", **data.model_dump(mode="json")}, upsert=True)
    return settings()


@app.post("/api/admin/settings/reset", dependencies=[Depends(admin)])
def reset_settings():
    visual = ("name", "title", "subtitle", "bookLabel", "galleryLabel", "about",
              "footer", "cover", "logo", "icon", "colors", "sections", "sectionTitles")
    db.config.update_one({"_id": "settings"}, {"$set": {key: DEFAULT[key] for key in visual}}, upsert=True)
    return settings()


def collection(kind):
    if kind not in MODELS:
        raise HTTPException(404, "Seção inexistente.")
    return db[kind]


@app.get("/api/admin/catalog/{kind}", dependencies=[Depends(admin)])
def catalog(kind: str, page: int = 0):
    collection(kind)
    return list_records(kind, demo_record_filter(), max(0, page))


@app.put("/api/admin/catalog/{kind}/{item}", dependencies=[Depends(admin)])
def write_catalog(kind: str, item: IDENT, data: dict):
    target = collection(kind)
    from pydantic import ValidationError
    try:
        parsed = MODELS[kind].model_validate(data).model_dump(mode="json")
    except ValidationError as error:
        raise HTTPException(422, error.errors(include_context=False, include_input=False, include_url=False)) from None
    if kind == "team" and (parsed["start"] >= parsed["end"] or parsed["breakStart"] > parsed["breakEnd"]):
        raise HTTPException(422, "Confira os horários da profissional.")
    try:
        target.update_one({"_id": item, **({"demo": True} if public_demo_access() else {})}, {"$set": parsed, "$setOnInsert": {"demo": DEMO}}, upsert=True)
    except DuplicateKeyError:
        raise HTTPException(409, "Já existe um lançamento com esses dados.") from None
    return {"id": item}


@app.delete("/api/admin/catalog/gallery/{item}", dependencies=[Depends(admin)])
def delete_gallery(item: IDENT):
    db.gallery.delete_one({"_id": item, **({"demo": True} if public_demo_access() else {})})
    return {"ok": True}


def minute(clock):
    hour, minutes = map(int, clock.split(":"))
    return hour * 60 + minutes


def clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def starts(day, time):
    return datetime.combine(date.fromisoformat(day), datetime.strptime(time, "%H:%M").time(), ZONE)


def active_entries(entries):
    stamp = now().timestamp()
    return [{**entry, "status": "expirado"} if entry["status"] == "aguardando_sinal"
            and entry["expires"] <= stamp else entry for entry in entries]


def conflicts(entries, start, end):
    return any(entry["status"] not in {"cancelado", "expirado"} and
               entry["start"] < end and start < entry["end"] for entry in entries)


def entities(service, professional, day, session=None):
    query = {"active": True, **demo_record_filter()}
    svc = db.services.find_one({"_id": service, **query}, session=session)
    pro = db.team.find_one({"_id": professional, **query, "services": service}, session=session)
    if not svc or not pro:
        raise HTTPException(404, "Serviço ou profissional indisponível.")
    today = datetime.now(ZONE).date()
    if not today <= day <= today + timedelta(days=90):
        raise HTTPException(422, "Selecione uma data nos próximos 90 dias.")
    return svc, pro


def candidates(day, svc, pro):
    if day.weekday() not in pro["days"]:
        return []
    length = svc["duration"] + pro["buffer"]
    pause, resumes = minute(pro["breakStart"]), minute(pro["breakEnd"])
    return [(start, start + length) for start in
            range(minute(pro["start"]), minute(pro["end"]) - length + 1, 15)
            if (pause == resumes or not (start < resumes and pause < start + length))
            and starts(day.isoformat(), clock(start)) > now()]


def calendar_key(professional, day):
    return f"{professional}:{day}"


def change_calendar(professional, day, transform):
    key = calendar_key(professional, day)
    for _ in range(20):
        record = db.calendars.find_one({"_id": key})
        entries, result = transform(active_entries(record["entries"]) if record else [])
        if record:
            update = db.calendars.update_one({"_id": key, "version": record["version"]},
                                             {"$set": {"entries": entries}, "$inc": {"version": 1}})
            if update.modified_count:
                return result
        else:
            try:
                db.calendars.insert_one({"_id": key, "date": day, "professional": professional,
                                         "entries": entries, "version": 0})
                return result
            except DuplicateKeyError:
                continue
    raise HTTPException(409, "A agenda mudou. Tente novamente.")


@app.get("/api/slots")
def slots(service: IDENT, professional: IDENT, date: date):
    svc, pro = entities(service, professional, date)
    calendar = db.calendars.find_one({"_id": calendar_key(professional, date)})
    entries = active_entries(calendar["entries"]) if calendar else []
    return [clock(start) for start, end in candidates(date, svc, pro) if not conflicts(entries, start, end)]


def create_booking(data, photo=""):
    svc, pro = entities(data.service, data.professional, data.date)
    span = next((pair for pair in candidates(data.date, svc, pro) if clock(pair[0]) == data.time), None)
    if not span:
        raise HTTPException(409, "Horário indisponível.")
    conf = settings()["deposit"]
    signal = min(svc["price"], conf["value"] if conf["kind"] == "fixed" else
                 svc["price"] * conf["value"] // 100)
    payable = (conf["required"] or (conf["optional"] and data.optionalSignal)) and signal > 0
    token = secrets.token_urlsafe(32)
    entry = {
        "id": secrets.token_hex(12), "token": digest(token), "start": span[0], "end": span[1],
        "time": data.time, "date": data.date.isoformat(), "professional": data.professional,
        "professionalName": pro["name"], "service": data.service, "serviceName": svc["name"],
        "name": data.name, "phone": re.sub(r"\D", "", data.phone), "notes": data.notes,
        "price": svc["price"], "signal": signal if payable else 0, "paid": 0,
        "status": "aguardando_sinal" if payable else "pendente",
        "expires": min((now() + timedelta(minutes=conf["minutes"])).timestamp(),
                       starts(data.date.isoformat(), data.time).timestamp()) if payable else None,
        "proof": "", "photo": photo, "demo": DEMO, "reschedule": "",
        "pix": "" if DEMO or not payable else conf["pix"], "instructions": "" if DEMO or not payable else conf["instructions"],
    }
    if not 10 <= len(entry["phone"]) <= 15:
        raise HTTPException(422, "Informe um número de WhatsApp válido.")
    def add(entries):
        if conflicts(entries, *span):
            raise HTTPException(409, "Este horário acabou de ser ocupado.")
        return [*entries, entry], token
    change_calendar(data.professional, entry["date"], add)
    return {"token": token, **present(entry)}


def present(entry):
    return {key: value for key, value in entry.items() if key not in {"token", "phone", "notes", "photo", "proof", "pix", "instructions"}}


@app.post("/api/bookings", status_code=201)
def submit_booking(data: Booking, request: Request):
    rate_limit(digest("booking:" + request.client.host), now(), 40)
    return create_booking(data)


def lookup(token):
    if len(token) != 43:
        raise HTTPException(404, "Reserva não encontrada.")
    hashed = digest(token)
    calendar = db.calendars.find_one({"entries.token": hashed})
    if calendar:
        for entry in active_entries(calendar["entries"]):
            if entry.get("token") == hashed and visible_booking(entry):
                return entry
    raise HTTPException(404, "Reserva não encontrada.")


@app.get("/api/bookings/{token}")
def read_booking(token: str):
    record = lookup(token)
    result = present(record)
    if record["status"] == "aguardando_sinal":
        conf = settings()["deposit"]
        result["pix"] = "" if DEMO else record.get("pix", conf["pix"])
        result["instructions"] = "Envie uma imagem ilustrativa, sem dados pessoais." if DEMO else record.get("instructions", conf["instructions"])
    return result


def change_entry(record, transform):
    def change(entries):
        for index, entry in enumerate(entries):
            if entry["id"] == record["id"] and ("token" not in record or entry.get("token") == record["token"]):
                entries[index] = transform(entry)
                return entries, present(entries[index])
        raise HTTPException(404, "Reserva não encontrada.")
    return change_calendar(record["professional"], record["date"], change)


def change_customer_booking(token, transform):
    record = lookup(token)
    for _ in range(3):
        try:
            return change_entry(record, transform)
        except HTTPException as error:
            if error.status_code != 404:
                raise
            updated = lookup(token)
            if (updated["professional"], updated["date"]) == (record["professional"], record["date"]):
                raise
            record = updated
    raise HTTPException(409, "A reserva mudou. Atualize a consulta e tente novamente.")


class Reschedule(Model):
    preference: Name


def customer_change(entry, update):
    if entry["status"] not in {"pendente", "confirmado", "aguardando_sinal", "em_analise"}:
        raise HTTPException(409, "A reserva não pode ser alterada.")
    if starts(entry["date"], entry["time"]) - now() < timedelta(hours=settings()["cancelHours"]):
        raise HTTPException(409, "Prazo para alterações encerrado.")
    return {**entry, **update}


@app.post("/api/bookings/{token}/cancel")
def cancel(token: str):
    return change_customer_booking(token, lambda entry: customer_change(entry, {"status": "cancelado"}))


@app.post("/api/bookings/{token}/reschedule")
def reschedule(token: str, data: Reschedule):
    return change_customer_booking(token, lambda entry: customer_change(entry, {"reschedule": data.preference}))


def store_image(upload: UploadFile, public=False):
    content = upload.file.read(8 * 1024 * 1024 + 1)
    if len(content) > 8 * 1024 * 1024:
        raise HTTPException(413, "O limite da imagem é 8 MB.")

    def encode(image, quality):
        output = io.BytesIO()
        image.save(output, "WEBP", quality=quality, method=4)
        return output.getvalue()

    derived = {}
    try:
        with Image.open(io.BytesIO(content), formats=["PNG", "JPEG", "WEBP"]) as original:
            if original.width * original.height > 15000000:
                raise HTTPException(413, "Resolução da imagem acima do limite.")
            if getattr(original, "is_animated", False):
                raise HTTPException(422, "Envie uma imagem estática.")
            mode = "RGBA" if "A" in original.getbands() or "transparency" in original.info else "RGB"
            image = ImageOps.exif_transpose(original).convert(mode)
            image.thumbnail((1600, 1600))
            full = encode(image, 82 if public else 88)
            if public:
                for label, size, quality in (("medium", 960, 79), ("thumbnail", 480, 76)):
                    if max(image.size) > size:
                        image.thumbnail((size, size))
                        derived[label] = encode(image, quality)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise HTTPException(422, "Envie uma imagem JPEG, PNG ou WebP válida.") from None

    stored = {}
    try:
        for label, variant in derived.items():
            stored[label] = files.put(variant, public=True)
        return files.put(full, public=public, **stored)
    except PyMongoError:
        for item in stored.values():
            files.delete(item)
        raise


@app.post("/api/admin/media", dependencies=[Depends(admin)], status_code=201)
def upload_public(file: UploadFile = File()):
    return {"url": f"/api/media/{store_image(file, public=True)}"}


@app.get("/api/media/{item}")
def media(item: str, request: Request, thumb: bool = False, size: Literal["480", "960"] | None = None):
    if not ObjectId.is_valid(item):
        raise HTTPException(404)
    image = files.find_one({"_id": ObjectId(item), "public": True})
    if not image:
        raise HTTPException(404)
    variant = "thumbnail" if thumb or size == "480" else "medium" if size == "960" else None
    if variant and (variant_id := getattr(image, variant, None)):
        image = files.get(variant_id)
    tag = f'"{image._id}"'
    headers = {"ETag": tag, "Cache-Control": "public, max-age=31536000, immutable"}
    if tag in [part.strip() for part in request.headers.get("if-none-match", "").split(",")]:
        return Response(status_code=304, headers=headers)
    return Response(image.read(), media_type="image/webp", headers=headers)


@app.get("/api/admin/media/{item}", dependencies=[Depends(admin)])
def private_media(item: str):
    if not ObjectId.is_valid(item):
        raise HTTPException(404)
    image = files.find_one({"_id": ObjectId(item), "public": False})
    if not image:
        raise HTTPException(404)
    return Response(image.read(), media_type="image/webp")


@app.post("/api/bookings/{token}/{kind}")
def upload_booking(token: str, kind: Literal["inspiration", "proof"], file: UploadFile = File()):
    lookup(token)
    item = store_image(file)
    def attach(entry):
        if kind == "proof" and entry["status"] == "aguardando_sinal":
            return {**entry, "proof": str(item), "status": "em_analise"}
        if kind == "inspiration" and entry["status"] in {"pendente", "aguardando_sinal", "confirmado"} and not entry["photo"]:
            return {**entry, "photo": str(item)}
        raise HTTPException(409, "Esta reserva não aceita o envio.")
    try:
        return change_customer_booking(token, attach)
    except HTTPException:
        files.delete(item)
        raise


@app.post("/api/admin/bookings", dependencies=[Depends(admin)], status_code=201)
def manual_booking(data: Booking):
    return create_booking(data)


@app.post("/api/admin/blocks", dependencies=[Depends(admin)])
def add_block(data: Block):
    start, end = minute(data.start), minute(data.end)
    if start >= end or not db.team.find_one({"_id": data.professional, **demo_record_filter()}):
        raise HTTPException(422, "Confira a profissional e o período.")
    def add(entries):
        if conflicts(entries, start, end):
            raise HTTPException(409, "Já existe um compromisso no período.")
        block = {"id": secrets.token_hex(12), "start": start, "end": end, "time": data.start,
                 "date": data.date.isoformat(), "professional": data.professional,
                 "name": data.name, "status": "bloqueado", "demo": DEMO}
        return [*entries, block], block
    return change_calendar(data.professional, data.date.isoformat(), add)


class Move(Model):
    time: Clock
    date: CalendarDate | None = None
    professional: IDENT | None = None


MOVABLE = {"pendente", "confirmado", "aguardando_sinal", "em_analise"}


def movable_entry(entries, item):
    for entry in active_entries(entries):
        if entry["id"] == item and visible_booking(entry):
            if entry["status"] not in MOVABLE or not entry.get("service"):
                raise HTTPException(409, "A reserva não pode ser reagendada neste estado.")
            return entry
    raise HTTPException(404, "Reserva não encontrada nesta agenda. Atualize a lista.")


def move_options(entry, entries, professional, day, session=None):
    service, person = entities(entry["service"], professional, day, session=session)
    occupied = [other for other in active_entries(entries) if other["id"] != entry["id"]]
    return [(start, end) for start, end in candidates(day, service, person)
            if not conflicts(occupied, start, end)], person


@app.get("/api/admin/bookings/{professional}/{day}/{item}/move", dependencies=[Depends(admin)])
def move_slots(professional: IDENT, day: date, item: IDENT, target_date: date, target_professional: IDENT):
    source_key = calendar_key(professional, day)
    target_key = calendar_key(target_professional, target_date)
    source = db.calendars.find_one({"_id": source_key})
    entry = movable_entry(source["entries"] if source else [], item)
    target = source if source_key == target_key else db.calendars.find_one({"_id": target_key})
    options, _ = move_options(entry, target["entries"] if target else [], target_professional, target_date)
    return [clock(start) for start, _ in options]


@app.post("/api/admin/bookings/{professional}/{day}/{item}/move", dependencies=[Depends(admin)])
def move_booking(professional: IDENT, day: date, item: IDENT, data: Move):
    target_day = data.date or day
    target_person = data.professional or professional
    source_key = calendar_key(professional, day)
    target_key = calendar_key(target_person, target_day)

    def relocate(entry, destination, session=None):
        options, person = move_options(entry, destination, target_person, target_day, session)
        span = next((pair for pair in options if clock(pair[0]) == data.time), None)
        if not span:
            raise HTTPException(409, "Horário indisponível. Consulte novamente.")
        updated = {**entry, "date": target_day.isoformat(), "professional": target_person,
                   "professionalName": person["name"], "time": data.time,
                   "start": span[0], "end": span[1], "reschedule": ""}
        if updated["status"] == "aguardando_sinal":
            updated["expires"] = min(updated["expires"], starts(updated["date"], data.time).timestamp())
        return updated

    if source_key == target_key:
        def move(entries):
            updated = relocate(movable_entry(entries, item), entries)
            return [updated if entry["id"] == item else entry for entry in entries], present(updated)
        return change_calendar(professional, day.isoformat(), move)

    # Pre-create the destination document so competing first writes use the same
    # calendar version. The reservation itself moves only inside the transaction.
    try:
        db.calendars.update_one({"_id": target_key}, {"$setOnInsert": {
            "date": target_day.isoformat(), "professional": target_person, "entries": [], "version": 0,
        }}, upsert=True)
    except DuplicateKeyError:
        pass

    def transfer(session):
        source = db.calendars.find_one({"_id": source_key}, session=session)
        entry = movable_entry(source["entries"] if source else [], item)
        target = db.calendars.find_one({"_id": target_key}, session=session)
        source_entries = active_entries(source["entries"])
        target_entries = active_entries(target["entries"])
        updated = relocate(entry, target_entries, session)
        for key, entries in (
            (source_key, [row for row in source_entries if row["id"] != item]),
            (target_key, [*target_entries, updated]),
        ):
            db.calendars.update_one({"_id": key}, {"$set": {"entries": entries}, "$inc": {"version": 1}},
                                    session=session)
        return present(updated)

    try:
        with client.start_session() as session:
            return session.with_transaction(transfer, read_concern=ReadConcern("snapshot"),
                                            write_concern=WriteConcern("majority"))
    except (OperationFailure, ConnectionFailure) as error:
        if getattr(error, "code", None) == 20:
            raise HTTPException(503, "Reagendar entre agendas requer MongoDB Atlas ou um replica set.") from None
        raise


class Status(Model):
    status: Literal["confirmado", "concluido", "cancelado"]


TRANSITIONS = {
    "pendente": {"confirmado", "cancelado"},
    "confirmado": {"concluido", "cancelado"},
    "aguardando_sinal": {"cancelado"},
    "em_analise": {"confirmado", "cancelado"},
    "bloqueado": {"cancelado"},
}


@app.patch("/api/admin/bookings/{professional}/{day}/{item}", dependencies=[Depends(admin)])
def update_booking(professional: IDENT, day: date, item: IDENT, data: Status):
    def update(entry):
        if not visible_booking(entry) or data.status not in TRANSITIONS.get(entry["status"], set()):
            raise HTTPException(409, "Mudança de status indisponível.")
        amount = entry.get("paid", 0)
        if entry["status"] == "em_analise" and data.status == "confirmado":
            amount = entry["signal"]
        return {**entry, "status": data.status, "paid": amount}
    return change_entry({"id": item, "date": day.isoformat(), "professional": professional}, update)


def period(start, end):
    if not start <= end <= start + timedelta(days=366):
        raise HTTPException(422, "Selecione um período de até 367 dias.")
    return {"$gte": start.isoformat(), "$lte": end.isoformat()}


def bookings(start, end, professional=None):
    query = {"date": period(start, end)}
    if professional:
        query["professional"] = professional
    rows = [{key: value for key, value in entry.items() if key not in {"token", "pix", "instructions"}}
            for record in db.calendars.find(query).sort("date", 1) for entry in active_entries(record["entries"])
            if visible_booking(entry)]
    return sorted(rows, key=lambda row: (row["date"], row["start"]))


@app.get("/api/admin/bookings", dependencies=[Depends(admin)])
def list_bookings(start: date, end: date, professional: IDENT | None = None, page: int = 0):
    rows = bookings(start, end, professional)
    offset = max(page, 0) * 60
    return {"total": len(rows), "items": rows[offset:offset + 60]}


def reports(start, end, professional=None):
    rows = bookings(start, end, professional)
    expenses = list(db.expenses.find({"date": period(start, end), **demo_record_filter()}, {"_id": 0}))
    by_day, by_professional = {}, {}
    income = 0
    for row in rows:
        amount = row.get("price", 0) if row["status"] == "concluido" else row.get("paid", 0)
        if amount:
            income += amount
            by_day[row["date"]] = by_day.get(row["date"], 0) + amount
            name = row.get("professionalName", "")
            by_professional[name] = by_professional.get(name, 0) + amount
    outgo = sum(row["amount"] for row in expenses)
    today = datetime.now(ZONE).date().isoformat()
    return {"income": income, "expenses": outgo, "profit": income - outgo,
            "signals": sum(row.get("paid", 0) for row in rows),
            "pending": sum(row.get("signal", 0) for row in rows if row["status"] in {"em_analise", "aguardando_sinal"}),
            "today": sum(row["date"] == today and row["status"] not in {"cancelado", "expirado", "bloqueado"} for row in rows),
            "counts": {state: sum(row["status"] == state for row in rows)
                       for state in ("pendente", "confirmado", "concluido", "em_analise", "aguardando_sinal")},
            "byDay": by_day, "byProfessional": by_professional}


@app.get("/api/admin/reports", dependencies=[Depends(admin)])
def finance(start: date, end: date, professional: IDENT | None = None):
    return reports(start, end, professional)


def csv_response(name, rows):
    stream = io.StringIO()
    writer = csv.writer(stream)
    for row in rows:
        writer.writerow(["'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r", "\n"))
                         else value for value in row])
    return Response("\ufeff" + stream.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


@app.get("/api/admin/finance.csv", dependencies=[Depends(admin)])
def finance_export(start: date, end: date, professional: IDENT | None = None):
    result = reports(start, end, professional)
    return csv_response("financeiro", [["Data", "Receita em centavos"], *result["byDay"].items(),
                                        ["Despesas", result["expenses"]], ["Lucro", result["profit"]]])


@app.get("/api/admin/clients.csv", dependencies=[Depends(admin)])
def client_export(start: date, end: date):
    return csv_response("clientes", [["Nome", "WhatsApp", "Data", "Serviço", "Situação"], *(
        [row["name"], row["phone"], row["date"], row["serviceName"], row["status"]]
        for row in bookings(start, end) if row.get("phone")
    )])


@app.delete("/api/admin/clients/{phone}", dependencies=[Depends(admin)])
def delete_client(phone: Annotated[str, StringConstraints(pattern=r"^\d{10,15}$")]):
    match = {"phone": phone, **demo_record_filter()}
    query = {"entries": {"$elemMatch": match}}
    while (record := db.calendars.find_one(query)) is not None:
        def anonymize(entries):
            output, assets = [], []
            for entry in entries:
                if entry.get("phone") == phone and visible_booking(entry):
                    assets.extend(entry.get(key) for key in ("photo", "proof"))
                    entry = {**entry, "name": "Cliente anonimizada", "phone": "", "notes": "",
                             "reschedule": "", "photo": "", "proof": ""}
                    entry.pop("token", None)
                output.append(entry)
            return output, assets
        assets = change_calendar(record["professional"], record["date"], anonymize)
        for asset in filter(None, assets):
            files.delete(ObjectId(asset))
    db.clients.delete_many({"phone": phone, **demo_record_filter()})
    return {"ok": True}


class Cleanup(Model):
    confirmation: Literal["LIMPAR DEMONSTRAÇÃO"]


@app.post("/api/admin/demo/cleanup", dependencies=[Depends(admin)])
def cleanup_demo(data: Cleanup):
    while (record := db.calendars.find_one({"entries.demo": True})) is not None:
        def remove_demo(entries):
            assets = [entry.get(key) for entry in entries if entry["demo"] for key in ("photo", "proof")]
            return [entry for entry in entries if not entry["demo"]], assets
        assets = change_calendar(record["professional"], record["date"], remove_demo)
        for asset in filter(None, assets):
            files.delete(ObjectId(asset))
    for kind in MODELS:
        db[kind].delete_many({"demo": True})
    return {"ok": True}


@app.get("/manifest.webmanifest")
def manifest():
    conf = settings()
    name = "Josy Charrine – Nail Designer" if is_josy(conf["name"]) else f"Esmalteria {conf['name']}"
    return JSONResponse({"name": name, "short_name": conf["name"][:24],
                         "id": "/", "start_url": "/", "scope": "/", "display": "standalone",
                         "lang": "pt-BR", "background_color": conf["colors"]["bg"],
                         "theme_color": conf["colors"]["bg"], "icons": [
                             {"src": f"/app-icon/{size}.png" if conf["icon"].startswith("/api/media/") else f"/icon-{size}.png",
                              "sizes": f"{size}x{size}"} for size in (192, 512)]},
                        media_type="application/manifest+json", headers={"Cache-Control": "no-cache"})


@app.get("/app-icon/{size}.png")
def custom_icon(size: int):
    if size not in {192, 512}:
        raise HTTPException(404)
    configured = settings()["icon"]
    image_file = files.find_one({"_id": ObjectId(configured.rsplit("/", 1)[-1]), "public": True}) if configured.startswith("/api/media/") else None
    if not image_file:
        return FileResponse(f"{ROOT}/icon-{size}.png", headers={"Cache-Control": "no-cache"})
    with Image.open(io.BytesIO(image_file.read())) as image:
        output = io.BytesIO()
        ImageOps.fit(image, (size, size)).save(output, "PNG")
    return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control": "no-cache"})


if os.path.isdir(ROOT):
    app.mount("/assets", StaticFiles(directory=f"{ROOT}/assets"), name="assets")
    app.mount("/images", StaticFiles(directory=f"{ROOT}/images"), name="images")


@app.get("/{path:path}")
def frontend(path: str):
    if path.startswith("api/") or not os.path.isfile(f"{ROOT}/index.html"):
        raise HTTPException(404)
    if path in {"sw.js", "offline.html", "icon-192.png", "icon-512.png"}:
        return FileResponse(f"{ROOT}/{path}", headers={"Cache-Control": "no-cache"})
    return FileResponse(f"{ROOT}/index.html", headers={"Cache-Control": "no-cache"})
