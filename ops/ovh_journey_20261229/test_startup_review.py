import ast
import unittest
from contextlib import redirect_stdout
from io import StringIO
from startup_review import classify,inspect_source,evidence


class Startup(unittest.TestCase):
    def tag(self,code):
        return classify(ast.parse(code,mode='eval').body,{})

    def test_queries(self):
        self.assertEqual(self.tag("c.execute('SELECT 1;')"),'sql_select_one')
        self.assertEqual(self.tag("c.execute(q)"),'sql_dynamic')
        self.assertEqual(self.tag("c.execute('WITH x AS (DELETE FROM t) SELECT * FROM x')"),'sql_mutation_or_multiple')

    def test_quoted_permissions(self):
        shape,n,outside,quoted=evidence("SELECT has_database_privilege(current_user,current_database(),'CREATE'), 'UPDATE;DROP';")
        self.assertEqual((n,outside,quoted),(1,[],['CREATE','DROP','UPDATE']))
        self.assertIn('HAS_DATABASE_PRIVILEGE',shape)

    def test_effect_and_comment(self):
        shape,n,outside,quoted=evidence("SELECT 1 /* DELETE */; UPDATE private SET token='a''b';")
        self.assertEqual(n,2)
        self.assertEqual(outside,['SET','UPDATE'])
        self.assertNotIn('private',shape.lower())
        self.assertNotIn('token',shape.lower())

    def test_unknown_syntax(self):
        self.assertEqual(evidence("SELECT $$DELETE$$")[0],'unsupported')
        self.assertEqual(evidence("SELECT 'bad")[0],'unsupported')
        self.assertEqual(evidence("SELECT /* outer /* inner */ */ 1")[0],'unsupported')

    def test_local_calls(self):
        output=StringIO()
        with redirect_stdout(output):
            inspect_source(b"def private(x): pass\nprivate(1)\nc.execute(\"SELECT private_thing('private_data')\")",'/srv/app')
        self.assertIn('local_function_at_1',output.getvalue())
        self.assertNotIn('private',output.getvalue().lower())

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



    def test_flow_privacy(self):
        src=b"""def private_assert(private_arg):
    if not private_arg: raise RuntimeError('private message')
private_assert(settings.private_key.startswith('private prefix'))
with open(os.environ['private_path']) as private_file:
    private_data=private_file.read()
Path('/run/private/never_created').write_text(f'private {private_data}')
"""
        buf=StringIO()
        with redirect_stdout(buf):
            inspect_source(src,'/srv/app')
        out=buf.getvalue()
        self.assertNotIn('private',out.lower())
        self.assertIn('open(os.environ[key])',out)
        self.assertIn('Path(<runtime>).write_text(formatted(v',out)

    def test_network_predicate(self):
        self.assertEqual(evidence('SELECT inet_server_addr() IS NULL')[0],
                         'SELECT INET_SERVER_ADDR ( ) IS NULL')
        self.assertEqual(evidence('SELECT secret_name()')[0],'SELECT id ( )')


if __name__=='__main__':
    unittest.main()
