#!/usr/bin/env python3
"""Concatena context/*.md como bloque RAG-lite para inyección en prompts."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
WORKSPACE = Path(__import__("os").environ.get("EDITORIAL_WORKSPACE", Path.cwd()))
sys.path.insert(0, str(SCRIPTS_DIR))

from review_common import truncate_for_context


def build_context(context_dir: Path, max_chars: int = 30_000) -> str:
    if not context_dir.exists():
        return ""
    parts: list[str] = []
    for md in sorted(context_dir.glob("*.md")):
        parts.append(f"### {md.stem}\n\n{md.read_text(encoding='utf-8').strip()}")
    if not parts:
        return ""
    body = "\n\n---\n\n".join(parts)
    return "## Contexto de referencia\n\n" + truncate_for_context(body, max_chars)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Construye contexto RAG-lite")
    parser.add_argument("--context-dir", type=Path, required=True)
    parser.add_argument("--max-chars", type=int, default=30_000)
    parser.add_argument("-o", "--output", type=Path, help="Escribir a archivo (default: stdout)")
    args = parser.parse_args(argv)

    ctx_dir = args.context_dir if args.context_dir.is_absolute() else (WORKSPACE / args.context_dir).resolve()
    text = build_context(ctx_dir, args.max_chars)
    if args.output:
        out = args.output if args.output.is_absolute() else (WORKSPACE / args.output).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
        print(f"→ {out.relative_to(WORKSPACE)}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
