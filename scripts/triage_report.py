#!/usr/bin/env python3
"""
Triaje asistido: informe LLM → triage_sugerido.md

  python scripts/triage_report.py
  python scripts/triage_report.py reviews/openai/reports/cross_act_*.md
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from review_common import WORKSPACE, call_llm_text, default_model, get_client, load_env, read_prompt, truncate_for_context

ROOT = WORKSPACE


def latest_cross_report() -> Path | None:
    reports = ROOT / "reviews" / "openai" / "reports"
    if not reports.exists():
        return None
    files = sorted(reports.glob("cross_act_consistency_*.md"), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Triaje informe → backlog sugerido")
    parser.add_argument("report", nargs="?", type=Path, help="Informe .md (default: último cross-act)")
    parser.add_argument("-o", "--output", type=Path, help="Salida (default: propuestas/triage_UTC.md)")
    parser.add_argument("--canon", type=Path, default=None)
    parser.add_argument("--backlog", type=Path, default=None)
    parser.add_argument("--prompt-dir", type=Path, default=None)
    parser.add_argument("--prompt", default="triage_to_backlog.md")
    parser.add_argument("--provider", choices=("openai", "ollama"), default="openai")
    args = parser.parse_args(argv)

    load_env()
    report_path = args.report.resolve() if args.report else latest_cross_report()
    if not report_path or not report_path.exists():
        print("Error: no hay informe. Ejecuta run_review.ps1 -Cross primero.", file=sys.stderr)
        return 1

    try:
        client = get_client(args.provider)
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    model = default_model(args.provider, "preprocess")
    report_text = report_path.read_text(encoding="utf-8")
    system = read_prompt(args.prompt, args.prompt_dir)

    canon_path = args.canon or (ROOT / "reviews" / "canon.md")
    backlog_path = args.backlog or (ROOT / "reviews" / "backlog.md")
    canon_text = canon_path.read_text(encoding="utf-8") if canon_path.exists() else "(vacío)"
    backlog_text = backlog_path.read_text(encoding="utf-8") if backlog_path.exists() else "(vacío)"

    user = (
        f"## Informe\n\n{truncate_for_context(report_text, 60000)}\n\n---\n\n"
        f"## Backlog actual\n\n{backlog_text}\n\n---\n\n"
        f"## Canon\n\n{truncate_for_context(canon_text, 15000)}"
    )

    print(f"Triaje [{model}] de {report_path.name}…")
    result = call_llm_text(client, model=model, system_prompt=system, user_content=user, temperature=0.15)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out = args.output or (WORKSPACE / "propuestas" / f"triage_sugerido_{stamp}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    header = (
        f"<!-- triage_report.py -->\n"
        f"<!-- Fuente: {report_path} -->\n"
        f"<!-- Modelo: {model} -->\n\n"
    )
    out.write_text(header + result + "\n", encoding="utf-8")
    print(f"-> {out}")
    print("Revisar manualmente antes de editar reviews/backlog.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
