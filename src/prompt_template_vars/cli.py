"""Command line: check Python files, or list the variables of a template."""

import argparse
import sys
from pathlib import Path

from . import FORMATS, __version__, template_variables
from .callsites import check_source

_SUFFIXES = {".j2": "jinja2", ".jinja": "jinja2", ".jinja2": "jinja2", ".mustache": "mustache"}
_SKIP = {".git", ".venv", "venv", "node_modules", "build", "dist"}


def _python_files(paths: list[str]) -> list[Path]:
    found = []
    for path in map(Path, paths):
        if path.is_dir():
            found += [f for f in sorted(path.rglob("*.py")) if not _SKIP & set(f.relative_to(path).parts)]
        elif path.exists():
            found.append(path)
        else:
            raise ValueError(f"no such path: {path}")
    return found


def _check(args: argparse.Namespace) -> int:
    failed = False
    for path in _python_files(args.paths):
        try:
            findings = check_source(path.read_text("utf-8"))
        except (SyntaxError, UnicodeDecodeError) as error:
            print(f"{path}: skipped, not readable as Python: {error}", file=sys.stderr)
            continue
        for finding in findings:
            failed = failed or finding.level == "error" or (args.strict and finding.level == "warning")
            if args.format == "github":
                level = {"info": "notice"}.get(finding.level, finding.level)
                print(f"::{level} file={path},line={finding.line}::{finding.code} {finding.message}")
            else:
                print(f"{path}:{finding.line}: {finding}")
    return 1 if failed else 0


def _list(args: argparse.Namespace) -> int:
    path = Path(args.file)
    kind = args.type or _SUFFIXES.get(path.suffix)
    if kind is None:
        raise ValueError(f"can't tell the format of {path.name}, pass --type")
    found = template_variables(path.read_text("utf-8"), kind)
    for name in sorted(found.required):
        print(name)
    for name in sorted(found.optional):
        print(f"{name} (optional)")
    for finding in found.findings:
        print(finding, file=sys.stderr)
    return 1 if any(finding.level == "error" for finding in found.findings) else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="prompt-template-vars", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="check templates in Python files")
    check.add_argument("paths", nargs="+", help="files or folders")
    check.add_argument("--strict", action="store_true", help="also fail on warnings")
    check.add_argument("--format", default="text", choices=("text", "github"))
    check.set_defaults(run=_check)
    lister = commands.add_parser("list", help="list the variables of one template file")
    lister.add_argument("file")
    lister.add_argument("--type", choices=list(FORMATS))
    lister.set_defaults(run=_list)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
