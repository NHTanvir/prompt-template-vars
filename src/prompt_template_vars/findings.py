"""Shared result types."""

from dataclasses import dataclass, field

LEVELS = {
    "PTV001": "error",
    "PTV002": "warning",
    "PTV003": "error",
    "PTV004": "error",
    "PTV005": "warning",
    "PTV006": "error",
    "PTV007": "info",
}


@dataclass(frozen=True)
class Finding:
    code: str
    message: str
    line: int = 0

    @property
    def level(self) -> str:
        return LEVELS[self.code]

    def __str__(self) -> str:
        return f"{self.code} {self.level}: {self.message}"


@dataclass
class TemplateVars:
    required: set[str] = field(default_factory=set)
    optional: set[str] = field(default_factory=set)
    findings: list[Finding] = field(default_factory=list)
    # False when the template pulls in text this tool can't see
    complete: bool = True
