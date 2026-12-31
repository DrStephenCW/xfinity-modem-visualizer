""" Exercise the Xfinity login flow against a small fake gateway running on
    localhost.  The fake follows the RDK-B web UI as publicly described
    (form posted to check.jst, optional csrfp_token cookie); a real
    gateway may differ, which only a run on a real network can show.
"""
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

import pytest

import ModemCheck

FIXTURES = os.path.join(os.path.dirname(__file__), 'fixtures')
PASSWORD = 'right-password'


def fixture(name):
    with open(os.path.join(FIXTURES, name), 'rb') as f:
        return f.read()


class FakeGateway(BaseHTTPRequestHandler):
    logins = 0

    def log_message(self, *args):
        pass

    def _cookies(self):
        cookies = {}
        for part in self.headers.get('Cookie', '').split(';'):
            if '=' in part:
                name, value = part.strip().split('=', 1)
                cookies[name] = value
        return cookies

    def _send(self, body, cookies=()):
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        for cookie in cookies:
            self.send_header('Set-Cookie', cookie + '; Path=/')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/':
            self._send(fixture('xfinity_login_sample.html'),
                       ['csrfp_token=tok123', 'DUKSID=anon'])
        elif self.path == '/network_setup.jst':
            if self._cookies().get('DUKSID') == 'good':
                self._send(fixture('xfinity_network_setup_sample.html'))
            else:
                self._send(fixture('xfinity_login_sample.html'))
        else:
            self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get('Content-Length', 0))
        form = parse_qs(self.rfile.read(length).decode())
        FakeGateway.logins += 1
        ok = (self.path == '/check.jst' and
              form.get('username') == ['admin'] and
              form.get('password') == [PASSWORD] and
              form.get('csrfp_token') == ['tok123'])
        self._send(b'<html>ok</html>', ['DUKSID=good'] if ok else [])


@pytest.fixture
def gateway_url():
    FakeGateway.logins = 0
    server = HTTPServer(('127.0.0.1', 0), FakeGateway)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f'http://127.0.0.1:{server.server_address[1]}'
    server.shutdown()
    server.server_close()


def test_login_and_fetch(gateway_url):
    gateway = ModemCheck.XfinityGateway(PASSWORD, base_url=gateway_url)
    freqs, uptime = ModemCheck.parse_xfinity_page(gateway.status_page())
    assert '477000000 Hz' in freqs
    # A second poll reuses the session instead of logging in again
    gateway.status_page()
    assert FakeGateway.logins == 1


def test_wrong_password(gateway_url):
    gateway = ModemCheck.XfinityGateway('wrong', base_url=gateway_url)
    with pytest.raises(ModemCheck.LoginError):
        gateway.status_page()


def test_fetch_stats_end_to_end(gateway_url, tmp_path):
    ModemCheck.prev_run = 0
    ModemCheck.prev_boot = 0
    ModemCheck.prev_uptime = 0
    ModemCheck.running_data = {}
    ModemCheck._gateways.clear()
    saved = tmp_path / 'page.html'
    new = ModemCheck.fetch_stats(PASSWORD, datafile_name=str(tmp_path / 'd'),
                                 modem='xfinity', url=gateway_url,
                                 save_page=str(saved))
    assert new == {}
    assert b'Codewords' in saved.read_bytes()
