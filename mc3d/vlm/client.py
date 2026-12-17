"""Minimal OpenAI-compatible chat client with image input.

Works with local servers (Ollama, vLLM, llama.cpp server, LM Studio) and with
cloud providers that speak the same API. Configure with:
  MC3D_VLM_URL    base URL, default http://localhost:11434/v1 (Ollama)
  MC3D_VLM_MODEL  model name, default qwen2.5vl:7b
  MC3D_VLM_API_KEY  optional key (sent as Bearer)
  MC3D_VLM_STRUCTURED  set to 0 to never send a JSON schema (constrained decoding)
"""

from __future__ import annotations

import base64
import io
import os
from dataclasses import dataclass, field
from typing import Callable

import requests
from PIL import Image

DEFAULT_URL = "http://localhost:11434/v1"
DEFAULT_MODEL = "qwen2.5vl:7b"


def image_part(image: Image.Image | str, max_side: int = 768) -> dict:
    img = Image.open(image) if isinstance(image, str) else image
    img = img.convert("RGB")
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data = base64.b64encode(buf.getvalue()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}}


def text_part(text: str) -> dict:
    return {"type": "text", "text": text}


@dataclass
class VLMClient:
    url: str = field(default_factory=lambda: os.environ.get("MC3D_VLM_URL", DEFAULT_URL))
    model: str = field(default_factory=lambda: os.environ.get("MC3D_VLM_MODEL", DEFAULT_MODEL))
    api_key: str | None = field(default_factory=lambda: os.environ.get("MC3D_VLM_API_KEY"))
    structured: bool = field(
        default_factory=lambda: os.environ.get("MC3D_VLM_STRUCTURED", "1").lower() not in ("0", "false", "no"))
    log: Callable[[str], object] | None = None
    temperature: float = 0.4
    max_tokens: int = 4096
    timeout: float = 600

    def chat(self, messages: list[dict], schema: dict | None = None, name: str = "reply") -> str:
        """Send a chat request. With a JSON schema the server constrains its output to it;
        if the server rejects ``response_format`` the call is retried without it and
        structured output stays off for this client."""
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body = {"model": self.model, "messages": messages, "temperature": self.temperature,
                "max_tokens": self.max_tokens}
        if schema is not None and self.structured:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": name, "schema": schema}}
        url = self.url.rstrip("/") + "/chat/completions"
        resp = requests.post(url, json=body, headers=headers, timeout=self.timeout)
        if resp.status_code in (400, 422, 501) and "response_format" in body:
            self.structured = False
            if self.log:
                self.log(f"[vlm] server rejected structured output (HTTP {resp.status_code}); "
                         "continuing with free-form replies")
            del body["response_format"]
            resp = requests.post(url, json=body, headers=headers, timeout=self.timeout)
        if resp.status_code >= 400:
            raise RuntimeError(f"VLM HTTP {resp.status_code}: {resp.text[:300]}")
        try:
            content = resp.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as e:
            raise RuntimeError(f"unexpected VLM response: {resp.text[:300]}") from e
        if isinstance(content, list):  # some servers return content parts
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        return content or ""
