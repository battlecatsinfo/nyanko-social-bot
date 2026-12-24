"""Resilient zero-dependency HTTP client built on urllib."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


class HttpError(RuntimeError):
    """Raised when an HTTP request fails after retries."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        body: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = body
        self.headers = headers or {}


@dataclass
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes
    url: str

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text)


class HttpClient:
    """Lightweight HTTP client with retry and backoff support."""

    def __init__(
        self,
        timeout: float = 15.0,
        max_retries: int = 2,
        backoff_seconds: float = 1.0,
        user_agent: str = DEFAULT_USER_AGENT,
    ) -> None:
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.user_agent = user_agent

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        data: bytes | None = None,
        json_body: Any | None = None,
        timeout: float | None = None,
        retry_on_statuses: tuple[int, ...] = (429, 500, 502, 503, 504),
    ) -> HttpResponse:
        req_headers = {
            "User-Agent": self.user_agent,
            "Accept-Language": "zh-TW,zh;q=0.9,ja;q=0.8,en;q=0.7",
        }
        if headers:
            req_headers.update(headers)

        payload = data
        if json_body is not None:
            payload = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")

        req_timeout = timeout if timeout is not None else self.timeout
        last_error: HttpError | None = None

        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(url, data=payload, headers=req_headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=req_timeout) as resp:
                    resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                    return HttpResponse(
                        status=resp.status,
                        headers=resp_headers,
                        body=resp.read(),
                        url=resp.geturl(),
                    )
            except urllib.error.HTTPError as exc:
                err_body = ""
                try:
                    err_body = exc.read().decode("utf-8", errors="replace")
                except Exception:
                    pass
                err_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
                safe_url = self._redact_url(url)
                last_error = HttpError(
                    f"HTTP {exc.code} for {safe_url}: {exc.reason}",
                    status_code=exc.code,
                    body=err_body,
                    headers=err_headers,
                )
                if exc.code in retry_on_statuses and attempt < self.max_retries:
                    delay = self._compute_retry_delay(exc.code, err_headers, err_body, attempt)
                    time.sleep(delay)
                    continue
                raise last_error from exc
            except urllib.error.URLError as exc:
                safe_url = self._redact_url(url)
                last_error = HttpError(f"Network error for {safe_url}: {exc.reason}")
                if attempt < self.max_retries:
                    time.sleep(self.backoff_seconds * (2**attempt))
                    continue
                raise last_error from exc
            except TimeoutError as exc:
                safe_url = self._redact_url(url)
                last_error = HttpError(f"Timeout for {safe_url}: {exc}")
                if attempt < self.max_retries:
                    time.sleep(self.backoff_seconds * (2**attempt))
                    continue
                raise last_error from exc

        assert last_error is not None
        raise last_error

    @staticmethod
    def _redact_url(url: str) -> str:
        return re.sub(
            r"([?&](?:access_token|token|api_key|key)=)[^&]+",
            r"\1***",
            url,
            flags=re.IGNORECASE,
        )

    def _compute_retry_delay(
        self,
        status_code: int,
        headers: dict[str, str],
        body: str,
        attempt: int,
    ) -> float:
        if status_code == 429:
            retry_after = headers.get("retry-after")
            if retry_after:
                try:
                    return max(0.05, min(float(retry_after), 30.0))
                except ValueError:
                    pass
            try:
                parsed = json.loads(body)
                if isinstance(parsed, dict) and "retry_after" in parsed:
                    return max(0.05, min(float(parsed["retry_after"]), 30.0))
            except Exception:
                pass
        return self.backoff_seconds * (2**attempt)

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> HttpResponse:
        return self.request("GET", url, headers=headers, timeout=timeout)

    def post_json(
        self,
        url: str,
        payload: Any,
        *,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> HttpResponse:
        return self.request("POST", url, headers=headers, json_body=payload, timeout=timeout)
