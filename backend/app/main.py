"""The API. The React screen calls these addresses."""
import asyncio
import logging
import threading
import time
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from . import agent, images, security, storage, woo
from .config import AI_MODE
from .db import AuditLog, Image, Product, SessionLocal, StoreSettings, init_db

logger = logging.getLogger("saree")
AI_KINDS = ("studio", "on_model")
REVIEWABLE = ("NEEDS_REVIEW", "APPROVED", "REJECTED", "PUBLISHED")
MAX_PHOTO_BYTES = 10 * 1024 * 1024
publish_lock = threading.Lock()  # one publish at a time, so a double click cannot make duplicates


@asynccontextmanager
async def lifespan(app):
    init_db()
    yield


app = FastAPI(title="Saree Catalog Generator", lifespan=lifespan)


@app.middleware("http")
async def require_login(request: Request, call_next):
    """Without APP_PASSWORD (your own laptop) everything is open. With it, log in first."""
    path = request.url.path
    is_open = not path.startswith("/api/") or path in ("/api/health", "/api/login")
    if security.APP_PASSWORD and not is_open and not request.session.get("ok"):
        return JSONResponse({"detail": "Please log in."}, status_code=401)
    return await call_next(request)


# Added after require_login, so it runs before it and request.session is ready.
app.add_middleware(SessionMiddleware, secret_key=security.SECRET_KEY,
                   https_only=security.ON_CLOUD, same_site="strict", max_age=12 * 3600)


def get_db():
    with SessionLocal() as db:
        yield db


def get_product(product_id: int, db: Session) -> Product:
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(404, "Product not found.")
    return product


def log(product: Product, action: str, detail: str = ""):
    product.logs.append(AuditLog(action=action, detail=detail))


def to_json(p: Product) -> dict:
    return {
        "id": p.id, "sku": p.sku, "category": p.category, "price": str(p.price),
        "status": p.status, "title": p.title, "description": p.description,
        "attributes": p.attributes, "error": p.error, "store_url": p.woo_url,
        "images": [{"id": i.id, "kind": i.kind, "url": f"/api/images/{i.id}"} for i in p.images],
        "logs": [{"action": l.action, "detail": l.detail, "at": l.created_at.isoformat()} for l in p.logs],
    }


def raw_photos(product: Product) -> list[bytes]:
    return [storage.load(i.filename) for i in product.images if i.kind == "raw"]


def replace_image(product: Product, kind: str, data: bytes, db: Session):
    """Save the new image and remove the older one of the same kind."""
    old = [i for i in product.images if i.kind == kind]
    product.images.append(Image(kind=kind, filename=storage.save(data)))
    for image in old:
        product.images.remove(image)
    db.commit()
    for image in old:
        storage.delete(image.filename)


@app.get("/api/health")
def health(request: Request):
    logged_in = not security.APP_PASSWORD or bool(request.session.get("ok"))
    return {"ok": True, "ai_mode": AI_MODE, "logged_in": logged_in}


class LoginIn(BaseModel):
    password: str = Field(max_length=200)


@app.post("/api/login")
def login(body: LoginIn, request: Request):
    if not security.password_ok(body.password):
        time.sleep(1)  # slows down password guessing
        raise HTTPException(401, "Wrong password.")
    request.session["ok"] = True
    return {"ok": True}


@app.get("/api/products")
def list_products(db: Session = Depends(get_db)):
    return [to_json(p) for p in db.scalars(select(Product).order_by(Product.id.desc()))]


@app.post("/api/products", status_code=201)
def create_product(
    sku: str = Form(min_length=1, max_length=64),
    category: str = Form(min_length=1, max_length=100),
    price: Decimal = Form(gt=0, max_digits=10, decimal_places=2),
    photos: list[UploadFile] = File(),
    db: Session = Depends(get_db),
):
    if not 1 <= len(photos) <= 4:
        raise HTTPException(400, "Upload 1 to 4 photos.")
    sku, category = sku.strip(), category.strip()
    if not sku or not category:
        raise HTTPException(400, "SKU and category are required.")
    if db.scalar(select(Product).where(Product.sku == sku)):
        raise HTTPException(409, f"SKU {sku} already exists.")

    cleaned = []
    for photo in photos:
        data = photo.file.read(MAX_PHOTO_BYTES + 1)
        if len(data) > MAX_PHOTO_BYTES:
            raise HTTPException(400, "Each photo must be under 10 MB.")
        try:
            cleaned.append(storage.clean_photo(data))
        except storage.BadImage as exc:
            raise HTTPException(400, str(exc)) from exc

    product = Product(sku=sku, category=category, price=price)
    product.images = [Image(kind="raw", filename=storage.save(d)) for d in cleaned]
    log(product, "UPLOADED", f"{len(cleaned)} photo(s)")
    db.add(product)
    try:
        db.commit()
    except IntegrityError as exc:
        raise HTTPException(409, f"SKU {sku} already exists.") from exc
    return to_json(product)


