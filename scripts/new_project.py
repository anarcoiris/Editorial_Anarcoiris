#!/usr/bin/env python3
"""Alta de proyectos editoriales."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS_DIR))

from project_common import EDITORIAL_HOME, PROJECTS_DIR, WORKSPACE, load_type_flow, render_docker_compose


def write_yaml(path: Path, data: dict) -> None:
    try:
        import yaml

        path.write_text(yaml.dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    except ImportError:
        raise RuntimeError("Instala pyyaml")


def scaffold_project(
    slug: str,
    name: str,
    project_type: str,
    sources: list[dict],
    *,
    compile_main: str | None = None,
    compile_engine: str = "pdflatex",
) -> Path:
    root = PROJECTS_DIR / slug
    if root.exists():
        raise FileExistsError(f"Ya existe projects/{slug}/")

    type_dir = EDITORIAL_HOME / "project_types" / project_type
    if not type_dir.exists():
        raise ValueError(f"Tipo desconocido: {project_type}")

    flow = load_type_flow(project_type)
    default_phases = flow.get("phases", ["port", "context", "extract", "analyze_single", "analyze_cross", "triage", "compile"])

    for sub in ("content", "context", "reviews/openai", "reviews/local", "propuestas"):
        (root / sub).mkdir(parents=True)

    # Plantillas
    canon_tpl = type_dir / "canon.md.template"
    backlog_tpl = type_dir / "backlog.md.template"
    if canon_tpl.exists():
        shutil.copy(canon_tpl, root / "canon.md")
    else:
        (root / "canon.md").write_text(f"# Canon — {name}\n\n", encoding="utf-8")
    if backlog_tpl.exists():
        shutil.copy(backlog_tpl, root / "backlog.md")
    else:
        (root / "backlog.md").write_text(f"# Backlog — {name}\n\n", encoding="utf-8")

    # Contexto vacío README
    (root / "context" / "README.md").write_text(
        "Coloca aquí archivos `.md` de referencia (RAG-lite).\n", encoding="utf-8"
    )

    main_tex = compile_main or (sources[0]["path"] if sources else "main.tex")
    prompt_dirs = {
        "literatura": "prompts",
        "paper": "project_types/paper/prompts",
        "metaestudio": "project_types/metaestudio/prompts",
    }
    data = {
        "slug": slug,
        "name": name,
        "type": project_type,
        "version": "0.1",
        "sources": sources,
        "paths": {
            "root": f"projects/{slug}",
            "content": f"projects/{slug}/content",
            "context": f"projects/{slug}/context",
            "canon": f"projects/{slug}/canon.md",
            "backlog": f"projects/{slug}/backlog.md",
            "reviews_openai": f"projects/{slug}/reviews/openai",
            "reviews_local": f"projects/{slug}/reviews/local",
            "propuestas": f"projects/{slug}/propuestas",
        },
        "prompts": {
            "dir": prompt_dirs.get(project_type, f"project_types/{project_type}/prompts"),
            "extract": "extract_structure.md",
            "analyze_single": flow.get("prompts", {}).get("analyze_single", "document_analysis.md"),
            "analyze_cross": flow.get("prompts", {}).get("analyze_cross", "internal_consistency.md"),
            "triage": "triage_to_backlog.md",
        },
        "pipeline": {"phases": default_phases},
        "providers": {
            "primary": "openai",
            "fallback": "ollama",
            "fallback_on": ["missing_key", "api_error", "invalid_json"],
            "inject_context": True,
        },
        "compile": {
            "enabled": project_type != "metaestudio",
            "engine": compile_engine,
            "passes": 2,
            "main": main_tex,
            "output_dir": "PDFs",
        },
    }

    yaml_path = root / "project.yaml"
    write_yaml(yaml_path, data)

    readme = f"""# {name}

Tipo: `{project_type}` | Slug: `{slug}`

## Comandos

```powershell
# Desde la raíz de tu workspace (donde está projects/)
anarcoiris review {slug}
anarcoiris compile {slug}
```
"""
    (root / "README.md").write_text(readme, encoding="utf-8")

    # Pre-render compose
    from project_common import load_project

    proj = load_project(slug)
    (root / "docker-compose.yml").write_text(render_docker_compose(proj), encoding="utf-8")

    return root


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Crear proyecto editorial")
    parser.add_argument("--type", required=True, choices=("literatura", "paper", "metaestudio"))
    parser.add_argument("--slug", required=True)
    parser.add_argument("--name", default=None)
    parser.add_argument("--source", action="append", default=[], help="ruta .tex o .md")
    parser.add_argument("--converter", default="article", choices=("narrative", "article", "none"))
    args = parser.parse_args(argv)

    name = args.name or args.slug.replace("-", " ").title()
    sources = []
    for i, path in enumerate(args.source or ["main.tex"]):
        conv = args.converter if i == 0 else "none"
        if path.endswith(".tex"):
            conv = "article" if args.type == "paper" else "narrative"
        sources.append({"path": path, "converter": conv, "role": "primary" if i == 0 else "secondary"})

    engine = "xelatex" if args.type == "literatura" else "pdflatex"
    root = scaffold_project(
        args.slug, name, args.type, sources,
        compile_main=args.source[0] if args.source else None,
        compile_engine=engine,
    )
    print(f"Proyecto creado: {root.relative_to(WORKSPACE)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
