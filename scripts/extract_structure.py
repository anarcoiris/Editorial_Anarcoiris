#!/usr/bin/env python3
"""
Preprocesado estructural (JSON por escena).

Uso:
  python scripts/extract_structure.py
  python scripts/extract_structure.py --provider ollama
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from review_common import (
    DEFAULT_CONTENT_DIR,
    Provider,
    WORKSPACE,
    call_llm_text,
    default_model,
    extract_path_for_md,
    get_client,
    load_env,
    provider_dirs,
    read_prompt,
    truncate_for_context,
)

ROOT = WORKSPACE


def list_content_md(content_dir: Path) -> list[Path]:
    return sorted(p for p in content_dir.glob("*.md") if p.name.lower() != "readme.md")


def extract_file(
    client,
    md_path: Path,
    *,
    model: str,
    max_chars: int,
    extract_dir: Path,
    provider: Provider,
    prompt_dir: Path | None = None,
    prompt_name: str = "extract_structure.md",
    extra_context: str = "",
) -> Path:
    system = read_prompt(prompt_name, prompt_dir)
    body = truncate_for_context(md_path.read_text(encoding="utf-8"), max_chars)
    user_msg = f"Archivo: `{md_path.name}`\n\n"
    if extra_context:
        user_msg += extra_context + "\n\n---\n\n"
    user_msg += body

    print(f"Extrayendo {md_path.name} [{provider}, {model}]…")
    raw = call_llm_text(
        client,
        model=model,
        system_prompt=system,
        user_content=user_msg,
        temperature=0.1,
    )
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"JSON inválido para {md_path.name}: {e}\n{raw[:500]}") from e

    data["_meta"] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "provider": provider,
        "model": model,
        "source": str(md_path.relative_to(ROOT)),
    }

    extract_dir.mkdir(parents=True, exist_ok=True)
    out_path = extract_path_for_md(md_path, extract_dir)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"  -> {out_path}")
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extracción estructural")
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--provider", choices=("openai", "ollama"), default="openai")
    parser.add_argument("--model", default=None)
    parser.add_argument("--max-chars", type=int, default=120_000)
    parser.add_argument("--content-dir", type=Path, default=DEFAULT_CONTENT_DIR)
    parser.add_argument("--extract-dir", type=Path, default=None)
    parser.add_argument("--prompt-dir", type=Path, default=None)
    parser.add_argument("--prompt", default="extract_structure.md")
    parser.add_argument("--extra-context-file", type=Path, help="Markdown RAG a anteponer")
    args = parser.parse_args(argv)

    load_env()
    provider: Provider = args.provider
    dirs = provider_dirs(provider)
    extract_dir = args.extract_dir or dirs["extract"]
    model = args.model or default_model(provider, "preprocess")

    try:
        client = get_client(provider)
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    if args.files:
        md_files = [Path(f).resolve() for f in args.files]
    else:
        if not args.content_dir.exists():
            print(f"Error: no existe {args.content_dir}. Ejecuta tex_to_md.py", file=sys.stderr)
            return 1
        md_files = list_content_md(args.content_dir)
        if not md_files:
            print(f"Error: no hay .md de acto en {args.content_dir}", file=sys.stderr)
            return 1

    extra = ""
    if args.extra_context_file and args.extra_context_file.exists():
        extra = args.extra_context_file.read_text(encoding="utf-8")

    for md in md_files:
        extract_file(
            client,
            md,
            model=model,
            max_chars=args.max_chars,
            extract_dir=extract_dir,
            provider=provider,
            prompt_dir=args.prompt_dir,
            prompt_name=args.prompt,
            extra_context=extra,
        )

    print("\nExtract listo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
