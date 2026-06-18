#!/usr/bin/env python3
"""
Lanzador editorial por proyecto.

  python scripts/run_project.py frontex
  python scripts/run_project.py frontex --phase port
  python scripts/run_project.py --list
  python scripts/run_project.py frontex --provider auto
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from build_review_context import build_context
from project_common import (
    PROJECTS_DIR,
    SCRIPTS_DIR,
    WORKSPACE,
    latest_report,
    load_project,
    list_projects,
    render_docker_compose,
    run_script,
)
from review_common import Provider, get_client, load_env


def port_sources(project) -> None:
    for src in project.sources:
        if src.converter == "none":
            continue
        script = "tex_to_md_article.py" if src.converter == "article" else "tex_to_md.py"
        rel_src = src.path.relative_to(WORKSPACE) if src.path.is_relative_to(WORKSPACE) else src.path
        rel_out = project.content_dir.relative_to(WORKSPACE)
        args = [str(rel_src), "-o", str(rel_out)]
        if script == "tex_to_md.py":
            args = [str(rel_src), "-o", str(rel_out)]
        run_script(script, args)


def write_context_file(project) -> Path | None:
    text = build_context(project.context_dir)
    if not text:
        return None
    tmp = project.paths["root"] / ".editorial_context.md"
    tmp.write_text(text, encoding="utf-8")
    return tmp


def md_files_for_project(project) -> list[Path]:
    if not project.content_dir.exists():
        return []
    return sorted(p for p in project.content_dir.glob("*.md") if p.name.lower() != "readme.md")


def run_extract(project, provider: Provider, ctx_file: Path | None) -> None:
    extract_dir = project.extract_dir(provider)
    rel_extract = extract_dir.relative_to(WORKSPACE)
    rel_prompt = project.prompts.dir.relative_to(WORKSPACE) if project.prompts.dir.is_relative_to(WORKSPACE) else project.prompts.dir
    args = [
        "--provider", provider,
        "--content-dir", str(project.content_dir.relative_to(WORKSPACE)),
        "--extract-dir", str(rel_extract),
        "--prompt-dir", str(rel_prompt),
        "--prompt", project.prompts.extract,
    ]
    if ctx_file:
        args.extend(["--extra-context-file", str(ctx_file.relative_to(WORKSPACE))])
    for md in md_files_for_project(project):
        args.append(str(md.relative_to(WORKSPACE)))
    if not md_files_for_project(project):
        raise RuntimeError("No hay archivos .md en content/. Ejecuta fase port.")
    run_script("extract_structure.py", args)


def run_analyze_single(project, provider: Provider, ctx_file: Path | None) -> None:
    reports = project.reports_dir(provider)
    rel_reports = reports.relative_to(WORKSPACE)
    rel_extract = project.extract_dir(provider).relative_to(WORKSPACE)
    rel_prompt = project.prompts.dir.relative_to(WORKSPACE) if project.prompts.dir.is_relative_to(WORKSPACE) else project.prompts.dir
    args = [
        "--provider", provider,
        "--mode", "single",
        "--content-dir", str(project.content_dir.relative_to(WORKSPACE)),
        "--reviews-dir", str(rel_reports),
        "--extract-dir", str(rel_extract),
        "--prompt-dir", str(rel_prompt),
        "--prompt-single", project.prompts.analyze_single,
    ]
    if ctx_file:
        args.extend(["--extra-context-file", str(ctx_file.relative_to(WORKSPACE))])
    for md in md_files_for_project(project):
        args.append(str(md.relative_to(WORKSPACE)))
    run_script("analyze_narrative.py", args)


def run_analyze_cross(project, provider: Provider, ctx_file: Path | None) -> None:
    reports = project.reports_dir(provider)
    basename = "internal_consistency" if project.type in ("paper", "metaestudio") else "cross_act_consistency"
    rel_reports = reports.relative_to(WORKSPACE)
    rel_extract = project.extract_dir(provider).relative_to(WORKSPACE)
    rel_prompt = project.prompts.dir.relative_to(WORKSPACE) if project.prompts.dir.is_relative_to(WORKSPACE) else project.prompts.dir
    args = [
        "--provider", provider,
        "--mode", "cross",
        "--content-dir", str(project.content_dir.relative_to(WORKSPACE)),
        "--reviews-dir", str(rel_reports),
        "--extract-dir", str(rel_extract),
        "--prompt-dir", str(rel_prompt),
        "--prompt-cross", project.prompts.analyze_cross,
        "--cross-basename", basename,
    ]
    if ctx_file:
        args.extend(["--extra-context-file", str(ctx_file.relative_to(WORKSPACE))])
    for md in md_files_for_project(project):
        args.append(str(md.relative_to(WORKSPACE)))
    run_script("analyze_narrative.py", args)


def run_triage(project, provider: Provider) -> None:
    reports = project.reports_dir(provider)
    pattern = "internal_consistency_*" if project.type in ("paper", "metaestudio") else "cross_act_consistency_*"
    report = latest_report(reports, pattern)
    if not report:
        report = latest_report(reports, "*_*.md")
    if not report:
        print("Aviso: sin informe para triaje, omitiendo.", file=sys.stderr)
        return
    rel_prompt = project.prompts.dir.relative_to(WORKSPACE) if project.prompts.dir.is_relative_to(WORKSPACE) else project.prompts.dir
    out = project.paths["propuestas"] / f"triage_sugerido_{project.slug}.md"
    args = [
        str(report.relative_to(WORKSPACE)),
        "-o", str(out.relative_to(WORKSPACE)),
        "--canon", str(project.canon_path.relative_to(WORKSPACE)),
        "--backlog", str(project.backlog_path.relative_to(WORKSPACE)),
        "--prompt-dir", str(rel_prompt),
        "--prompt", project.prompts.triage,
        "--provider", provider,
    ]
    run_script("triage_report.py", args)


def run_compile(project) -> None:
    if not project.compile.enabled:
        print("Compilación deshabilitada en project.yaml")
        return
    compose_path = project.paths["root"] / "docker-compose.yml"
    compose_path.write_text(render_docker_compose(project), encoding="utf-8")
    rel_compose = compose_path.relative_to(WORKSPACE)
    cmd = ["docker", "compose", "-f", str(rel_compose), "run", "--rm", "latex"]
    print(f"\n>> {' '.join(cmd)}")
    subprocess.run(cmd, cwd=WORKSPACE, check=True)


def try_provider(fn, provider: Provider) -> bool:
    try:
        load_env()
        if provider == "openai":
            get_client("openai")
        elif provider == "ollama":
            get_client("ollama")
        fn(provider)
        return True
    except Exception as e:
        print(f"  Falló {provider}: {e}", file=sys.stderr)
        return False


def run_phase_with_fallback(project, phase: str, provider_mode: str) -> None:
    if phase == "port":
        port_sources(project)
        return
    if phase == "context":
        ctx_file = write_context_file(project) if project.providers.inject_context else None
        if ctx_file:
            print(f"Contexto RAG: {ctx_file}")
        else:
            print("Sin archivos en context/")
        return
    if phase == "compile":
        run_compile(project)
        return

    ctx_file = write_context_file(project) if project.providers.inject_context else None

    def dispatch(prov: Provider) -> None:
        if phase == "extract":
            run_extract(project, prov, ctx_file)
        elif phase == "analyze_single":
            run_analyze_single(project, prov, ctx_file)
        elif phase == "analyze_cross":
            run_analyze_cross(project, prov, ctx_file)
        elif phase == "triage":
            run_triage(project, prov)
        else:
            raise ValueError(f"Fase desconocida: {phase}")

    if provider_mode == "ollama":
        if not try_provider(dispatch, "ollama"):
            raise SystemExit(1)
        return

    if provider_mode == "openai":
        if not try_provider(dispatch, "openai"):
            raise SystemExit(1)
        return

    if try_provider(dispatch, "openai"):
        return
    print("\n>> Fallback a Ollama…", file=sys.stderr)
    if not try_provider(dispatch, "ollama"):
        raise SystemExit(1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lanzador editorial por proyecto")
    parser.add_argument("slug", nargs="?", help="Slug del proyecto (projects/<slug>/)")
    parser.add_argument("--list", action="store_true", help="Listar proyectos")
    parser.add_argument("--phase", default="review", help="review|port|extract|analyze_single|analyze_cross|triage|compile|all")
    parser.add_argument("--provider", choices=("auto", "openai", "ollama"), default="auto")
    args = parser.parse_args(argv)

    if args.list:
        for s in list_projects():
            print(s)
        return 0

    project = load_project(args.slug)
    print(f"Proyecto: {project.name} ({project.type}) — {project.yaml_path.relative_to(WORKSPACE)}")

    if args.phase == "review":
        phases = [p for p in project.pipeline_phases if p != "compile"]
    elif args.phase == "all":
        phases = list(project.pipeline_phases)
    else:
        phases = [args.phase]

    for phase in phases:
        print(f"\n=== Fase: {phase} ===")
        run_phase_with_fallback(project, phase, args.provider)

    print("\nListo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
