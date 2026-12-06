from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable

DEFAULT_BASE_URL = "https://api.x.ai/v1"
DEFAULT_IMAGE_MODEL = "grok-imagine-image-2.0"


class XaiImagineError(RuntimeError):
    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class GeneratedAsset:
    image_bytes: bytes
    model: str
    revised_prompt: str | None = None


HttpPostFn = Callable[[str, dict[str, str], bytes, float], tuple[int, bytes]]


def _default_http_post(
    url: str, headers: dict[str, str], body: bytes, timeout: float
) -> tuple[int, bytes]:
    req = urllib.request.Request(url=url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        payload = exc.read() if exc.fp else b""
        return exc.code, payload
    except urllib.error.URLError as exc:
        raise XaiImagineError(f"Network error calling xAI API: {exc.reason}", status=503) from exc


class XaiImagineClient:
    """Minimal stdlib HTTP client for xAI Grok Imagine 2.0 (/v1/images/generations)."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout_sec: float = 90.0,
        http_post: HttpPostFn | None = None,
    ) -> None:
        self.api_key = (api_key if api_key is not None else os.getenv("XAI_API_KEY", "")).strip()
        self.base_url = (base_url or os.getenv("XAI_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.model = (model or os.getenv("XAI_IMAGE_MODEL") or DEFAULT_IMAGE_MODEL).strip()
        self.timeout_sec = timeout_sec
        self._http_post = http_post or _default_http_post

    def generate(
        self,
        prompt: str,
        *,
        aspect_ratio: str = "1:1",
        resolution: str = "1k",
        quality: str = "auto",
        n: int = 1,
    ) -> list[GeneratedAsset]:
        if not self.api_key:
            raise XaiImagineError(
                "XAI_API_KEY is not set. Export XAI_API_KEY or pass --api-key (get one at https://console.x.ai).",
                status=401,
            )

        payload = {
            "model": self.model,
            "prompt": prompt,
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
            "quality": quality,
            "response_format": "b64_json",
            "n": max(1, min(int(n), 4)),
        }

        status, raw = self._http_post(
            f"{self.base_url}/images/generations",
            {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json.dumps(payload).encode("utf-8"),
            self.timeout_sec,
        )

        try:
            parsed = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            parsed = {"raw": raw.decode("utf-8", errors="replace")}

        if status < 200 or status >= 300:
            detail = "Request failed"
            if isinstance(parsed, dict):
                err = parsed.get("error")
                if isinstance(err, dict) and isinstance(err.get("message"), str):
                    detail = err["message"]
                elif isinstance(parsed.get("message"), str):
                    detail = parsed["message"]
            if status in (401, 403):
                raise XaiImagineError(
                    f"xAI auth error ({status}): {detail}. Check XAI_API_KEY at console.x.ai.",
                    status=status,
                )
            if status == 429:
                raise XaiImagineError(
                    f"xAI rate limit reached (429): {detail}. Retry shortly.",
                    status=429,
                )
            raise XaiImagineError(f"xAI API error ({status}): {detail}", status=status)

        data = parsed.get("data") if isinstance(parsed, dict) else None
        if not isinstance(data, list) or not data:
            raise XaiImagineError("Unexpected empty image payload from xAI API.", status=502)

        results: list[GeneratedAsset] = []
        for entry in data:
            if not isinstance(entry, dict) or not isinstance(entry.get("b64_json"), str):
                continue
            results.append(
                GeneratedAsset(
                    image_bytes=base64.b64decode(entry["b64_json"]),
                    model=self.model,
                    revised_prompt=entry.get("revised_prompt")
                    if isinstance(entry.get("revised_prompt"), str)
                    else None,
                )
            )
        if not results:
            raise XaiImagineError("No decodable b64_json images returned by xAI API.", status=502)
        return results
