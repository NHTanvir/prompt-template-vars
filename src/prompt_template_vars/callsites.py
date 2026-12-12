"""Find templates in Python code and the names that fill them.

Only literal templates and literal arguments are read. Anything built at run
time is skipped, never guessed.
"""

import ast
from collections.abc import Iterator
from dataclasses import dataclass, field, replace

from . import compare
from .findings import Finding, TemplateVars
from .formats import FORMATS

_PROMPTS = {"PromptTemplate", "ChatPromptTemplate"}
_LANGCHAIN_FORMATS = {"f-string": "fstring", "jinja2": "jinja2", "mustache": "mustache"}
_FILLERS = {"format", "format_messages", "format_prompt"}
_RUNNERS = {"invoke", "ainvoke", "stream", "astream"}


@dataclass(frozen=True)
class _Template:
    variables: TemplateVars
    style: str  # "langchain" or "jinja2"
    filled: frozenset[str] = field(default_factory=frozenset)


def _text(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _keywords(call: ast.Call) -> set[str] | None:
    """Keyword names, or None when ``**kwargs`` hides some."""
    if any(keyword.arg is None for keyword in call.keywords):
        return None
    return {keyword.arg for keyword in call.keywords if keyword.arg}


def _keys(node: ast.AST | None) -> set[str] | None:
    """Keys of a dict literal, or None when some are not literal."""
    if not isinstance(node, ast.Dict):
        return None
    keys = [_text(key) for key in node.keys]
    return None if None in keys else {key for key in keys if key}


def _name(node: ast.AST) -> str:
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""


def _merge(parts: list[TemplateVars]) -> TemplateVars:
    merged = TemplateVars()
    for part in parts:
        merged.required |= part.required
        merged.optional |= part.optional
        merged.findings += part.findings
        merged.complete = merged.complete and part.complete
    merged.optional -= merged.required
    return merged


def _langchain(call: ast.Call) -> _Template | None:
    """PromptTemplate.from_template("..."), ChatPromptTemplate.from_messages([...])."""
    function = call.func
    if not isinstance(function, ast.Attribute) or _name(function.value) not in _PROMPTS:
        return None
    options = {keyword.arg: keyword.value for keyword in call.keywords}
    if None in options or options.keys() - {"template", "template_format"}:
        return None  # partial_variables and others change the result
    style = _text(options["template_format"]) if "template_format" in options else "f-string"
    read = FORMATS.get(_LANGCHAIN_FORMATS.get(style or "", ""))
    source = call.args[0] if call.args else options.get("template")
    if read is None:
        return None
    if function.attr == "from_template":
        text = _text(source)
        return None if text is None else _Template(read(text), "langchain")
    if function.attr != "from_messages" or not isinstance(source, ast.List):
        return None
    parts = []
    for message in source.elts:
        if isinstance(message, ast.Tuple) and len(message.elts) == 2:
            role, text = _text(message.elts[0]), _text(message.elts[1])
            if text is None:
                return None
            if role == "placeholder":
                parts.append(TemplateVars(optional={text.strip("{} ")}))
            else:
                parts.append(read(text))
        elif isinstance(message, ast.Call) and _name(message.func) == "MessagesPlaceholder":
            if len(message.args) != 1 or (name := _text(message.args[0])) is None:
                return None
            parts.append(TemplateVars(optional={name}) if message.keywords else TemplateVars(required={name}))
        else:
            return None
    return _Template(_merge(parts), "langchain")


def _jinja(call: ast.Call) -> _Template | None:
    """jinja2.Template("...") and environment.from_string("...")."""
    if not call.args or (text := _text(call.args[0])) is None:
        return None
    is_template = _name(call.func) == "Template" and not call.keywords
    if is_template or (isinstance(call.func, ast.Attribute) and call.func.attr == "from_string"):
        return _Template(FORMATS["jinja2"](text), "jinja2")
    return None


class _Scope:
    """Follows names from top to bottom of one module or function."""

    def __init__(self, names: dict[str, _Template], string_template: bool) -> None:
        self.names = dict(names)
        self.string_template = string_template  # Template is string.Template here

    def value(self, node: ast.AST | None) -> _Template | None:
        """The template an expression stands for, if it is known."""
        if isinstance(node, ast.Name):
            return self.names.get(node.id)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            return self.value(node.left)  # chain = prompt | model
        if not isinstance(node, ast.Call):
            return None
        if isinstance(node.func, ast.Attribute) and node.func.attr == "partial":
            base, names = self.value(node.func.value), _keywords(node)
            if base is None or names is None:
                return None
            return replace(base, filled=base.filled | names)
        if found := _langchain(node):
            return found
        return None if self.string_template else _jinja(node)

    def check(self, call: ast.Call) -> list[Finding]:
        function = call.func
        if not isinstance(function, ast.Attribute):
            return []
        text = _text(function.value)
        if text is not None and function.attr == "format":
            names = _keywords(call)
            if names is None or call.args:
                return []
            return [f for f in compare(FORMATS["fstring"](text), names) if f.code != "PTV005"]
        template = self.value(function.value)
        if template is None:
            return []
        if template.style == "langchain" and function.attr in _RUNNERS:
            names = _keys(call.args[0]) if call.args else None
        elif template.style == "langchain" and function.attr in _FILLERS:
            names = _keywords(call)
        elif template.style == "jinja2" and function.attr == "render":
            names = _keywords(call)
            if call.args:
                extra = _keys(call.args[0])
                names = None if names is None or extra is None else names | extra
        else:
            return []
        return [] if names is None else compare(template.variables, names | template.filled)

    def walk(self, body: list[ast.stmt]) -> Iterator[Finding]:
        later = []
        for statement in body:
            stack: list[ast.AST] = [statement]
            while stack:
                node = stack.pop()
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    later.append(node)
                    continue
                if isinstance(node, ast.Call):
                    for finding in self.check(node):
                        yield replace(finding, line=node.lineno)
                if isinstance(node, ast.Assign):
                    found = self.value(node.value)
                    for target in node.targets:
                        for name in ast.walk(target):
                            if isinstance(name, ast.Name):
                                self.names.pop(name.id, None)
                        if found and isinstance(target, ast.Name):
                            self.names[target.id] = found
                stack += reversed(list(ast.iter_child_nodes(node)))
        for function in later:
            inner = _Scope(self.names, self.string_template)
            arguments = function.args
            for argument in [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]:
                inner.names.pop(argument.arg, None)
            yield from inner.walk(function.body)


def check_source(source: str) -> list[Finding]:
    """Check every template in Python source that can be read statically."""
    tree = ast.parse(source)
    string_template = any(
        isinstance(node, ast.ImportFrom) and node.module == "string" and any(a.name == "Template" for a in node.names)
        for node in ast.walk(tree)
    )
    return sorted(_Scope({}, string_template).walk(tree.body), key=lambda finding: finding.line)
