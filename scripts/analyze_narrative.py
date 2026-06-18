#!/usr/bin/env python3
"""
Workflow de revisión narrativa (OpenAI u Ollama).

  python scripts/tex_to_md.py
  python scripts/extract_structure.py [--provider openai|ollama]
  python scripts/analyze_narrative.py [--provider openai|ollama]
  python scripts/analyze_narrative.py --mode cross --provider openai
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from review_common import (
    DEFAULT_CONTENT_DIR,
    Provider,
    ROOT,
    call_llm_text,
    count_scene_citations,
    default_model,
    format_extract_brief,
    flagged_scenes,
    get_client,
    load_env,
    load_extract,
    provider_dirs,
    read_prompt,
    truncate_for_context,
)


def list_content_md(content_dir: Path) -> list[Path]:
    return sorted(p for p in content_dir.glob("*.md") if p.name.lower() != "readme.md")


def build_single_user_message(
    md_path: Path,
    *,
    use_extract: bool,
    max_chars: int,
    extract_dir: Path,
) -> str:
    body = md_path.read_text(encoding="utf-8")
    parts = [f"Archivo: `{md_path.name}`"]

    if use_extract:
        data = load_extract(md_path, extract_dir)
        if data:
            parts.append("\n---\n\n## Brief estructural\n\n" + format_extract_brief(data))

    parts.append("\n---\n\n## Texto completo\n\n" + truncate_for_context(body, max_chars))
    return "\n".join(parts)


def build_cross_user_message(
    md_paths: list[Path],
    *,
    use_extract: bool,
    max_chars_per_file: int,
    extract_dir: Path,
) -> str:
    parts = ["Compara los siguientes actos:\n"]

    for p in md_paths:
        section = [f"# Acto fuente: {p.name}"]

        if use_extract:
            data = load_extract(p, extract_dir)
            if data:
                section.append("\n## Brief estructural\n\n" + format_extract_brief(data))
                flagged = flagged_scenes(data)
                if flagged:
                    section.append("\n## Escenas flagged (texto completo)\n")
                    full = p.read_text(encoding="utf-8")
                    for sc in flagged:
                        title = sc.get("title", "")
                        section.append(f"\n### Escena {sc.get('id', '')} — {title}\n")
                        needle = f"## {title}"
                        idx = full.find(needle)
                        if idx >= 0:
                            section.append(truncate_for_context(full[idx : idx + 4000], 3500))
                        else:
                            section.append(f"_(Resumen: {sc.get('summary')})_")

        if not use_extract or not load_extract(p, extract_dir):
            section.append(
                "\n## Texto\n\n"
                + truncate_for_context(p.read_text(encoding="utf-8"), max_chars_per_file)
            )

        parts.append("\n\n---\n\n".join(section))

    return "\n\n---\n\n".join(parts)


def write_review(out_path: Path, *, result: str, header_lines: list[str]) -> None:
    out_path.write_text("\n".join(header_lines) + "\n\n" + result + "\n", encoding="utf-8")


def analyze_single_file(
    client,
    md_path: Path,
    *,
    provider: Provider,
    report_prefix: str,
    model: str,
    escalation_model: str,
    max_chars: int,
    temperature: float,
    reviews_dir: Path,
    extract_dir: Path,
    use_extract: bool,
    escalate: bool,
    prompt_dir: Path | None = None,
    prompt_name: str = "narrative_analysis.md",
    extra_context: str = "",
) -> Path:
    system = read_prompt(prompt_name, prompt_dir)
    user_msg = build_single_user_message(
        md_path, use_extract=use_extract, max_chars=max_chars, extract_dir=extract_dir
    )
    if extra_context:
        user_msg = extra_context + "\n\n---\n\n" + user_msg

    print(f"Analizando {md_path.name} [{provider}, {model}]…")
    result = call_llm_text(
        client, model=model, system_prompt=system, user_content=user_msg, temperature=temperature
    )

    used_model = model
    if provider == "openai" and escalate and count_scene_citations(result) < 6:
        print(f"  Escalando a {escalation_model}…")
        result = call_llm_text(
            client,
            model=escalation_model,
            system_prompt=system,
            user_content=user_msg,
            temperature=temperature,
        )
        used_model = escalation_model

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_path = reviews_dir / f"{md_path.stem}_{report_prefix}_{stamp}.md"
    write_review(
        out_path,
        result=result,
        header_lines=[
            "<!-- Generado por analyze_narrative.py -->",
            f"<!-- Proveedor: {provider} -->",
            f"<!-- Fuente: {md_path} -->",
            f"<!-- Modelo: {used_model} -->",
            f"<!-- Fecha UTC: {stamp} -->",
        ],
    )
    print(f"  -> {out_path}")
    return out_path


def analyze_cross_act(
    client,
    md_paths: list[Path],
    *,
    provider: Provider,
    report_prefix: str,
    model: str,
    escalation_model: str,
    max_chars_per_file: int,
    temperature: float,
    reviews_dir: Path,
    extract_dir: Path,
    use_extract: bool,
    escalate: bool,
    prompt_dir: Path | None = None,
    prompt_name: str = "cross_act_consistency.md",
    extra_context: str = "",
    report_basename: str = "cross_act_consistency",
) -> Path:
    system = read_prompt(prompt_name, prompt_dir)
    user_msg = build_cross_user_message(
        md_paths,
        use_extract=use_extract,
        max_chars_per_file=max_chars_per_file,
        extract_dir=extract_dir,
    )
    if extra_context:
        user_msg = extra_context + "\n\n---\n\n" + user_msg

    print(f"Análisis cruzado [{provider}, {model}]…")
    result = call_llm_text(
        client, model=model, system_prompt=system, user_content=user_msg, temperature=temperature
    )

    used_model = model
    if provider == "openai" and escalate and count_scene_citations(result) < 6:
        print(f"  Escalando a {escalation_model}…")
        result = call_llm_text(
            client,
            model=escalation_model,
            system_prompt=system,
            user_content=user_msg,
            temperature=temperature,
        )
        used_model = escalation_model

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_path = reviews_dir / f"{report_basename}_{report_prefix}_{stamp}.md"
    write_review(
        out_path,
        result=result,
        header_lines=[
            "<!-- Generado por analyze_narrative.py (modo cross) -->",
            f"<!-- Proveedor: {provider} -->",
            f"<!-- Fuentes: {', '.join(p.name for p in md_paths)} -->",
            f"<!-- Modelo: {used_model} -->",
        ],
    )
    print(f"  -> {out_path}")
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Revisión narrativa")
    parser.add_argument("files", nargs="*", help="Archivos .md (default: actos en content/)")
    parser.add_argument("--provider", choices=("openai", "ollama"), default="openai")
    parser.add_argument("--mode", choices=("single", "cross"), default="single")
    parser.add_argument("--model", default=None)
    parser.add_argument("--escalation-model", default=None)
    parser.add_argument("--max-chars", type=int, default=120_000)
    parser.add_argument("--temperature", type=float, default=0.3)
    parser.add_argument("--content-dir", type=Path, default=DEFAULT_CONTENT_DIR)
    parser.add_argument("--reviews-dir", type=Path, default=None)
    parser.add_argument("--extract-dir", type=Path, default=None)
    parser.add_argument("--preprocess", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--escalate", action="store_true", help="Solo OpenAI: reintento con modelo mayor")
    parser.add_argument("--prompt-dir", type=Path, default=None)
    parser.add_argument("--prompt-single", default="narrative_analysis.md")
    parser.add_argument("--prompt-cross", default="cross_act_consistency.md")
    parser.add_argument("--cross-basename", default="cross_act_consistency")
    parser.add_argument("--extra-context-file", type=Path)
    args = parser.parse_args(argv)

    load_env()
    provider: Provider = args.provider
    dirs = provider_dirs(provider)
    reviews_dir = args.reviews_dir or dirs["reviews"]
    extract_dir = args.extract_dir or dirs["extract"]
    report_prefix = dirs["report_prefix"]

    model = args.model or default_model(provider, "analyze")
    escalation_model = args.escalation_model or default_model("openai", "escalation")

    try:
        client = get_client(provider)
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    reviews_dir.mkdir(parents=True, exist_ok=True)

    if args.files:
        md_files = [Path(f).resolve() for f in args.files]
    else:
        if not args.content_dir.exists():
            print(f"Error: no existe {args.content_dir}", file=sys.stderr)
            return 1
        md_files = list_content_md(args.content_dir)
        if not md_files:
            print(f"Error: no hay .md de acto en {args.content_dir}", file=sys.stderr)
            return 1

    extra = ""
    if args.extra_context_file and args.extra_context_file.exists():
        extra = args.extra_context_file.read_text(encoding="utf-8")

    if args.mode == "cross":
        if len(md_files) < 1:
            print("Error: modo cross requiere al menos 1 archivo", file=sys.stderr)
            return 1
        min_files = 2 if args.cross_basename == "cross_act_consistency" else 1
        if len(md_files) < min_files and len(md_files) == 1:
            md_files = md_files * 2  # consistencia interna: mismo doc dos veces
        per_file = max(20_000, args.max_chars // max(len(md_files), 1))
        analyze_cross_act(
            client,
            md_files,
            provider=provider,
            report_prefix=report_prefix,
            model=model,
            escalation_model=escalation_model,
            max_chars_per_file=per_file,
            temperature=args.temperature,
            reviews_dir=reviews_dir,
            extract_dir=extract_dir,
            use_extract=args.preprocess,
            escalate=args.escalate,
            prompt_dir=args.prompt_dir,
            prompt_name=args.prompt_cross,
            extra_context=extra,
            report_basename=args.cross_basename,
        )
    else:
        for md in md_files:
            analyze_single_file(
                client,
                md,
                provider=provider,
                report_prefix=report_prefix,
                model=model,
                escalation_model=escalation_model,
                max_chars=args.max_chars,
                temperature=args.temperature,
                reviews_dir=reviews_dir,
                extract_dir=extract_dir,
                use_extract=args.preprocess,
                escalate=args.escalate,
                prompt_dir=args.prompt_dir,
                prompt_name=args.prompt_single,
                extra_context=extra,
            )

    print(f"\nListo. Revisa {reviews_dir}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
