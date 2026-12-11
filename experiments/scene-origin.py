# SPDX-License-Identifier: GPL-2.0-or-later
"""Serve original, fixed test scenes over TLS inside a private network namespace."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import ssl


class FixtureHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in {'/playground.gltf', '/gallery.gltf'}:
            self.send_error(404)
            return
        content = (Path('/scene-fixture') / self.path[1:]).read_bytes()
        if Path('/test/scene-bad').is_file():
            content = bytes([content[0] ^ 1]) + content[1:]
        self.send_response(200)
        self.send_header('Content-Type', 'model/gltf+json')
        self.send_header('Content-Length', str(len(content)))
        self.end_headers()
        self.wfile.write(content)


with HTTPServer(('127.0.0.1', 18443), FixtureHandler) as server:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain('/test/tls/cert.pem', '/test/tls/key.pem')
    server.socket = context.wrap_socket(server.socket, server_side=True)
    print('Fixture HTTPS ready', flush=True)
    server.serve_forever()
