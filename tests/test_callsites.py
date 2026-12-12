import contextlib
import io
import tempfile
import textwrap
import unittest
from pathlib import Path

from prompt_template_vars.callsites import check_source
from prompt_template_vars.cli import main


def found(source):
    return [(finding.code, finding.line) for finding in check_source(textwrap.dedent(source))]


class CallSites(unittest.TestCase):
    def test_str_format(self):
        self.assertEqual(found('"{a} {b.c}".format(a=1)'), [("PTV001", 1)])
        self.assertEqual(found('"{a}".format(**values)\n"{}".format(1)\ntext.format(a=1)'), [])

    def test_langchain_chain(self):
        source = """
            prompt = ChatPromptTemplate.from_messages([
                ("system", "Use {context}"), MessagesPlaceholder("history"), ("human", "{question}")])
            chain = prompt.partial(context="c") | model | parser
            chain.invoke({"question": 1, "history": []})
            chain.invoke({"question": 1, "extra": 2})
            chain.invoke(values)
        """
        self.assertEqual(found(source), [("PTV001", 6), ("PTV002", 6)])

    def test_functions_see_module_names_but_arguments_hide_them(self):
        source = """
            prompt = PromptTemplate.from_template("{a}")
            def good(): return prompt.format(a=1)
            def bad(): return prompt.format(b=1)
            def hidden(prompt): return prompt.format(b=1)
        """
        self.assertEqual(found(source), [("PTV001", 4), ("PTV002", 4)])

    def test_reassigned_name_is_forgotten(self):
        self.assertEqual(found('p = PromptTemplate.from_template("{a}")\np = load()\np.format()'), [])

    def test_jinja(self):
        self.assertEqual(found('Template("{{ a }}").render(b=1)'), [("PTV001", 1), ("PTV002", 1)])
        self.assertEqual(found('t = env.from_string("{{ a }}")\nt.render({"a": 1})'), [])
        self.assertEqual(found('from string import Template\nTemplate("{{ a }}").render(b=1)'), [])

    def test_unknown_options_are_skipped(self):
        self.assertEqual(found('PromptTemplate.from_template("{a}", partial_variables=x).format()'), [])


class Cli(unittest.TestCase):
    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = main(list(argv))
        return code, out.getvalue()

    def test_check_and_list(self):
        with tempfile.TemporaryDirectory() as folder:
            app, prompt = Path(folder, "app.py"), Path(folder, "p.j2")
            app.write_text('"{a}".format(a=1, b=2)\n')
            prompt.write_text("{{ x }}{{ y | default(1) }}")
            self.assertEqual(self.run_cli("check", folder)[0], 0)
            code, out = self.run_cli("check", folder, "--strict", "--format", "github")
            self.assertEqual(code, 1)
            self.assertIn(f"::warning file={app},line=1::PTV002", out)
            self.assertEqual(self.run_cli("list", str(prompt)), (0, "x\ny (optional)\n"))
            self.assertEqual(self.run_cli("list", str(app))[0], 2)
            self.assertEqual(self.run_cli("check", str(Path(folder, "no.py")))[0], 2)


if __name__ == "__main__":
    unittest.main()
