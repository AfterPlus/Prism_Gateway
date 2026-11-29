from fastapi import Request
from fastapi.responses import JSONResponse


class PrismError(Exception):
    """Rejection with an OpenAI-shaped body. `log_status` is what lands in request_logs.status."""

    def __init__(self, http_status: int, type_: str, message: str, log_status: str):
        self.http_status, self.type, self.message, self.log_status = http_status, type_, message, log_status

    def body(self):
        return {"error": {"message": self.message, "type": self.type, "code": self.type}}


def authentication_error(msg="Missing or invalid API key"):
    return PrismError(401, "authentication_error", msg, "rejected_auth")


def model_not_allowed(model):
    return PrismError(403, "model_not_allowed", f"Model '{model}' is not allowed for this key", "rejected_allowlist")


def not_found(model):
    return PrismError(404, "not_found_error", f"Unknown model or alias '{model}'", "rejected_model")


def invalid_request(msg):
    return PrismError(400, "invalid_request_error", msg, "rejected_invalid")


def rate_limited(limit):
    return PrismError(429, "rate_limit_exceeded", f"Rate limit of {limit} requests/minute exceeded",
                      "rejected_rate_limit")


def budget_exceeded(budget):
    return PrismError(402, "budget_exceeded",
                      f"Monthly budget of ${format(budget.normalize(), 'f')} exhausted for this key",
                      "rejected_budget")


def upstream_error(msg="All providers failed"):
    return PrismError(502, "upstream_error", msg, "upstream_error")


async def prism_error_handler(_: Request, exc: PrismError):
    return JSONResponse(exc.body(), status_code=exc.http_status)
