"""Tables. Money is NUMERIC (Decimal), never float."""
import uuid
from datetime import datetime
from decimal import Decimal

from pgvector.sqlalchemy import Vector
from sqlalchemy import (BigInteger, Boolean, DateTime, ForeignKey, Index, Integer,
                        Numeric, String, func, text)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMBED_DIM = 384
MONEY = Numeric(20, 10)


class Base(DeclarativeBase):
    pass


class ApiKey(Base):
    __tablename__ = "api_keys"
    id: Mapped[int] = mapped_column(primary_key=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)  # SHA-256 hex
    key_prefix: Mapped[str] = mapped_column(String(24))  # display only
    team: Mapped[str] = mapped_column(String(100), unique=True)
    monthly_budget_usd: Mapped[Decimal] = mapped_column(MONEY)
    requests_per_minute: Mapped[int] = mapped_column(Integer)
    tokens_per_minute: Mapped[int | None] = mapped_column(Integer)
    model_allowlist: Mapped[list] = mapped_column(JSONB)
    cache_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    cache_threshold: Mapped[float | None] = mapped_column(Numeric(4, 3))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Spend(Base):
    """Per key per month. Budget check reads one row: spent + reserved <= budget."""
    __tablename__ = "spend"
    key_id: Mapped[int] = mapped_column(ForeignKey("api_keys.id"), primary_key=True)
    month: Mapped[str] = mapped_column(String(7), primary_key=True)  # 'YYYY-MM'
    spent: Mapped[Decimal] = mapped_column(MONEY, default=0)
    reserved: Mapped[Decimal] = mapped_column(MONEY, default=0)
    prompt_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    completion_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    requests: Mapped[int] = mapped_column(BigInteger, default=0)


class RequestLog(Base):
    __tablename__ = "request_logs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id: Mapped[str] = mapped_column(String(64), index=True)
    key_id: Mapped[int | None] = mapped_column(ForeignKey("api_keys.id"))  # null: unknown key
    requested_model: Mapped[str | None] = mapped_column(String(100))
    resolved_provider: Mapped[str | None] = mapped_column(String(50))
    resolved_model: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(32))
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(MONEY, default=0)
    cache: Mapped[str] = mapped_column(String(8), default="miss")
    fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    route_reason: Mapped[str | None] = mapped_column(String(500))
    retries: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (Index("ix_logs_key_created", "key_id", "created_at"),)


class CacheEntry(Base):
    __tablename__ = "cache_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    key_id: Mapped[int] = mapped_column(ForeignKey("api_keys.id"))
    model: Mapped[str] = mapped_column(String(100))
    params_hash: Mapped[str] = mapped_column(String(64))  # temperature + max_tokens
    prompt_hash: Mapped[str] = mapped_column(String(64))  # exact-match lookup
    embedding = mapped_column(Vector(EMBED_DIM))
    response = mapped_column(JSONB)
    hit_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        Index("ix_cache_exact", "key_id", "model", "params_hash", "prompt_hash"),
        Index("ix_cache_embedding", "embedding", postgresql_using="hnsw",
              postgresql_ops={"embedding": "vector_cosine_ops"}),
    )


class ModelPrice(Base):
    __tablename__ = "model_prices"
    model: Mapped[str] = mapped_column(String(100), primary_key=True)
    input_per_1m: Mapped[Decimal] = mapped_column(MONEY)
    output_per_1m: Mapped[Decimal] = mapped_column(MONEY)


class Provider(Base):
    __tablename__ = "providers"
    name: Mapped[str] = mapped_column(String(50), primary_key=True)
    base_url: Mapped[str] = mapped_column(String(300))
    api_key: Mapped[str] = mapped_column(String(300))  # gateway secret: never expose


class ModelAlias(Base):
    __tablename__ = "model_aliases"
    alias: Mapped[str] = mapped_column(String(50), primary_key=True)
    primary_model: Mapped[str | None] = mapped_column(String(100))
    fallbacks = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    route_by_difficulty = mapped_column(JSONB)  # only for 'auto'


class GatewaySetting(Base):
    __tablename__ = "gateway_settings"
    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value = mapped_column(JSONB)
