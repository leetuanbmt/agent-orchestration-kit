"""Real TLS, session, scope and refusal checks for the paired observer."""
from contextlib import contextmanager
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import ssl
import subprocess
import threading
from urllib.parse import urlencode

import pytest

from bridge import companion, progress, webui
from bridge.models import TaskSpec
from bridge.state import Store


@pytest.fixture
def certificate(tmp_path):
    cert, key = tmp_path / 'cert.pem', tmp_path / 'key.pem'
    openssl_config = tmp_path / 'openssl.cnf'
    openssl_config.write_text('[req]\nprompt=no\ndistinguished_name=dn\nx509_extensions=ext\n[dn]\nCN=localhost\n[ext]\nsubjectAltName=DNS:localhost\n')
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                    '-days', '1', '-config', str(openssl_config),
                    '-keyout', str(key), '-out', str(cert)], check=True, capture_output=True)
    return str(cert), str(key)


def seed(root, objective):
    store = Store(root / '.git' / 'agent-bridge' / 'bridge.db')
    store.create(TaskSpec(objective=objective, allowed_paths=['src/**'], acceptance_criteria=['works']), objective)
    store.db.close()


@contextmanager
def running(repo, certificate, code='test-one-use'):
    config = companion.access('127.0.0.1', 'localhost', *certificate)
    server = webui.make_server(0, roots=[str(repo)], launch_code=code, companion=config)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def call(port, certificate, path='/', method='GET', cookie=None, form=None, origin=True, host=None):
    headers = {'Host': host or f'localhost:{port}'}
    if cookie:
        headers['Cookie'] = cookie
    if origin:
        headers['Origin'] = f'https://localhost:{port}' if origin is True else origin
    if form is not None:
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
    conn = HTTPSConnection('localhost', port, context=ssl.create_default_context(cafile=certificate[0]), timeout=5)
    try:
        conn.request(method, path, body=urlencode(form) if form is not None else None, headers=headers)
        response = conn.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        conn.close()


