"""Find missing and unused variables in LLM prompt templates."""

from collections.abc import Iterable

from .findings import Finding, TemplateVars
from .formats import FORMATS

__version__ = "0.1.0"
__all__ = ["FORMATS", "Finding", "TemplateVars", "assert_template_vars", "check", "template_variables"]


def template_variables(template: str, format: str) -> TemplateVars:
    """Return the variables a template needs and the problems in it."""
    if format not in FORMATS:
        raise ValueError(f"unknown format {format!r}, expected one of: {', '.join(FORMATS)}")
    return FORMATS[format](template)


def compare(variables: TemplateVars, provided: Iterable[str]) -> list[Finding]:
    """Compare a template's variables with the names the code provides."""
    given = set(provided)
    findings = list(variables.findings)
    if any(finding.code == "PTV006" for finding in findings):
        return findings
    findings += [
        Finding("PTV001", f"{name!r} is used by the template but never provided")
        for name in sorted(variables.required - given)
    ]
    if variables.complete:
        findings += [
            Finding("PTV002", f"{name!r} is provided but the template never uses it")
            for name in sorted(given - variables.required - variables.optional)
        ]
    return findings


def check(template: str, format: str, provided: Iterable[str]) -> list[Finding]:
    """Return every problem in ``template`` for the given variable names."""
    return compare(template_variables(template, format), provided)


def assert_template_vars(template: str, format: str, provided: Iterable[str]) -> None:
    """Fail a test on any error or warning."""
    problems = [str(finding) for finding in check(template, format, provided) if finding.level != "info"]
    if problems:
        raise AssertionError("prompt template problems:\n" + "\n".join(problems))
