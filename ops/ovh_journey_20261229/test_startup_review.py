import ast
import unittest
from contextlib import redirect_stdout
from io import StringIO
from startup_review import classify,inspect_source


class Startup(unittest.TestCase):
    def tag(self,code):
        return classify(ast.parse(code,mode='eval').body,{})

    def test_queries(self):
        self.assertEqual(self.tag("c.execute('SELECT 1;')"),'sql_select_one')
        self.assertEqual(self.tag("c.execute(q)"),'sql_dynamic')
        self.assertEqual(self.tag("c.execute('WITH x AS (DELETE FROM t) SELECT * FROM x')"),'sql_mutation_or_multiple')

    def test_replacement(self):
        self.assertEqual(self.tag("os.replace(a,b)"),'filesystem_replace')
        self.assertEqual(self.tag("'abc'.replace('x','y')"),'string_replace')
        self.assertEqual(self.tag("x.replace(a,b)"),'replace_unresolved')

    def test_file(self):
        self.assertEqual(self.tag("Path('/run/private').open('w')"),'open_write_runtime')
        self.assertEqual(self.tag("open('/etc/example',mode='r')"),'open_read_config')

    def test_redaction(self):
        buf=StringIO()
        with redirect_stdout(buf):
            inspect_source(b"from x import call_command as go\ngo('migrate')\nprivate_function('private_token')\nopen('/etc/private_path')",'/srv/app')
        self.assertIn('django_migrate',buf.getvalue())
        self.assertIn('unclassified',buf.getvalue())
        self.assertNotIn('private',buf.getvalue())


if __name__=='__main__':
    unittest.main()
