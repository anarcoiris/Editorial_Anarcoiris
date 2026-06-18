"""Utilidades compartidas del pipeline de revisión narrativa."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Literal

SCRIPTS_DIR = Path(__file__).resolve().parent
EDITORIAL_HOME = Path(os.environ.get("EDITORIAL_HOME", SCRIPTS_DIR.parent))
WORKSPACE = Path(os.environ.get("EDITORIAL_WORKSPACE", Path.cwd()))
ROOT = WORKSPACE
DEFAULT_CONTENT_DIR = WORKSPACE / "content"
PROMPTS_DIR = EDITORIAL_HOME / "prompts"

Provider = Literal["openai", "ollama"]

PROVIDER_DIRS: dict[Provider, dict[str, Path]] = {
    "openai": {
        "reviews": ROOT / "reviews" / "openai" / "reports",
        "extract": ROOT / "reviews" / "openai" / "extract",
        "report_prefix": "openai",
    },
    "ollama": {
        "reviews": ROOT / "reviews" / "local" / "reports",
        "extract": ROOT / "reviews" / "local" / "extract",
        "report_prefix": "ollama",
    },
}

# Rutas legacy (deprecadas; scripts usan PROVIDER_DIRS)
DEFAULT_REVIEWS_DIR = PROVIDER_DIRS["openai"]["reviews"]
DEFAULT_EXTRACT_DIR = PROVIDER_DIRS["openai"]["extract"]

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None  # type: ignore

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None  # type: ignore[assignment,misc]


def load_env() -> None:
    for env_path in (WORKSPACE / ".env", SCRIPTS_DIR.parent / ".env"):
        if load_dotenv and env_path.exists():
            load_dotenv(env_path)
            return


def provider_dirs(provider: Provider) -> dict[str, Path]:
    return PROVIDER_DIRS[provider]


def get_client(provider: Provider = "openai"):
    if OpenAI is None:
        raise RuntimeError("Instala dependencias: pip install -r scripts/requirements-review.txt")

    if provider == "ollama":
        base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11435/v1")
        api_key = os.getenv("OLLAMA_API_KEY", "ollama")
        return OpenAI(base_url=base_url, api_key=api_key)

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("Define OPENAI_API_KEY en .env o en el entorno")
    return OpenAI(api_key=api_key)


def default_model(provider: Provider, role: str) -> str:
    if provider == "ollama":
        if role == "preprocess":
            return os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
        return os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
    if role == "preprocess":
        return os.getenv("OPENAI_MODEL_PREPROCESS", "gpt-5.4-nano")
    if role == "escalation":
        return os.getenv("OPENAI_MODEL_ESCALATION", "gpt-5.4")
    return os.getenv("OPENAI_MODEL", "gpt-5.4-mini")


def read_prompt(name: str, prompt_dir: Path | None = None) -> str:
    base = prompt_dir or PROMPTS_DIR
    path = base / name
    if not path.exists():
        fallback = PROMPTS_DIR / name
        if fallback.exists():
            return fallback.read_text(encoding="utf-8")
        raise FileNotFoundError(f"Prompt no encontrado: {path}")
    return path.read_text(encoding="utf-8")


def strip_code_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json|markdown)?\s*\n?", "", text)
        text = re.sub(r"\n?```\s*$", "", text)
    return text.strip()


def call_llm_text(
    client,
    *,
    model: str,
    system_prompt: str,
    user_content: str,
    temperature: float = 0.3,
) -> str:
    response = client.chat.completions.create(
        model=model,
        temperature=temperature,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    )
    message = response.choices[0].message.content
    if not message:
        raise RuntimeError("La API devolvió una respuesta vacía")
    return strip_code_fences(message)


# Alias retrocompatible
call_openai_text = call_llm_text


def truncate_for_context(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    half = max_chars // 2
    return (
        text[:half]
        + f"\n\n[… contenido truncado ({len(text) - max_chars} caracteres omitidos) …]\n\n"
        + text[-half:]
    )


def extract_path_for_md(md_path: Path, extract_dir: Path) -> Path:
    return extract_dir / f"{md_path.stem}.json"


def load_extract(md_path: Path, extract_dir: Path) -> dict | None:
    path = extract_path_for_md(md_path, extract_dir)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def count_scene_citations(text: str) -> int:
    patterns = [
        r"Escena\s+\d+[a-z]?",
        r"E\d+[a-z]?",
        r"##\s+[^\n]+",
    ]
    found: set[str] = set()
    for pat in patterns:
        found.update(re.findall(pat, text, flags=re.IGNORECASE))
    return len(found)


def format_extract_brief(data: dict) -> str:
    lines = [
        f"# Extract estructural: {data.get('source_file', '?')}",
        f"Acto: {data.get('act', '?')} | Persona: {data.get('person', '?')}",
        "",
        "## Escenas (índice)",
    ]
    for sc in data.get("scenes", []):
        flags = sc.get("flags_for_review") or []
        flag_str = f" ⚠ {','.join(str(f) for f in flags)}" if flags else ""
        lines.append(
            f"- **{sc.get('id', '?')}** {sc.get('title', '')}: {sc.get('summary', '')}{flag_str}"
        )
    hooks = data.get("cross_act_hooks") or []
    if hooks:
        lines.append("")
        lines.append("## Ganchos inter-acto")
        for h in hooks:
            lines.append(f"- Escena {h.get('scene')}: {h.get('note')}")
    motifs = data.get("temporal_motifs") or []
    if motifs:
        lines.append("")
        lines.append(f"## Motivos temporales: {', '.join(motifs)}")
    return "\n".join(lines)


def flagged_scenes(data: dict) -> list[dict]:
    return [sc for sc in data.get("scenes", []) if sc.get("flags_for_review")]
