"""The keys of Microsoft are loaded through a proxy that replaces the certificate."""

import json
import ssl
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import jwt
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from app.core.config import get_settings
from app.domain.models import utcnow
from app.services import auth

PEM, DER = serialization.Encoding.PEM, serialization.Encoding.DER


def _certificate(name, key, issuer, issuer_key, extension, critical):
    def named(text):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])

    return (
        x509.CertificateBuilder()
        .subject_name(named(name))
        .issuer_name(named(issuer))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(utcnow() - timedelta(days=1))
        .not_valid_after(utcnow() + timedelta(days=1))
        .add_extension(extension, critical)
        .sign(issuer_key, hashes.SHA256())
    )


@pytest.fixture(scope="module")
def company(tmp_path_factory):
    """For a server on localhost, and the root certificate of the company that signed it."""
    folder = tmp_path_factory.mktemp("company")
    root_key, key = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in "ab")
    # Like many company certificates: "CA" is not critical, and there are no key identifiers.
    ca = x509.BasicConstraints(ca=True, path_length=None)
    root = _certificate("Company", root_key, "Company", root_key, ca, False)
    host = x509.SubjectAlternativeName([x509.DNSName("localhost")])
    leaf = _certificate("localhost", key, "Company", root_key, host, False)
    (folder / "chain.pem").write_bytes(leaf.public_bytes(PEM) + root.public_bytes(PEM))
    (folder / "key.pem").write_bytes(
        key.private_bytes(PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(folder / "chain.pem", folder / "key.pem")
    return context, root


@pytest.fixture(scope="module")
def proxy(company):
    """Address of the server, and the root certificate of the company."""
    context, root = company
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    body = json.dumps({"keys": [{**public, "kid": "1", "use": "sig"}]}).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, root
    server.shutdown()
    server.server_close()


@pytest.fixture
def load_keys(monkeypatch, proxy):
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1")
    monkeypatch.setenv("no_proxy", "localhost,127.0.0.1")

    def load(ca_file, host="localhost"):
        monkeypatch.setattr(get_settings(), "ca_file", ca_file)
        auth._keys.cache_clear()
        return auth._keys(f"https://{host}:{proxy[0]}/keys").get_signing_keys()

    yield load
    auth._keys.cache_clear()


def test_unknown_company_certificate_is_refused(load_keys, tmp_path):
    empty = tmp_path / "empty.crt"
    empty.touch()
    for ca_file in (None, empty):
        with pytest.raises(jwt.PyJWKClientConnectionError, match="self-signed certificate in"):
            load_keys(ca_file)


@pytest.mark.parametrize("encoding", [PEM, DER])
def test_company_certificate_is_trusted(load_keys, proxy, tmp_path, encoding):
    file = tmp_path / "company.crt"
    file.write_bytes(proxy[1].public_bytes(encoding))
    assert [k.key_id for k in load_keys(file)] == ["1"]
    with pytest.raises(jwt.PyJWKClientConnectionError, match="(?i)mismatch"):
        load_keys(file, host="127.0.0.1")  # the name of the host is still checked


def test_public_certificates_stay_trusted(monkeypatch, proxy, tmp_path):
    monkeypatch.setattr(get_settings(), "ca_file", None)
    before = auth.tls_context().cert_store_stats()["x509_ca"]
    file = tmp_path / "company.crt"
    file.write_bytes(proxy[1].public_bytes(PEM))
    monkeypatch.setattr(get_settings(), "ca_file", file)
    assert auth.tls_context().cert_store_stats()["x509_ca"] == before + 1


@pytest.mark.parametrize("content", [b"<html>", b"-----BEGIN CERTIFICATE-----\nx", None])
def test_unusable_company_certificate_is_explained(monkeypatch, tmp_path, content):
    file = tmp_path / "company.crt"
    if content:
        file.write_bytes(content)
    monkeypatch.setattr(get_settings(), "ca_file", file)
    with pytest.raises(RuntimeError, match="company certificate"):
        auth.tls_context()