# @pt.id COMP01
# @pt.item Live TLS pairing and read-only project boundary
# @pt.condition Valid certificate and code; cross-origin, wrong Host and unpaired requests
# @pt.expected Selected repo visible; no account inventory, log or task mutation; code single use
# @pt.target bridge.webui.make_server
# @pt.method integration
# @pt.legacy none
def test_tls_pair_scope_and_mutation_refusal(repo, certificate, monkeypatch, tmp_path):
    seed(repo, 'selected task')
    other = tmp_path / 'other'
    other.mkdir()
    subprocess.run(['git', '-C', str(other), 'init', '-q'], check=True)
    seed(other, 'unselected sensitive fixture task')
    other_pid = progress.project_id(str(other))
    monkeypatch.setattr(progress, 'discover_roots', lambda *a: [str(repo), str(other)])
    db = repo / '.git/agent-bridge/bridge.db'
    before = db.read_bytes()
    # Remote view must not attempt machine account discovery or launch actions.
    monkeypatch.setattr(progress, '_merge_accounts', lambda *a: pytest.fail('account discovery'))
    monkeypatch.setattr(webui.webactions, 'run_action', lambda *a: pytest.fail('remote mutation'))
    with running(repo, certificate) as port:
        assert call(port, certificate)[0] == 303
        status, headers, body = call(port, certificate, '/pair')
        assert status == 200 and headers['Referrer-Policy'] == 'same-origin'
        assert b'role="alert" hidden' in body
        status, headers, body = call(port, certificate, '/pair', 'POST', form={'code':'wrong'})
        assert status == 403 and b'id="pair-error" role="alert">' in body and b'wrong' not in body
        assert call(port, certificate, '/api/overview')[0] == 401
        assert call(port, certificate, '/?code=test-one-use')[0] == 303
        assert call(port, certificate, '/api/overview', host='evil.example')[0] == 421
        assert call(port, certificate, '/pair', 'POST', form={'code': 'test-one-use'}, origin='https://evil.example')[0] == 403
        assert call(port, certificate, '/pair', 'POST', form={'code': 'test-one-use'}, origin=False)[0] == 403
        assert call(port, certificate, '/pair', 'POST', form={'code': 'test-one-use'}, origin='null')[0] == 403
        status, headers, _ = call(port, certificate, '/pair', 'POST', form={'code': 'test-one-use'})
        assert status == 303 and headers['Location'] == '/'
        assert all(part in headers['Set-Cookie'] for part in ('Secure', 'HttpOnly', 'SameSite=Strict'))
        cookie = headers['Set-Cookie'].split(';')[0]
        assert call(port, certificate, '/pair', 'POST', form={'code': 'test-one-use'})[0] == 403
        status, _, body = call(port, certificate, '/api/overview', cookie=cookie)
        data = json.loads(body)
        assert status == 200 and not data['actions'] and not data['accounts']
        pid = progress.project_id(str(repo))
        assert [p['pid'] for p in data['projects']] == [pid]
        assert data['tasks'][0]['objective'] == 'selected task'
        assert call(port, certificate, f'/api/projects/{pid}/tasks/T0001', cookie=cookie)[0] == 200
        assert call(port, certificate, f'/api/projects/{other_pid}/tasks/T0001', cookie=cookie)[0] == 404
        assert b'unselected sensitive fixture task' not in body
        assert call(port, certificate, f'/api/projects/{pid}/tasks/T0001/log?n=1', cookie=cookie)[0] == 404
        for method in ('POST', 'PUT', 'DELETE', 'PATCH', 'OPTIONS'):
            assert call(port, certificate, f'/api/projects/{pid}/tasks/T0001/actions', method, cookie=cookie)[0] == 405
        with pytest.raises(ssl.SSLCertVerificationError):
            connection = HTTPSConnection('localhost', port, timeout=5)
            try:
                connection.request('GET', '/')
            finally:
                connection.close()
        assert db.read_bytes() == before
    with running(repo, certificate) as port:
        assert call(port, certificate, '/api/overview', cookie=cookie)[0] == 401


def test_pair_attempt_cap_and_absolute_session(repo, certificate, monkeypatch):
    seed(repo, 'selected task')
    with running(repo, certificate) as port:
        for _ in range(webui.COMPANION_PAIR_ATTEMPTS):
            assert call(port, certificate, '/pair', 'POST', form={'code': 'wrong'})[0] == 403
        assert call(port, certificate, '/pair', 'POST', form={'code': 'test-one-use'})[0] == 403
    with running(repo, certificate) as port:
        _, headers, _ = call(port, certificate, '/pair', 'POST', form={'code': 'test-one-use'})
        cookie = headers['Set-Cookie'].split(';')[0]
        monkeypatch.setattr(webui, 'COMPANION_SESSION', 0)
        assert call(port, certificate, '/api/overview', cookie=cookie)[0] == 401


def test_explicit_bind_projects_tls_and_readonly(repo, certificate):
    for bind in ('0.0.0.0', '8.8.8.8', '169.254.1.1', '::'):
        with pytest.raises(ValueError):
            companion.access(bind, 'localhost', *certificate)
    with pytest.raises(ValueError):
        companion.access('127.0.0.1', 'http://localhost', *certificate)
    if os.name == 'posix':
        key = Path(certificate[1]); key.chmod(0o644)
        with pytest.raises(ValueError, match='owner-only'):
            companion.access('127.0.0.1', 'localhost', *certificate)
        key.chmod(0o600)
    config = companion.access('127.0.0.1', 'localhost', *certificate)
    for args in ({'roots': [], 'launch_code': 'code'}, {'roots': [str(repo)]},
                 {'roots': [str(repo)], 'launch_code': 'code', 'read_only': False}):
        with pytest.raises(ValueError):
            webui.make_server(0, companion=config, **args)
    with pytest.raises(ValueError):
        companion.project_roots([str(repo)])
    seed(repo, 'selected task')
    assert companion.project_roots([str(repo), str(repo)]) == [str(repo)]