@app.post("/api/products/{product_id}/generate")
def generate(product_id: int, db: Session = Depends(get_db)):
    """Run the AI: description first, then both images.

    Each finished step is saved at once. "Try again" after a failure continues from there,
    so we do not pay twice for the same work."""
    product = get_product(product_id, db)
    if product.status not in ("DRAFT", "FAILED"):
        raise HTTPException(409, "Already generated. Use Regenerate on a single image instead.")
    photos = raw_photos(product)
    try:
        if not product.description:
            result = asyncio.run(agent.describe(photos, product.category))
            product.title = result["copy"]["title"][:200]
            product.description = result["copy"]["description"]
            product.attributes = result["facts"]
            db.commit()
        done = {i.kind for i in product.images}
        for kind in AI_KINDS:
            if kind not in done:
                replace_image(product, kind, images.make_image(kind, photos), db)
        product.status, product.error = "NEEDS_REVIEW", ""
        log(product, "AI_GENERATED", f"mode: {AI_MODE}")
    except Exception as exc:
        logger.exception("Generation failed for product %s", product_id)
        db.rollback()
        product.status, product.error = "FAILED", str(exc)[:500]
        log(product, "AI_FAILED", str(exc)[:500])
    db.commit()
    return to_json(product)


class RegenerateIn(BaseModel):
    note: str = Field("", max_length=300)


@app.post("/api/products/{product_id}/images/{kind}/regenerate")
def regenerate(product_id: int, kind: str, body: RegenerateIn, db: Session = Depends(get_db)):
    """Redo one image only. The product must then be reviewed again."""
    if kind not in AI_KINDS:
        raise HTTPException(400, "Only studio and on_model images can be regenerated.")
    product = get_product(product_id, db)
    if product.status not in REVIEWABLE:
        raise HTTPException(409, "Generate the product first.")
    try:
        data = images.make_image(kind, raw_photos(product), body.note.strip())
    except Exception as exc:
        logger.exception("Regenerate failed for product %s", product_id)
        raise HTTPException(502, f"Image generation failed: {str(exc)[:300]}") from exc
    product.status = "NEEDS_REVIEW"
    log(product, "IMAGE_REGENERATED", f"{kind}. {body.note.strip()}".strip())
    replace_image(product, kind, data, db)
    return to_json(product)


class EditIn(BaseModel):
    title: str = Field(max_length=200)
    description: str = Field(max_length=5000)
    price: Decimal = Field(gt=0, max_digits=10, decimal_places=2)


@app.put("/api/products/{product_id}")
def edit(product_id: int, body: EditIn, db: Session = Depends(get_db)):
    """Save human edits. Editing an approved product sends it back to review."""
    product = get_product(product_id, db)
    if product.status not in REVIEWABLE:
        raise HTTPException(409, "Generate the product first.")
    changed = [f for f in ("title", "description", "price") if getattr(product, f) != getattr(body, f)]
    if changed:
        for field in changed:
            setattr(product, field, getattr(body, field))
        product.status = "NEEDS_REVIEW"
        log(product, "EDITED", ", ".join(changed))
        db.commit()
    return to_json(product)


class DecisionIn(BaseModel):
    approve: bool
    reason: str = Field("", max_length=500)


@app.post("/api/products/{product_id}/decision")
def decide(product_id: int, body: DecisionIn, db: Session = Depends(get_db)):
    """The human approval gate. Publishing only accepts APPROVED."""
    product = get_product(product_id, db)
    if product.status != "NEEDS_REVIEW":
        raise HTTPException(409, "Only a product waiting for review can be approved or rejected.")
    if body.approve:
        kinds = {i.kind for i in product.images}
        missing = [k for k in AI_KINDS if k not in kinds]
        missing += [f for f in ("title", "description") if not getattr(product, f).strip()]
        if missing:
            log(product, "APPROVAL_BLOCKED", "missing: " + ", ".join(missing))
            db.commit()
            raise HTTPException(409, "Cannot approve. Missing: " + ", ".join(missing))
        product.status = "APPROVED"
        log(product, "APPROVED")
    else:
        product.status = "REJECTED"
        log(product, "REJECTED", body.reason.strip())
    db.commit()
    return to_json(product)


