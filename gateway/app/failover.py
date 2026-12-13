import asyncio
import random

from .errors import invalid_request, upstream_error
from .providers import HttpProvider, ProviderError


async def call_with_failover(reg, client, breaker, chain, body):
    retry_cfg = reg.settings["retry"]

    max_attempts = retry_cfg["max_attempts"]
    initial_backoff_ms = retry_cfg["initial_backoff_ms"]
    multiplier = retry_cfg["backoff_multiplier"]
    retry_count = 0  # total retries across the whole chain

    for model_index, model in enumerate(chain):
        provider = reg.provider_for_model(model)

        # 1. Skip providers whose circuit is currently open
        if not breaker.allow(provider):
            continue

        base_url, api_key = reg.providers[provider]

        # 2. Retry this model before moving to the next model
        for attempt in range(max_attempts):
            try:
                data = await HttpProvider(provider, base_url, api_key, client).complete(
                    model, body
                )

                # 3. Success: reset provider failures
                breaker.record_success(provider)

                return {
                    "data": data,
                    "provider": provider,
                    "model": model,
                    "fallback": model_index > 0,
                    "retry_count": retry_count,
                }

            except ProviderError as e:
                status = e.status

                # 4. Non-retryable client error (except rate limiting)
                # The caller's request is bad: retrying or switching provider won't help,
                # and it is not the provider's fault, so don't count it on the breaker.
                if status is not None and 400 <= status < 500 and status != 429:
                    raise invalid_request("The provider rejected the request")

                # Stop if we've exhausted our attempts
                if attempt + 1 >= max_attempts:
                    break

                # 5. Calculate exponential backoff + jitter
                delay = (
                        initial_backoff_ms / 1000
                        * multiplier ** attempt
                )

                jitter = random.uniform(0, 0.1)

                retry_count += 1

                await asyncio.sleep(delay + jitter)

        # 6. All attempts for this model failed.
        # Count this as one provider failure and move to the next model.
        breaker.record_failure(provider)

    # 7. No model in the chain succeeded
    raise upstream_error()