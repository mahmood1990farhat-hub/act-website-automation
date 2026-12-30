from http.server import HTTPServer, BaseHTTPRequestHandler
from threading import Thread
from pathlib import Path
import tempfile
import unittest
from candidate_check import startup, probe, package, sha


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_GET(self):
        status,kind,body=self.server.pages[self.path]
        self.send_response(status)
        self.send_header('Content-Type',kind)
        self.end_headers()
        self.wfile.write(body)


class ProbeTests(unittest.TestCase):
    def test_secret_free_static_review(self):
        kind,tags=startup('argv[]=/usr/bin/python -c print("secret") ; ignore_errors=no',Path('/'))
        self.assertEqual((kind,tags),('inline',['checks']))
        self.assertEqual(startup('argv[]=/bin/python -m private',Path('/')),('module',['review']))

    def test_changed_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            (base/'SHA256SUMS').write_text('changed')
            with self.assertRaises(SystemExit):
                package(base,sha(b'original'))

    def test_http(self):
        with HTTPServer(('127.0.0.1',0),Handler) as server:
            server.pages={'/'+loc:(200,'text/html',('<html lang="'+loc+'"><script src="/_next/static/chunks/page.js"></script>').encode()) for loc in ('en','ar')}
            server.pages['/_next/static/chunks/page.js']=(200,'application/javascript',b'void 0')
            server.pages['/api/place-details']=(400,'application/json',b'{"error":"Missing place_id"}')
            thread=Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                probe(server.server_port)
                server.pages['/ar']=(500,'text/html',b'error')
                with self.assertRaises(SystemExit):
                    probe(server.server_port)
            finally:
                server.shutdown()
                thread.join()


if __name__=='__main__':
    unittest.main()
