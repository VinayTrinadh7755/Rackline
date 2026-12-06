from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import JSON, DateTime, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from rackline.db import Base


class UTCDateTime(TypeDecorator):
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("A timezone-aware timestamp is required")
        return value.astimezone(UTC)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


def now():
    return datetime.now(UTC)


class Carrier(Base):
    __tablename__ = "carrier"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(unique=True)
    scac: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    active_from: Mapped[date]
    active_to: Mapped[date | None]


class Product(Base):
    __tablename__ = "product"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    is_renewable: Mapped[bool]
    ci_gco2e_per_mj: Mapped[Decimal] = mapped_column(Numeric(8, 3))


class Terminal(Base):
    __tablename__ = "terminal"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    city: Mapped[str]
    state: Mapped[str]


class Contract(Base):
    __tablename__ = "contract"
    __table_args__ = (UniqueConstraint("carrier_id", "product_id", "valid_from"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    carrier_id: Mapped[int] = mapped_column(ForeignKey("carrier.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id"))
    rate_per_gallon: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    tolerance_pct: Mapped[Decimal] = mapped_column(Numeric(8, 6))
    valid_from: Mapped[date]
    valid_to: Mapped[date | None]


class Document(Base):
    __tablename__ = "document"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str]
    sha256: Mapped[str] = mapped_column(unique=True)
    doc_type: Mapped[str]
    status: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class Extraction(Base):
    __tablename__ = "extraction"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("document.id"))
    provider: Mapped[str]
    model: Mapped[str]
    fields_json: Mapped[dict] = mapped_column(JSON)
    confidence_json: Mapped[dict] = mapped_column(JSON)
    latency_ms: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class Load(Base):
    __tablename__ = "load"

    id: Mapped[int] = mapped_column(primary_key=True)
    bol_number: Mapped[str] = mapped_column(unique=True, index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("document.id"), unique=True)
    extraction_id: Mapped[int] = mapped_column(ForeignKey("extraction.id"))
    terminal_id: Mapped[int] = mapped_column(ForeignKey("terminal.id"))
    carrier_id: Mapped[int] = mapped_column(ForeignKey("carrier.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("product.id"))
    gross_gallons: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    net_gallons: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    temperature_f: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    load_date: Mapped[date]
    accepted_by: Mapped[str]


class Invoice(Base):
    __tablename__ = "invoice"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_number: Mapped[str] = mapped_column(unique=True)
    carrier_id: Mapped[int] = mapped_column(ForeignKey("carrier.id"))
    period_start: Mapped[date]
    period_end: Mapped[date]
    total_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2))


class InvoiceLine(Base):
    __tablename__ = "invoice_line"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoice.id"), index=True)
    bol_number: Mapped[str] = mapped_column(index=True)
    claimed_gallons: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    claimed_rate: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    claimed_amount: Mapped[Decimal] = mapped_column(Numeric(16, 2))
    load_id: Mapped[int | None] = mapped_column(ForeignKey("load.id"))
    disposition: Mapped[str]


class RuleResult(Base):
    __tablename__ = "rule_result"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_line_id: Mapped[int] = mapped_column(ForeignKey("invoice_line.id"), index=True)
    rule_code: Mapped[str]
    status: Mapped[str]
    severity: Mapped[str]
    expected: Mapped[str | None]
    actual: Mapped[str | None]
    delta: Mapped[str | None]
    message: Mapped[str]


class ExceptionItem(Base):
    __tablename__ = "exception_item"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_line_id: Mapped[int] = mapped_column(ForeignKey("invoice_line.id"), unique=True)
    state: Mapped[str]
    note: Mapped[str | None]
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class VoiceNote(Base):
    __tablename__ = "voice_note"

    id: Mapped[int] = mapped_column(primary_key=True)
    audio_filename: Mapped[str] = mapped_column(unique=True)
    transcript: Mapped[str]
    bol_number: Mapped[str | None] = mapped_column(index=True)
    load_id: Mapped[int | None] = mapped_column(ForeignKey("load.id"))
    intent: Mapped[str]


class AuditEvent(Base):
    __tablename__ = "audit_event"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str]
    action: Mapped[str]
    entity_type: Mapped[str]
    entity_id: Mapped[int]
    before_json: Mapped[dict | None] = mapped_column(JSON)
    after_json: Mapped[dict | None] = mapped_column(JSON)
    at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
