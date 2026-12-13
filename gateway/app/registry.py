"""In-memory snapshot of providers, aliases, prices and settings, loaded from Postgres at startup."""
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select

from .models import GatewaySetting, ModelAlias, ModelPrice, Provider


@dataclass
class Registry:
    prices: dict          # model -> (input_per_1m, output_per_1m) as Decimal
    providers: dict       # name -> (base_url, api_key)
    aliases: dict         # alias -> ModelAlias row values
    settings: dict

    def provider_for_model(self, model: str) -> str | None:
        """Convention: '<provider>-<size>' (alpha-small is served by provider alpha)."""
        name = model.split("-", 1)[0]
        return name if name in self.providers else None

    def resolve(self, requested: str):
        """Return (chain, reason). chain = ordered model names; primary first."""
        a = self.aliases.get(requested)
        if a and a["primary_model"]:
            return [a["primary_model"], *a["fallbacks"]], None
        if a and a["route_by_difficulty"]:
            # TODO step 8: classify the prompt. Until then 'auto' behaves like 'fast'.
            fast = self.aliases["fast"]
            return [fast["primary_model"], *fast["fallbacks"]], "auto stub: defaulting to fast (router not built yet)"
        if requested in self.prices and self.provider_for_model(requested):
            return [requested], None
        return None, None


async def load_registry(session) -> Registry:
    prices = {p.model: (p.input_per_1m, p.output_per_1m) for p in (await session.scalars(select(ModelPrice)))}
    providers = {p.name: (p.base_url, p.api_key) for p in (await session.scalars(select(Provider)))}
    aliases = {a.alias: dict(primary_model=a.primary_model, fallbacks=a.fallbacks or [],
                             route_by_difficulty=a.route_by_difficulty)
               for a in (await session.scalars(select(ModelAlias)))}
    settings = {s.key: s.value for s in (await session.scalars(select(GatewaySetting)))}
    return Registry(prices, providers, aliases, settings)


def compute_cost(prices: dict, model: str, prompt_tokens: int, completion_tokens: int) -> Decimal:
    inp, out = prices[model]
    return (Decimal(prompt_tokens) * inp + Decimal(completion_tokens) * out) / Decimal(1_000_000)
