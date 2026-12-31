"""Database tables. Each class below is one table."""
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import JSON, DateTime, ForeignKey, Numeric, String, Text, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .config import DATABASE_URL

IS_SQLITE = DATABASE_URL.startswith("sqlite")
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"check_same_thread": False} if IS_SQLITE else {},
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Product(Base):
    """One saree. `status` controls what is allowed to happen next."""
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(64), unique=True)
    category: Mapped[str] = mapped_column(String(100))
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    # DRAFT -> NEEDS_REVIEW -> APPROVED -> PUBLISHED. Also REJECTED, and FAILED if the AI breaks.
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    title: Mapped[str] = mapped_column(String(200), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)  # colour, fabric, border...
    error: Mapped[str] = mapped_column(Text, default="")
    woo_id: Mapped[int | None]  # the product's id in WooCommerce, once published
    woo_url: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

    images: Mapped[list["Image"]] = relationship(order_by="Image.id", cascade="all, delete-orphan")
    logs: Mapped[list["AuditLog"]] = relationship(order_by="AuditLog.id", cascade="all, delete-orphan")


class Image(Base):
    """A raw photo, or an AI image made from the raw photos."""
    __tablename__ = "images"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # raw, studio, on_model
    filename: Mapped[str] = mapped_column(String(200))
    wp_media_id: Mapped[int | None]  # its id in the WordPress Media Library


class AuditLog(Base):
    """A history of who did what: AI generated, human edited, approved, blocked..."""
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class StoreSettings(Base):
    """Always one row. The password is stored encrypted."""
    __tablename__ = "store_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(Text)
    username: Mapped[str] = mapped_column(String(200))
    password_encrypted: Mapped[str] = mapped_column(Text)


def init_db():
    Base.metadata.create_all(engine)
    # create_all does not touch existing tables, so add columns that are new since Day 1.
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            existing = {c["name"] for c in inspect(conn).get_columns(table.name)}
            for column in table.columns:
                if column.name not in existing:
                    kind = column.type.compile(engine.dialect)
                    conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {kind}'))
    if not IS_SQLITE:
        # Supabase exposes tables through a public API. Row Level Security with
        # no policies closes that door; our backend still works as table owner.
        with engine.begin() as conn:
            for table in Base.metadata.tables:
                conn.execute(text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
