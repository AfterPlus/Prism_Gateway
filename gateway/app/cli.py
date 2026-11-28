"""`python -m app.cli seed` loads data/*.json into Postgres. Safe to re-run (upserts)."""
import asyncio
import hashlib
import json
import sys
from decimal import Decimal

from sqlalchemy.dialects.postgresql import insert

from .config import settings
from .db import SessionLocal, engine
from .models import ApiKey, GatewaySetting, ModelAlias, ModelPrice, Provider


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _load(name):
    return json.loads((settings.data_dir / name).read_text(encoding="utf-8"))


async def upsert(s, model, rows, pk):
    stmt = insert(model).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=pk, set_={c: stmt.excluded[c] for c in rows[0] if c not in pk})
    await s.execute(stmt)


async def seed():
    # Provider URLs/keys come from env so compose and prod can point at container names.
    overrides = {"alpha": (settings.provider_alpha_url, settings.provider_alpha_key),
                 "beta": (settings.provider_beta_url, settings.provider_beta_key)}
    cfg = _load("gateway_config.sample.json")
    pricing = {k: v for k, v in _load("model_pricing.json").items() if not k.startswith("_")}
    tenants = _load("seed_keys.json")["tenants"]

    async with SessionLocal() as s, s.begin():
        await upsert(s, ModelPrice, [
            dict(model=m, input_per_1m=Decimal(str(p["input_per_1m"])),
                 output_per_1m=Decimal(str(p["output_per_1m"]))) for m, p in pricing.items()], ["model"])
        await upsert(s, Provider, [
            dict(name=p["name"], base_url=overrides.get(p["name"], (p["base_url"], p["api_key"]))[0],
                 api_key=overrides.get(p["name"], (p["base_url"], p["api_key"]))[1])
            for p in cfg["providers"]], ["name"])
        await upsert(s, ModelAlias, [
            dict(alias=a, primary_model=v.get("primary"), fallbacks=v.get("fallbacks", []),
                 route_by_difficulty=v.get("route_by_difficulty"))
            for a, v in cfg["model_aliases"].items()], ["alias"])
        await upsert(s, GatewaySetting, [
            dict(key="retry", value=cfg["retry"]), dict(key="degradation", value={
                k: v for k, v in cfg["degradation"].items() if not k.startswith("_")})], ["key"])
        await upsert(s, ApiKey, [
            dict(key_hash=hash_key(t["virtual_key"]), key_prefix=t["virtual_key"][:24], team=t["team"],
                 monthly_budget_usd=Decimal(str(t["monthly_budget_usd"])),
                 requests_per_minute=t["rate_limit"]["requests_per_minute"],
                 tokens_per_minute=t["rate_limit"].get("tokens_per_minute"),
                 model_allowlist=t["model_allowlist"],
                 cache_enabled=t["semantic_cache"]["enabled"],
                 cache_threshold=t["semantic_cache"].get("similarity_threshold"),
                 status="active") for t in tenants], ["key_hash"])
    await engine.dispose()
    print(f"seeded: {len(tenants)} keys, {len(pricing)} prices, "
          f"{len(cfg['providers'])} providers, {len(cfg['model_aliases'])} aliases")


if __name__ == "__main__":
    if sys.argv[1:] == ["seed"]:
        asyncio.run(seed())
    else:
        sys.exit("usage: python -m app.cli seed")
