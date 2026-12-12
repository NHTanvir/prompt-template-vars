import unittest

from prompt_template_vars import assert_template_vars, check, template_variables


def codes(findings):
    return [finding.code for finding in findings]


class FString(unittest.TestCase):
    def test_variables(self):
        found = template_variables("{a} {b:>{width}} {{literal text}}", "fstring")
        self.assertEqual(found.required, {"a", "b", "width"})
        self.assertEqual(found.findings, [])

    def test_json_example(self):
        self.assertEqual(codes(template_variables('Return {"name": "x"}', "fstring").findings), ["PTV003"])

    def test_odd_fields(self):
        found = template_variables("{} {0} {u.name} {{x}}", "fstring")
        self.assertEqual(codes(found.findings), ["PTV004", "PTV004", "PTV005", "PTV007"])
        self.assertEqual(found.required, {"u"})

    def test_syntax_error(self):
        self.assertEqual(codes(check("{a", "fstring", {"z"})), ["PTV006"])


class Jinja(unittest.TestCase):
    def test_optional_and_local_names(self):
        source = "{% for d in docs %}{{ d }}{% endfor %}{{ x | default('') }}{% if y is defined %}{{ y }}{% endif %}"
        found = template_variables(source, "jinja2")
        self.assertEqual((found.required, found.optional), ({"docs"}, {"x", "y"}))

    def test_include_hides_unused(self):
        self.assertEqual(check("{% include 'x.j2' %}", "jinja2", {"a"}), [])

    def test_syntax_error_has_a_line(self):
        finding = template_variables("ok\n{% if %}", "jinja2").findings[0]
        self.assertEqual((finding.code, finding.line), ("PTV006", 2))


class Mustache(unittest.TestCase):
    def test_sections(self):
        found = template_variables("{{a.b}} {{{raw}}} {{#items}}{{name}}{{/items}} {{! note }}", "mustache")
        self.assertEqual((found.required, found.optional), ({"a", "raw"}, {"items"}))

    def test_unbalanced(self):
        self.assertEqual(codes(template_variables("{{#a}}x", "mustache").findings), ["PTV006"])
        self.assertEqual(codes(template_variables("{{/a}}", "mustache").findings), ["PTV006"])


class Check(unittest.TestCase):
    def test_missing_and_unused(self):
        self.assertEqual(codes(check("{a}", "fstring", {"b"})), ["PTV001", "PTV002"])
        self.assertEqual(check("{a}", "fstring", {"a"}), [])

    def test_assert(self):
        assert_template_vars("{a} {{b}}", "fstring", ["a"])
        with self.assertRaisesRegex(AssertionError, "PTV001"):
            assert_template_vars("{a}", "fstring", [])

    def test_unknown_format(self):
        with self.assertRaises(ValueError):
            template_variables("", "nope")


if __name__ == "__main__":
    unittest.main()
