"""Provider adapter. Anything OpenAI-compatible (the mocks, real providers) goes through HttpProvider.
Tests can swap in a fake with the same complete() signature."""
import httpx


class OpenStream:
    """An upstream SSE response whose first line has already been read (so failover was still possible)."""

    def __init__(self, response: httpx.Response, lines, first: str):
        self.response, self.lines, self.first = response, lines, first

    async def aclose(self):
        await self.response.aclose()


class ProviderError(Exception):
    def __init__(self, message, status: int | None = None):
        super().__init__(message)
        self.status = status  # None = timeout / connection error


class HttpProvider:
    def __init__(self, name: str, base_url: str, api_key: str, client: httpx.AsyncClient):
        self.name, self.base_url, self.api_key, self.client = name, base_url.rstrip("/"), api_key, client

    async def complete(self, model: str, body: dict) -> dict:
        payload = {**body, "model": model, "stream": False}
        try:
            r = await self.client.post(f"{self.base_url}/chat/completions", json=payload,
                                       headers={"Authorization": f"Bearer {self.api_key}"})
        except httpx.HTTPError as e:
            raise ProviderError(f"{self.name}: {type(e).__name__}") from e
        if r.status_code != 200:
            # Never echo provider bodies to callers: they may include secrets.
            raise ProviderError(f"{self.name}: HTTP {r.status_code}", r.status_code)
        return r.json()

    async def open_stream(self, model: str, body: dict) -> OpenStream:
        """Connect and wait for the first SSE line. Raises ProviderError if that fails (caller may fail over)."""
        payload = {**body, "model": model, "stream": True,
                   "stream_options": {**(body.get("stream_options") or {}), "include_usage": True}}
        req = self.client.build_request("POST", f"{self.base_url}/chat/completions", json=payload,
                                        headers={"Authorization": f"Bearer {self.api_key}"})
        try:
            r = await self.client.send(req, stream=True)
        except httpx.HTTPError as e:
            raise ProviderError(f"{self.name}: {type(e).__name__}") from e
        if r.status_code != 200:
            await r.aclose()
            raise ProviderError(f"{self.name}: HTTP {r.status_code}", r.status_code)
        lines = r.aiter_lines()
        try:
            async for line in lines:
                if line:  # skip leading blank lines
                    return OpenStream(r, lines, line)
        except httpx.HTTPError as e:
            await r.aclose()
            raise ProviderError(f"{self.name}: {type(e).__name__}") from e
        await r.aclose()
        raise ProviderError(f"{self.name}: empty stream")


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=3.0),
                             limits=httpx.Limits(max_connections=200, max_keepalive_connections=50))
