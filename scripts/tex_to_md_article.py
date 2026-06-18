#!/usr/bin/env python3
"""Convierte artículos LaTeX (documentclass article) a Markdown para revisión LLM."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
WORKSPACE = Path(__import__("os").environ.get("EDITORIAL_WORKSPACE", Path.cwd()))


def strip_latex_command(line: str) -> str:
    line = re.sub(r"\\(?:textbf|textit|emph|emph)\{([^}]*)\}", r"\1", line)
    line = re.sub(r"\\(?:text|textcolor)\{[^}]+\}\{([^}]*)\}", r"\1", line)
    line = re.sub(r"\\(?:large|small|normalsize|bfseries|itshape|emph)\b", "", line)
    line = re.sub(r"\\label\{[^}]+\}", "", line)
    line = re.sub(r"\\ref\{[^}]+\}", "", line)
    line = re.sub(r"\\cite\{[^}]+\}", "", line)
    line = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{[^}]*\})*", "", line)
    line = line.replace("~", " ")
    line = re.sub(r"\{|\}", "", line)
    line = re.sub(r"\s+", " ", line).strip()
    return line


def convert_article_tex_to_md(tex: str, source_name: str) -> str:
    lines = tex.splitlines()
    out: list[str] = [f"# {source_name}", "", f"*Portado desde `{source_name}` (perfil article)*", ""]
    skip_depth = 0
    in_itemize = False
    in_enumerate = False
    enum_idx = 0
    skip_envs = {"tikzpicture", "figure", "lstlisting", "equation", "align", "tcolorbox", "avisolegal"}

    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.strip()

        if skip_depth > 0:
            if line.startswith("\\begin{"):
                skip_depth += 1
            elif line.startswith("\\end{"):
                skip_depth -= 1
                if skip_depth == 0 and line.startswith("\\end{"):
                    env = re.match(r"\\end\{([^}]+)\}", line)
                    if env and env.group(1) in skip_envs:
                        out.append(f"*[Bloque {env.group(1)} omitido en conversión]*")
                        out.append("")
            i += 1
            continue

        if not line or line.startswith("%"):
            i += 1
            continue

        if line.startswith("\\begin{abstract}"):
            out.append("## Resumen")
            out.append("")
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("\\end{abstract}"):
                t = strip_latex_command(lines[i].strip())
                if t:
                    out.append(t)
                i += 1
            out.append("")
            i += 1
            continue

        for env in skip_envs:
            if line.startswith(f"\\begin{{{env}}}"):
                skip_depth = 1
                out.append(f"*[Bloque {env} omitido en conversión]*")
                out.append("")
                i += 1
                break
        else:
            pass
        if skip_depth > 0:
            continue

        if line.startswith("\\begin{itemize}"):
            in_itemize = True
            i += 1
            continue
        if line.startswith("\\end{itemize}"):
            in_itemize = False
            i += 1
            continue
        if in_itemize and line.startswith("\\item"):
            item_text = line.replace("\\item", "", 1)
            out.append(f"- {strip_latex_command(item_text)}")
            i += 1
            continue

        if line.startswith("\\begin{enumerate}"):
            in_enumerate = True
            enum_idx = 0
            i += 1
            continue
        if line.startswith("\\end{enumerate}"):
            in_enumerate = False
            i += 1
            continue
        if in_enumerate and line.startswith("\\item"):
            enum_idx += 1
            item_text = line.replace("\\item", "", 1)
            out.append(f"{enum_idx}. {strip_latex_command(item_text)}")
            i += 1
            continue

        if line.startswith("\\section{"):
            title = re.search(r"\\section\{([^}]+)\}", line)
            if title:
                out.append("")
                out.append(f"## {strip_latex_command(title.group(1))}")
                out.append("")
            i += 1
            continue

        if line.startswith("\\subsection{"):
            title = re.search(r"\\subsection\{([^}]+)\}", line)
            if title:
                out.append("")
                out.append(f"### {strip_latex_command(title.group(1))}")
                out.append("")
            i += 1
            continue

        if line.startswith("\\maketitle") or line.startswith("\\tableofcontents"):
            i += 1
            continue

        if line.startswith("\\begin{tabular") or line.startswith("\\begin{longtable"):
            rows: list[str] = []
            i += 1
            while i < len(lines) and not (
                lines[i].strip().startswith("\\end{tabular") or lines[i].strip().startswith("\\end{longtable")
            ):
                row = lines[i].strip()
                if row and not row.startswith("\\") and "&" in row:
                    cells = [strip_latex_command(c) for c in row.split("&")]
                    rows.append("| " + " | ".join(cells) + " |")
                i += 1
            if rows:
                out.extend(rows)
                out.append("")
            i += 1
            continue

        cleaned = strip_latex_command(line)
        if cleaned:
            out.append(cleaned)
        i += 1

    text = "\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Porta artículos LaTeX a Markdown")
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("-o", "--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)

    output_dir = args.output_dir if args.output_dir.is_absolute() else (WORKSPACE / args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    for path in args.inputs:
        src = path if path.is_absolute() else (WORKSPACE / path).resolve()
        if not src.exists():
            print(f"Omitido: {src}", file=sys.stderr)
            continue
        md = convert_article_tex_to_md(src.read_text(encoding="utf-8"), src.name)
        out_path = output_dir / f"{src.stem}.md"
        out_path.write_text(md, encoding="utf-8")
        print(f"OK  {src.name} -> {out_path.relative_to(WORKSPACE)}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
