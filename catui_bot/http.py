import json
import logging
from urllib.parse import urlsplit
import aiohttp

log = logging.getLogger("catui")


class RemoteError(RuntimeError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class HTTP:
    def __init__(self, session, github_token=""):
        self.session, self.github_token = session, github_token

    async def json(self, url, *, method="GET", payload=None, headers=None):
        try:
            return await self._json(url, method, payload, headers, self.github_token)
        except RemoteError as exc:
            if exc.status != 401 or method != "GET" or not self.github_token or urlsplit(url).hostname != "api.github.com":
                raise
            # an expired token is refused even for what is public
            log.warning("GitHub refused GITHUB_TOKEN; reading without it. Replace it on Square Cloud.")
            return await self._json(url, method, payload, headers, "")

    async def _json(self, url, method, payload, headers, github_token):
        host = urlsplit(url).hostname
        if urlsplit(url).scheme != "https" or host not in {"api.github.com", "git.eden-emu.dev", "openrouter.ai"}:
            raise RemoteError("Unapproved API host")
        request_headers = {"User-Agent": "catui-bot", "Accept": "application/json"}
        if host == "api.github.com":
            request_headers.update({"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
            if github_token:
                request_headers["Authorization"] = "Bearer " + github_token
        request_headers.update(headers or {})
        async with self.session.request(method, url, json=payload, headers=request_headers, allow_redirects=False,
                                        timeout=aiohttp.ClientTimeout(total=120 if host == "openrouter.ai" else 45)) as response:
            if not 200 <= response.status < 300:
                raise RemoteError(f"{host}: HTTP {response.status}", response.status)
            body = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                body.extend(chunk)
                if len(body) > 4 * 1024 * 1024:
                    raise RemoteError("API response exceeds limit")
            return json.loads(body) if body else {}
