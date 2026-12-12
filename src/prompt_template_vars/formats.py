"""Read the variables of f-string, Jinja2 and mustache templates."""

import re
from string import Formatter

from jinja2 import Environment, TemplateSyntaxError, meta, nodes

from .findings import Finding, TemplateVars

_DOUBLE = re.compile(r"(?<!\{)\{\{\s*([A-Za-z_]\w*)\s*\}\}(?!\})")


def _fields(template: str) -> list[str]:
    """Field names, including the ones nested inside format specs."""
    found = []
    for _, name, spec, _ in Formatter().parse(template):
        if name is not None:
            found.append(name)
            found += _fields(spec or "")
    return found


def fstring(template: str) -> TemplateVars:
    result = TemplateVars()
    try:
        fields = _fields(template)
    except ValueError as error:
        result.findings.append(Finding("PTV006", f"f-string syntax error: {error}"))
        return result
    for name in fields:
        base = re.split(r"[.\[]", name, maxsplit=1)[0]
        if not base or base.isdigit():
            result.findings.append(Finding("PTV004", f"positional field {{{name}}}, use a name"))
        elif not base.isidentifier():
            result.findings.append(
                Finding("PTV003", f"{{{name.strip()[:40]}}} looks like literal text, write {{{{ and }}}}")
            )
        else:
            result.required.add(base)
            if base != name:
                result.findings.append(Finding("PTV005", f"{{{name}}} reads inside a variable"))
    for name in sorted(set(_DOUBLE.findall(template))):
        result.findings.append(Finding("PTV007", f"{{{{{name}}}}} prints {{{name}}} and is not filled in"))
    return result


def jinja2(template: str) -> TemplateVars:
    try:
        tree = Environment(extensions=["jinja2.ext.loopcontrols", "jinja2.ext.do"]).parse(template)
        names = meta.find_undeclared_variables(tree)
    except TemplateSyntaxError as error:
        return TemplateVars(findings=[Finding("PTV006", f"Jinja2 syntax error: {error.message}", error.lineno)])
    guarded = [test.node for test in tree.find_all(nodes.Test) if test.name in ("defined", "undefined")]
    guarded += [item.node for item in tree.find_all(nodes.Filter) if item.name in ("default", "d")]
    optional = names & {node.name for node in guarded if isinstance(node, nodes.Name)}
    complete = not list(meta.find_referenced_templates(tree))
    return TemplateVars(names - optional, optional, complete=complete)


_TAG = re.compile(r"\{\{\{\s*(?P<raw>[^{}]+?)\s*\}\}\}|\{\{(?P<kind>[#^/!>=&]?)\s*(?P<name>.*?)\s*\}\}", re.S)


def mustache(template: str) -> TemplateVars:
    """Report top-level names. Names inside a section belong to its item."""
    result = TemplateVars()
    open_sections: list[str] = []
    for match in _TAG.finditer(template):
        kind, name = match["kind"] or "", match["raw"] or match["name"]
        if kind == "!":
            continue
        if kind in (">", "="):
            result.complete = False  # partials and custom delimiters
            continue
        if kind == "/":
            if not open_sections or open_sections.pop() != name:
                result.findings.append(Finding("PTV006", f"mustache: unexpected closing tag {{{{/{name}}}}}"))
                return result
            continue
        base = name.split(".")[0]
        if not open_sections and base:
            (result.optional if kind in ("#", "^") else result.required).add(base)
        if kind in ("#", "^"):
            open_sections.append(name)
    if open_sections:
        result.findings.append(Finding("PTV006", f"mustache: section {{{{#{open_sections[-1]}}}}} is never closed"))
    result.optional -= result.required
    return result


FORMATS = {"fstring": fstring, "jinja2": jinja2, "mustache": mustache}
