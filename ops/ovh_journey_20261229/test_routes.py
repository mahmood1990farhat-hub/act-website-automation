from contextlib import redirect_stdout
from io import StringIO
import unittest
from routes import preview, startup, summarize, scan, route_key


class RouteChecks(unittest.TestCase):
    def test_environment(self):
        self.assertEqual(summarize('PYTHONPATH=/cfg:/app KEY=private', '/app'),
                         dict(pythonpath=1,other=0,exact_segment=True))
        self.assertEqual(summarize('OTHER=/app/bin','/app')['other'],1)

    def test_routes(self):
        config = """upstream application {server unix:/run/private;} server {
         location /api/ {proxy_pass http://application;}
         location /ws/ {proxy_pass http://unix:/run/private:/ws/;}
         location / {proxy_pass http://127.0.0.1:8080;}
         location /hidden {proxy_pass http://$variable;}
         # proxy_pass http://private;
        }"""
        output = StringIO()
        with redirect_stdout(output):
            scan(config,{'unix:/run/private':{'full-api'},'8080':{'dev-web'}},'/old','/site')
        result = output.getvalue()
        for value in ('api-root full-api','ws full-api','root dev-web','other unknown'):
            self.assertIn(value,result)
        for private in ('private','hidden','variable','8080'):
            self.assertNotIn(private,result)

    def test_preview(self):
        value = preview('schedule','/previous','/candidate','KEY=secret PYTHONPATH=/cfg:/previous:/other')
        self.assertEqual(value,'[Service]\nWorkingDirectory=/candidate\nEnvironment="PYTHONPATH=/cfg:/candidate:/other"\n')
        self.assertNotIn('Environment',preview('dev-web','/old','/candidate','TOKEN=private'))
        for bad in ('PYTHONPATH=/previous:/previous','PYTHONPATH=/previous/bin','OTHER=/previous'):
            with self.assertRaises(ValueError):
                preview('full-api','/previous','/candidate',bad)

    def test_exact_handlers(self):
        output = StringIO()
        with redirect_stdout(output):
            scan('location = /api/places {proxy_pass http://localhost:8080;} location /api/place-details/ {proxy_pass http://localhost:8080;}',{'8080':{'dev-web'}},'/old','/site')
        self.assertIn('places dev-web',output.getvalue())
        self.assertIn('place-details dev-web',output.getvalue())
        self.assertEqual(startup('{ path=/bin/mkdir ; argv[]=hidden }'),'mkdir')

    def test_remote(self):
        self.assertNotEqual(route_key('https://external.invalid:443'),'443')
        self.assertEqual(route_key('http://[::1]:9000/'),'9000')


if __name__ == '__main__':
    unittest.main()
