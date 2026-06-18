"""Configuración y rutas del lanzador editorial multi-proyecto."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
EDITORIAL_HOME = Path(os.environ.get("EDITORIAL_HOME", SCRIPTS_DIR.parent))
WORKSPACE = Path(os.environ.get("EDITORIAL_WORKSPACE", Path.cwd()))

PROJECT_TYPES_DIR = EDITORIAL_HOME / "project_types"
PROJECTS_DIR = WORKSPACE / "projects"


@dataclass
class SourceConfig:
    path: Path
    converter: str = "narrative"  # narrative | article | none
    role: str = "primary"


@dataclass
class PromptsConfig:
    dir: Path
    extract: str = "extract_structure.md"
    analyze_single: str = "document_analysis.md"
    analyze_cross: str = "internal_consistency.md"
    triage: str = "triage_to_backlog.md"


@dataclass
class ProvidersConfig:
    primary: str = "openai"
    fallback: str = "ollama"
    fallback_on: list[str] = field(default_factory=lambda: ["missing_key", "api_error", "invalid_json"])
    inject_context: bool = True


@dataclass
class CompileConfig:
    enabled: bool = True
    engine: str = "pdflatex"
    passes: int = 2
    main: Path | None = None
    output_dir: Path = field(default_factory=lambda: WORKSPACE / "PDFs")


@dataclass
class ProjectConfig:
    slug: str
    name: str
    type: str
    version: str
    sources: list[SourceConfig]
    paths: dict[str, Path]
    prompts: PromptsConfig
    pipeline_phases: list[str]
    providers: ProvidersConfig
    compile: CompileConfig
    yaml_path: Path

    @property
    def content_dir(self) -> Path:
        return self.paths["content"]

    @property
    def context_dir(self) -> Path:
        return self.paths.get("context", self.paths["root"] / "context")

    @property
    def canon_path(self) -> Path:
        return self.paths["canon"]

    @property
    def backlog_path(self) -> Path:
        return self.paths["backlog"]

    def reviews_dir(self, provider: str) -> Path:
        key = "reviews_openai" if provider == "openai" else "reviews_local"
        return self.paths[key]

    def extract_dir(self, provider: str) -> Path:
        return self.reviews_dir(provider) / "extract"

    def reports_dir(self, provider: str) -> Path:
        return self.reviews_dir(provider) / "reports"


def _resolve_path(value: str | Path, base: Path = WORKSPACE) -> Path:
    p = Path(value)
    if p.is_absolute():
        return p
    return (base / p).resolve()


def _parse_yaml_simple(text: str) -> dict[str, Any]:
    """Parser YAML mínimo sin dependencia externa (solo estructuras usadas en project.yaml)."""
    try:
        import yaml  # type: ignore

        return yaml.safe_load(text) or {}
    except ImportError:
        pass

    # Fallback muy limitado: delegar a instalación de pyyaml
    raise RuntimeError(
        "Instala PyYAML: pip install pyyaml  (incluido en requirements-review.txt)"
    )


def load_project(slug: str | None = None, config_path: Path | None = None) -> ProjectConfig:
    if config_path:
        yaml_path = config_path.resolve()
        if not yaml_path.exists():
            raise FileNotFoundError(f"No existe {yaml_path}")
    elif slug:
        candidates = [
            PROJECTS_DIR / slug / "project.yaml",
            WORKSPACE / "project.yaml",
        ]
        yaml_path = next((p for p in candidates if p.exists()), None)
        if not yaml_path:
            raise FileNotFoundError(
                f"Proyecto '{slug}' no encontrado. Busca en projects/{slug}/project.yaml"
            )
    else:
        yaml_path = WORKSPACE / "project.yaml"
        if not yaml_path.exists():
            raise FileNotFoundError(
                "Indica slug o coloca project.yaml en el directorio de trabajo"
            )

    raw = _parse_yaml_simple(yaml_path.read_text(encoding="utf-8"))
    paths_raw = raw.get("paths", {})
    root = _resolve_path(paths_raw.get("root", yaml_path.parent))

    def path_key(key: str, default: str) -> Path:
        val = paths_raw.get(key, default)
        return _resolve_path(val, WORKSPACE)

    sources: list[SourceConfig] = []
    for item in raw.get("sources", []):
        sources.append(
            SourceConfig(
                path=_resolve_path(item["path"], WORKSPACE),
                converter=item.get("converter", "narrative"),
                role=item.get("role", "primary"),
            )
        )

    prompts_raw = raw.get("prompts", {})
    prompt_dir_rel = prompts_raw.get("dir", f"project_types/{raw.get('type', 'paper')}/prompts")
    prompt_dir_path = Path(prompt_dir_rel)
    if not prompt_dir_path.is_absolute():
        for base in (EDITORIAL_HOME, SCRIPTS_DIR):
            candidate = (base / prompt_dir_rel).resolve()
            if candidate.exists():
                prompt_dir_path = candidate
                break
        else:
            prompt_dir_path = (SCRIPTS_DIR / prompt_dir_rel).resolve()

    prompts = PromptsConfig(
        dir=prompt_dir_path,
        extract=prompts_raw.get("extract", "extract_structure.md"),
        analyze_single=prompts_raw.get("analyze_single", "document_analysis.md"),
        analyze_cross=prompts_raw.get("analyze_cross", "internal_consistency.md"),
        triage=prompts_raw.get("triage", "triage_to_backlog.md"),
    )

    prov_raw = raw.get("providers", {})
    providers = ProvidersConfig(
        primary=prov_raw.get("primary", "openai"),
        fallback=prov_raw.get("fallback", "ollama"),
        fallback_on=prov_raw.get("fallback_on", ["missing_key", "api_error", "invalid_json"]),
        inject_context=prov_raw.get("inject_context", True),
    )

    compile_raw = raw.get("compile", {})
    main_tex = compile_raw.get("main")
    compile_cfg = CompileConfig(
        enabled=compile_raw.get("enabled", True),
        engine=compile_raw.get("engine", "pdflatex"),
        passes=int(compile_raw.get("passes", 2)),
        main=_resolve_path(main_tex, WORKSPACE) if main_tex else None,
        output_dir=_resolve_path(compile_raw.get("output_dir", "PDFs"), WORKSPACE),
    )

    paths = {
        "root": root,
        "content": path_key("content", str(root / "content")),
        "context": path_key("context", str(root / "context")),
        "canon": path_key("canon", str(root / "canon.md")),
        "backlog": path_key("backlog", str(root / "backlog.md")),
        "reviews_openai": path_key("reviews_openai", str(root / "reviews" / "openai")),
        "reviews_local": path_key("reviews_local", str(root / "reviews" / "local")),
        "propuestas": path_key("propuestas", str(root / "propuestas")),
    }

    for p in paths.values():
        if p.suffix:  # archivo
            p.parent.mkdir(parents=True, exist_ok=True)
        else:
            p.mkdir(parents=True, exist_ok=True)

    pipeline = raw.get("pipeline", {})
    phases = pipeline.get("phases", ["port", "context", "extract", "analyze_single", "analyze_cross", "triage", "compile"])

    return ProjectConfig(
        slug=raw.get("slug", slug or yaml_path.parent.name),
        name=raw.get("name", raw.get("slug", "proyecto")),
        type=raw.get("type", "paper"),
        version=str(raw.get("version", "0.1")),
        sources=sources,
        paths=paths,
        prompts=prompts,
        pipeline_phases=phases,
        providers=providers,
        compile=compile_cfg,
        yaml_path=yaml_path,
    )


def list_projects() -> list[str]:
    found: list[str] = []
    if PROJECTS_DIR.exists():
        for d in sorted(PROJECTS_DIR.iterdir()):
            if d.is_dir() and (d / "project.yaml").exists():
                found.append(d.name)
    if (WORKSPACE / "project.yaml").exists() and "workspace" not in found:
        found.append("(workspace)/project.yaml")
    return found


def load_type_flow(project_type: str) -> dict[str, Any]:
    flow_path = PROJECT_TYPES_DIR / project_type / "flow.yaml"
    if not flow_path.exists():
        return {}
    return _parse_yaml_simple(flow_path.read_text(encoding="utf-8"))


def load_text(path: Path, default: str = "") -> str:
    if path.exists():
        return path.read_text(encoding="utf-8")
    return default


def run_script(script: str, args: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(SCRIPTS_DIR / script), *args]
    print(f"\n>> {' '.join(cmd)}")
    return subprocess.run(cmd, cwd=WORKSPACE, check=check)


def format_extract_brief_generic(data: dict) -> str:
    """Brief estructural agnóstico (literatura o paper)."""
    if data.get("scenes"):
        from review_common import format_extract_brief

        return format_extract_brief(data)

    lines = [
        f"# Extract: {data.get('source_file', '?')}",
        f"Tipo: {data.get('document_type', data.get('type', '?'))}",
        "",
    ]
    for sec in data.get("sections", []):
        flags = sec.get("flags_for_review") or []
        flag_str = f" ⚠ {','.join(str(f) for f in flags)}" if flags else ""
        lines.append(f"- **{sec.get('id', '?')}** {sec.get('title', '')}: {sec.get('summary', '')}{flag_str}")
    for exp in data.get("experiments", []) or []:
        lines.append(f"- EXP **{exp.get('id', '?')}**: {exp.get('objective', '')}")
    questions = data.get("open_questions") or []
    if questions:
        lines.append("\n## Preguntas abiertas")
        for q in questions:
            lines.append(f"- {q}")
    return "\n".join(lines)


def latest_report(reports_dir: Path, pattern: str) -> Path | None:
    if not reports_dir.exists():
        return None
    files = sorted(reports_dir.glob(pattern), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def render_docker_compose(project: ProjectConfig) -> str:
    main = project.compile.main or (project.sources[0].path if project.sources else WORKSPACE / "main.tex")
    rel_main = main.relative_to(WORKSPACE).as_posix() if main.is_relative_to(WORKSPACE) else main.as_posix()
    out = project.compile.output_dir
    rel_out = out.relative_to(WORKSPACE).as_posix() if out.is_relative_to(WORKSPACE) else out.as_posix()
    engine = project.compile.engine
    passes = project.compile.passes
    compile_cmds = " && ".join(
        f"{engine} -output-directory={rel_out} -interaction=nonstopmode {rel_main}"
        for _ in range(passes)
    )
    proj_root = project.paths["root"].resolve()
    if proj_root == WORKSPACE.resolve():
        vol_mount = "."
    else:
        depth = len(proj_root.relative_to(WORKSPACE).parts)
        vol_mount = "/".join([".."] * depth) if depth else "."
    return f"""# Generado por editorial — proyecto {project.slug}
services:
  latex:
    image: texlive/texlive:latest
    working_dir: /workspace
    volumes:
      - {vol_mount}:/workspace
    command: >
      sh -c "mkdir -p {rel_out} && {compile_cmds}"
"""
