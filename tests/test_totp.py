import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest

from totp import normalize_secret, totp

# RFC 6238 appendix B, SHA1 key "12345678901234567890" (8-digit codes; we use the last 6).
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"


@pytest.mark.parametrize("now, code", [
    (59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (2000000000, "279037"),
])
def test_rfc6238_vectors(now, code):
    assert totp(RFC_SECRET, now) == code


def test_secret_spaces_and_case_ignored():
    # 2fa.live / authenticator apps show the secret in groups, often lower case.
    assert totp("gezd gnbv gy3t qojq gezd gnbv gy3t qojq", 59) == "287082"


def test_unpadded_secret():
    assert totp("JBSWY3DPEHPK3PXP", 59) == totp("JBSWY3DPEHPK3PXP====", 59)


def test_invalid_secret():
    with pytest.raises(ValueError):
        totp("not base32 !!", 59)
    assert normalize_secret("  ab cd  ") == "ABCD"
