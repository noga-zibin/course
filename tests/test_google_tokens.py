import datetime as dt
import json
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from google.auth.exceptions import TransportError

from game_platform import oauth


def claims(**updates):
    now = int(time.time())
    return {"aud": "fixture-client", "iss": "https://accounts.google.com", "sub": "fixture-subject",
            "email": "alice@example.test", "email_verified": "true", "iat": str(now),
            "exp": str(now + 3600), "name": "Alice", **updates}


@pytest.mark.parametrize("updates", [{"aud": "other-client"}, {"iss": "https://evil.example"},
                                    {"exp": "1"}, {"sub": ""}])
def test_google_token_checks_issuer_audience_expiry_and_subject(updates):
    with patch.object(oauth.google_id_token, "verify_oauth2_token", return_value=claims(**updates)), pytest.raises(oauth.ProviderError):
        oauth.verify_google_id_token("opaque-token", "fixture-client")


def test_google_token_accepts_verified_profile_and_sanitizes_provider_errors():
    with patch.object(oauth.google_id_token, "verify_oauth2_token", return_value=claims()):
        result = oauth.verify_google_id_token("opaque-token", "fixture-client")
        assert (result.identifier, result.display_name, result.email, result.picture_url) == (
            "fixture-subject", "Alice", "alice@example.test", "")
    with patch.object(oauth.google_id_token, "verify_oauth2_token", side_effect=ValueError("private-token-in-url")):
        with pytest.raises(oauth.ProviderError) as failure:
            oauth.verify_google_id_token("opaque-token", "fixture-client")
    assert "private-token" not in str(failure.value)


def test_google_verifies_a_real_signature_using_public_certificates_without_token_urls():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    from google.auth import crypt, jwt

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = dt.datetime.now(dt.timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "disposable-test-key")])
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                   .public_key(key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=1))
                   .sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode())
    signer = crypt.RSASigner.from_string(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
        key_id="fixture-key")
    signed_claims = claims(iat=int(time.time()), exp=int(time.time()) + 3600)
    token = jwt.encode(signer, signed_claims).decode()
    requests = []

    def certificate_request(url, **kwargs):
        requests.append((url, kwargs))
        assert token not in url and "id_token" not in url
        assert kwargs["timeout"] == 10
        return SimpleNamespace(status=200, data=json.dumps({"fixture-key": certificate}).encode())

    with patch.object(oauth, "GoogleRequest", return_value=certificate_request):
        result = oauth.verify_google_id_token(token, "fixture-client")
        assert (result.identifier, result.display_name, result.email) == (
            "fixture-subject", "Alice", "alice@example.test")
        with pytest.raises(oauth.ProviderError):
            oauth.verify_google_id_token(token.rsplit(".", 1)[0] + ".AAAA", "fixture-client")
        with pytest.raises(oauth.ProviderError):
            oauth.verify_google_id_token(token, "wrong-audience")
    assert requests and all("certs" in url for url, _ in requests)


def test_ordinary_google_login_keeps_optional_email_profile_contract():
    profile = claims(email="", email_verified=False, iat=int(time.time()) - 1200)
    with patch.object(oauth.google_id_token, "verify_oauth2_token", return_value=profile):
        result = oauth.verify_google_id_token("fixture-token", "fixture-client")
        assert (result.identifier, result.display_name, result.email, result.picture_url) == (
            "fixture-subject", "Alice", "", "")


@pytest.mark.parametrize("temporary_failure", [TransportError("network unavailable"), SimpleNamespace(status=503)])
def test_google_login_retries_a_temporary_public_certificate_failure(temporary_failure):
    def verify(token, fetch_certificates, **kwargs):
        assert fetch_certificates("https://www.googleapis.com/oauth2/v1/certs").status == 200
        return claims(nonce="a" * 32)

    with (patch.object(oauth, "GoogleRequest") as transport,
          patch.object(oauth.google_id_token, "verify_oauth2_token", side_effect=verify) as verifier):
        transport.return_value.side_effect = [temporary_failure, SimpleNamespace(status=200)]
        profile, nonce = oauth.verify_google_redirect_token("fixture-token", "fixture-client")
    assert profile.identifier == "fixture-subject"
    assert nonce == "a" * 32
    assert transport.return_value.call_count == 2
    assert verifier.call_count == 1
