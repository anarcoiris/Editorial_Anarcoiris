#!/usr/bin/env python3
"""
Convierte acto*_contenido.tex a Markdown legible para revisión y análisis con LLM.

Uso:
  python scripts/tex_to_md.py
  python scripts/tex_to_md.py acto1_contenido.tex -o content/acto1_contenido.md
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__import__("os").environ.get("EDITORIAL_WORKSPACE", Path.cwd()))
DEFAULT_INPUTS: list[Path] = []


def strip_latex_command(line: str) -> str:
    """Elimina comandos LaTeX simples y deja el contenido textual."""
    line = re.sub(r"\\(?:textbf|textit|emph|color\{[^}]+\}|textcolor\{[^}]+\})\{([^}]*)\}", r"\1", line)
    line = re.sub(r"\\(?:large|small|Huge|Large|bfseries|itshape|color\{[^}]+\})", "", line)
    line = re.sub(r"\\label\{[^}]+\}", "", line)
    line = re.sub(r"\\pageref\*?\{[^}]+\}", "", line)
    line = re.sub(r"\$\\geq\$|\\geq\b", "≥", line)
    line = re.sub(r"\$\\leq\$|\\leq\b", "≤", line)
    line = re.sub(r"\$\\ge\$|\\ge\b", "≥", line)
    line = re.sub(r"\$\\le\$|\\le\b", "≤", line)
    line = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{[^}]*\})*", "", line)
    line = re.sub(r"\$\\rightarrow\$", "→", line)
    line = re.sub(r"\\ldots", "…", line)
    line = re.sub(r"---", "—", line)
    line = re.sub(r"\\enspace|\\quad|\\medskip|\\bigskip|\\vspace\{[^}]+\}", " ", line)
    line = re.sub(r"\\clearpage|\\thispagestyle\{[^}]+\}|\\mainmatter|\\frontmatter|\\pagestyle\{[^}]+\}", "", line)
    line = re.sub(r"\\addcontentsline\{[^}]+\}\{[^}]+\}\{[^}]+\}", "", line)
    line = re.sub(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", r"*[Ilustración: \1]*", line)
    line = re.sub(r"\\input\{[^}]+\}", "", line)
    line = re.sub(r"\\portada", "", line)
    line = re.sub(r"\\epigraph\{([^}]*)\}\{[^}]*\}", r"> \1", line)
    line = re.sub(r"\\noindent", "", line)
    line = re.sub(r"\\par\b", "", line)
    line = re.sub(r"\\%", "%", line)
    line = re.sub(r"\\&", "&", line)
    line = line.replace("~", " ")
    line = re.sub(r"\{|\}", "", line)
    line = re.sub(r"\s+", " ", line).strip()
    return line


def convert_tex_to_md(tex: str, source_name: str) -> str:
    lines = tex.splitlines()
    out: list[str] = [f"# {source_name}", "", f"*Portado automáticamente desde `{source_name}`*", ""]
    in_decision = False
    in_itemize = False
    in_description = False
    in_tabular = False
    skip_depth = 0

    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.strip()

        if skip_depth > 0:
            if line.startswith("\\begin{"):
                skip_depth += 1
            elif line.startswith("\\end{"):
                skip_depth -= 1
            i += 1
            continue

        if not line or line.startswith("%"):
            if not in_decision and not in_itemize:
                out.append("")
            i += 1
            continue

        if line.startswith("\\begin{center}") or line.startswith("\\begin{minipage"):
            skip_depth = 1
            i += 1
            continue

        if line.startswith("\\begin{tabular") or line.startswith("\\begin{center}"):
            in_tabular = True
            i += 1
            continue
        if in_tabular:
            if line.startswith("\\end{tabular") or line.startswith("\\end{center}"):
                in_tabular = False
            i += 1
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
            text = strip_latex_command(line.replace("\\item", "", 1))
            out.append(f"- {text}")
            i += 1
            continue

        if line.startswith("\\begin{description}"):
            in_description = True
            i += 1
            continue
        if line.startswith("\\end{description}"):
            in_description = False
            i += 1
            continue

        if line.startswith("\\begin{decision}"):
            in_decision = True
            out.append("")
            out.append("### Decisiones")
            out.append("")
            i += 1
            continue
        if line.startswith("\\end{decision}"):
            in_decision = False
            out.append("")
            i += 1
            continue

        m = re.match(r"\\opcion\{([^}]+)\}\{([^}]+)\}", line)
        if m:
            label, target = m.group(1), m.group(2)
            label = strip_latex_command(label)
            out.append(f"- **{label}** → escena `{target}`")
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

        if line.startswith("\\chapter*{"):
            title = re.search(r"\\chapter\*\{([^}]+)\}", line)
            if title:
                out.append("")
                out.append(f"## {strip_latex_command(title.group(1))}")
                out.append("")
            i += 1
            continue

        if line.startswith("\\separador"):
            out.append("")
            out.append("---")
            out.append("")
            i += 1
            continue

        if line.startswith("\\ilustracion{"):
            img = re.search(r"\\ilustracion\{([^}]+)\}", line)
            if img:
                out.append(f"*[Ilustración: {img.group(1)}]*")
                out.append("")
            i += 1
            continue

        if line.startswith("\\sistema{"):
            body = line[len("\\sistema{") : -1] if line.endswith("}") else line
            body = strip_latex_command(body)
            out.append(f"> **[Sistema]** {body}")
            out.append("")
            i += 1
            continue

        if line.startswith("\\begin{"):
            skip_depth = 1
            i += 1
            continue

        # Diálogo con guión largo al inicio
        if line.startswith("---") and not line.startswith("---Perdone"):
            text = line.lstrip("-").strip()
            text = strip_latex_command(text)
            if text:
                out.append(f"— {text}")
            i += 1
            continue

        if line.startswith("---"):
            text = strip_latex_command(line)
            if text.startswith("—"):
                out.append(text)
            else:
                out.append(strip_latex_command(line))
            i += 1
            continue

        m_bold = re.match(r"\\noindent\\textbf\{([^}]+)\}", line)
        if m_bold:
            out.append(f"**{m_bold.group(1)}**")
            i += 1
            continue

        cleaned = strip_latex_command(line)
        if cleaned:
            out.append(cleaned)
        i += 1

    text = "\n".join(out)
    text = text.replace("\\\\", "\n")
    text = re.sub(r"(\w)~(\d)", r"\1 \2", text)
    text = re.sub(r"Tren~(\d)", r"Tren \1", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Porta .tex narrativos a Markdown")
    parser.add_argument("inputs", nargs="*", type=Path, help="Archivos .tex (por defecto acto1 y acto2)")
    parser.add_argument("-o", "--output-dir", type=Path, default=ROOT / "content", help="Directorio de salida")
    args = parser.parse_args(argv)

    inputs = args.inputs or DEFAULT_INPUTS
    if not inputs:
        print("Error: indica al menos un archivo .tex", file=sys.stderr)
        return 1
    output_dir = args.output_dir
    if not output_dir.is_absolute():
        output_dir = (ROOT / output_dir).resolve()
    else:
        output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    for path in inputs:
        if not path.is_absolute():
            path = (ROOT / path).resolve()
        if not path.exists():
            print(f"Omitido (no existe): {path}", file=sys.stderr)
            continue
        md_name = path.stem + ".md"
        out_path = output_dir / md_name
        tex = path.read_text(encoding="utf-8")
        md = convert_tex_to_md(tex, path.name)
        out_path.write_text(md, encoding="utf-8")
        print(f"OK  {path.name} → {out_path.relative_to(ROOT.resolve())}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
