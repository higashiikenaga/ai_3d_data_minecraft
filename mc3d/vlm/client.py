"""Minimal OpenAI-compatible chat client with image input.

Works with local servers (Ollama, vLLM, llama.cpp server, LM Studio) and with
cloud providers that speak the same API. Configure with:
  MC3D_VLM_URL    base URL, default http://localhost:11434/v1 (Ollama)
  MC3D_VLM_MODEL  model name, default qwen2.5vl:7b
  MC3D_VLM_API_KEY  optional key (sent as Bearer)
"""

from __future__ import annotations

import base64
import io
import os
from dataclasses import dataclass, field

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
    temperature: float = 0.4
    max_tokens: int = 4096
    timeout: float = 600

    def chat(self, messages: list[dict]) -> str:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body = {"model": self.model, "messages": messages, "temperature": self.temperature,
                "max_tokens": self.max_tokens}
        resp = requests.post(self.url.rstrip("/") + "/chat/completions", json=body,
                             headers=headers, timeout=self.timeout)
        if resp.status_code >= 400:
            raise RuntimeError(f"VLM HTTP {resp.status_code}: {resp.text[:300]}")
        try:
            content = resp.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as e:
            raise RuntimeError(f"unexpected VLM response: {resp.text[:300]}") from e
        if isinstance(content, list):  # some servers return content parts
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        return content or ""