@app.get("/api/images/{image_id}")
def show_image(image_id: int, db: Session = Depends(get_db)):
    image = db.get(Image, image_id)
    if not image:
        raise HTTPException(404, "Image not found.")
    return Response(storage.load(image.filename), media_type="image/jpeg")


class SettingsIn(BaseModel):
    url: str = Field(min_length=1, max_length=300)
    username: str = Field(min_length=1, max_length=200)
    password: str = Field("", max_length=200)  # empty = keep the saved one


def settings_json(s: StoreSettings | None) -> dict:
    """The real password never leaves the server, only its last 4 characters."""
    if not s:
        return {"url": "", "username": "", "password_hint": ""}
    return {"url": s.url, "username": s.username,
            "password_hint": "••••••••" + security.decrypt(s.password_encrypted)[-4:]}


def store_client(db: Session) -> woo.WooClient:
    s = db.get(StoreSettings, 1)
    if not s:
        raise HTTPException(409, "Add your store in Settings first.")
    return woo.WooClient(s.url, s.username, security.decrypt(s.password_encrypted))


@app.get("/api/settings")
def read_settings(db: Session = Depends(get_db)):
    return settings_json(db.get(StoreSettings, 1))


@app.put("/api/settings")
def save_settings(body: SettingsIn, db: Session = Depends(get_db)):
    try:
        url = woo.check_url(body.url)
    except woo.WooError as exc:
        raise HTTPException(400, str(exc)) from exc
    s = db.get(StoreSettings, 1)
    password = body.password.strip()
    if not password and (not s or s.url != url):
        # Never send a saved password to a different address.
        raise HTTPException(400, "Enter the application password for this store.")
    if not s:
        s = StoreSettings(id=1)
        db.add(s)
    elif s.url != url:
        # Ids from the old store mean nothing in the new one.
        for product in db.scalars(select(Product)):
            product.woo_id = product.woo_url = None
            if product.status == "PUBLISHED":
                product.status = "APPROVED"
            for image in product.images:
                image.wp_media_id = None
    s.url, s.username = url, body.username.strip()
    if password:
        s.password_encrypted = security.encrypt(password)
    db.commit()
    return settings_json(s)


@app.post("/api/settings/test")
def test_settings(db: Session = Depends(get_db)):
    try:
        with store_client(db) as store:
            return {"message": f"Connected as {store.test()}."}
    except woo.WooError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.post("/api/products/{product_id}/publish")
def publish(product_id: int, db: Session = Depends(get_db)):
    """Send an approved product to WooCommerce: category, images, then the product."""
    with publish_lock:
        product = get_product(product_id, db)
        if product.status != "APPROVED":
            log(product, "PUBLISH_BLOCKED", f"status was {product.status}")
            db.commit()
            raise HTTPException(409, "Only approved products can be published.")
        try:
            with store_client(db) as store:
                category = store.category_id(product.category)
                gallery = sorted((i for i in product.images if i.kind in AI_KINDS),
                                 key=lambda i: AI_KINDS.index(i.kind))
                for image in gallery:
                    if not image.wp_media_id:
                        image.wp_media_id = store.upload_image(
                            storage.load(image.filename), f"{image.kind}-{image.id}.jpg", product.title)
                        db.commit()  # remember it, so a retry does not upload it twice
                saved = store.save_product(product.sku, product.woo_id, {
                    "name": product.title, "type": "simple", "status": "publish", "sku": product.sku,
                    "regular_price": str(product.price),
                    "description": woo.description_html(product.description, product.attributes),
                    "categories": [{"id": category}],
                    "images": [{"id": i.wp_media_id} for i in gallery],
                })
        except woo.WooError as exc:
            log(product, "PUBLISH_FAILED", str(exc))
            db.commit()
            raise HTTPException(502, f"Publishing failed: {exc}") from exc
        action = "UPDATED_IN_STORE" if product.woo_id == saved["id"] else "PUBLISHED"
        product.woo_id, product.woo_url, product.status = saved["id"], saved["permalink"], "PUBLISHED"
        log(product, action, f"WooCommerce product {saved['id']}")
        db.commit()
        return to_json(product)


# On Cloud Run the built React screen sits next to the API. This line must stay last.
SCREEN = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if SCREEN.exists() and security.ON_CLOUD:
    app.mount("/", StaticFiles(directory=SCREEN, html=True))
