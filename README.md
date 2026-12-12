# prompt-template-vars

`prompt-template-vars` is a Python library and CLI that finds missing and unused variables in LLM prompt templates.

A template and the code that fills it drift apart, and you only notice when the prompt runs:

- LangChain: `KeyError: Input to PromptTemplate is missing variables {'context'}`
- `str.format`: `KeyError: 'context'`
- Jinja2 prints a missing variable as an empty string, with no error at all
- a JSON example like `{"name": "x"}` in an f-string template turns into a variable called `"name"`

This tool finds those problems without running the prompt or calling a model.

## Install

```bash
pip install git+https://github.com/NHTanvir/prompt-template-vars
```

Python 3.11+. The only dependency is Jinja2. LangChain is not needed.

## Use it in code

```python
from prompt_template_vars import check, template_variables

template_variables("Hi {{ name }} {{ city | default('-') }}", "jinja2")
# required={"name"}, optional={"city"}

for finding in check("Use {context} to answer {question}", "fstring", provided={"question", "user"}):
    print(finding)
# PTV001 error: 'context' is used by the template but never provided
# PTV002 warning: 'user' is provided but the template never uses it
```

Formats: `fstring` (also `str.format` and LangChain's default), `jinja2` and `mustache`.

In a test suite:

```python
from prompt_template_vars import assert_template_vars

def test_prompt():
    assert_template_vars(PROMPT, "fstring", provided=["context", "question"])
```

## Use it from the shell

```bash
prompt-template-vars check src/            # templates inside Python files
prompt-template-vars list prompt.j2        # variables of one template file
```

`check` reads these patterns when the template and the arguments are literals:

- `"...".format(name=...)`
- `PromptTemplate.from_template("...")` and `ChatPromptTemplate.from_messages([...])`, used through `.format()`, `.partial()`, `.invoke({...})` or `chain = prompt | model`
- `jinja2.Template("...").render(...)` and `env.from_string("...").render(...)`

Templates or arguments built at run time are skipped, never guessed. So a clean result means nothing wrong was found, not that everything was checked.

Add `--strict` to fail on warnings and `--format github` for annotations on pull requests. Exit codes: `0` ok, `1` problems, `2` bad input.

As a [pre-commit](https://pre-commit.com) hook:

```yaml
repos:
  - repo: https://github.com/NHTanvir/prompt-template-vars
    rev: 5cd754ff7d84b4fa0bbcb364335f37114297216d
    hooks:
      - id: prompt-template-vars
```

## Rules

| Code | Level | Problem |
|---|---|---|
| PTV001 | error | the template needs a variable nobody provides |
| PTV002 | warning | a variable is provided but never used |
| PTV003 | error | literal braces, such as a JSON example, read as a variable |
| PTV004 | error | positional field: `{}` or `{0}` |
| PTV005 | warning | attribute or index field: `{user.name}`, which LangChain 1.x rejects |
| PTV006 | error | the template has a syntax error |
| PTV007 | info | `{{name}}` in an f-string template prints `{name}` as plain text |

## License

MIT
