"""Input -> expected table for ``redact-clipboard``'s pure ``redact`` function."""

from __future__ import annotations

import pytest

from toolscripts.commands.credential.redact_clipboard import redact

R = "[REDACTED]"
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJl"
GHP = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


CASES: list[tuple[str, str, int]] = [
    # shell / .env: key, separator and quotes are preserved; counted once
    ('export API_KEY="abc"', f'export API_KEY="{R}"', 1),
    ("export API_KEY='abc'", f"export API_KEY='{R}'", 1),
    ("export API_KEY=abc", f"export API_KEY={R}", 1),
    ("MY_PASSWORD=x", f"MY_PASSWORD={R}", 1),
    ('password="a b"', f'password="{R}"', 1),
    ("DB_PASSWORD = hunter2  # prod", f"DB_PASSWORD = {R}  # prod", 1),
    # multi-word unquoted values that own the line are masked whole
    ("token: abc def", f"token: {R}", 1),
    ("  - secret: two words here", f"  - secret: {R}", 1),
    # escaped quotes stay inside the masked value
    ('x = {"token": "ab\\"c"}', f'x = {{"token": "{R}"}}', 1),
    ('{"password": "p", "user": "bob"}', f'{{"password": "{R}", "user": "bob"}}', 1),
    ("{'client_secret': 's3'}", f"{{'client_secret': '{R}'}}", 1),
    # several secrets on one line
    ("https://x.io/cb?api_key=abc&token=def", f"https://x.io/cb?api_key={R}&token={R}", 2),
    # placeholders, variable references and already-redacted values are left alone
    ("PASSWORD=", "PASSWORD=", 0),
    ("token: null", "token: null", 0),
    ('"api_key": ""', '"api_key": ""', 0),
    ("PASSWORD=$DB_PASS", "PASSWORD=$DB_PASS", 0),
    ("PASSWORD=${DB_PASS}", "PASSWORD=${DB_PASS}", 0),
    (f"token={R}", f"token={R}", 0),
    # Authorization headers, any scheme
    (f"Authorization: Bearer {GHP}", f"Authorization: Bearer {R}", 1),
    ("Authorization: Basic dXNlcjpwYXNz", f"Authorization: Basic {R}", 1),
    ("Authorization: token abc123", f"Authorization: token {R}", 1),
    (
        'curl -H "Authorization: Bearer abc.def" https://api',
        f'curl -H "Authorization: Bearer {R}" https://api',
        1,
    ),
    (f"Bearer {JWT}", f"Bearer {R}", 1),
    ("use bearer authentication", "use bearer authentication", 0),
    # credentials in URLs and curl -u
    ("postgres://admin:s3cr3t@db:5432/app", f"postgres://admin:{R}@db:5432/app", 1),
    ("curl -u bob:hunter2 https://x", f"curl -u bob:{R} https://x", 1),
    ("https://example.com/path", "https://example.com/path", 0),
    # bare JWTs and well-known token shapes
    (f"here: {JWT}", f"here: {R}", 1),
    (f"clone with {GHP}", f"clone with {R}", 1),
    ("key AKIAABCDEFGHIJKLMNOP", f"key {R}", 1),
    # nothing sensitive
    ("hello world", "hello world", 0),
]


@pytest.mark.parametrize(("text", "expected", "count"), CASES)
def test_redact_table(text: str, expected: str, count: int) -> None:
    assert redact(text) == (expected, count)


@pytest.mark.parametrize(
    "label",
    [
        "PRIVATE KEY",
        "RSA PRIVATE KEY",
        "EC PRIVATE KEY",
        "DSA PRIVATE KEY",
        "OPENSSH PRIVATE KEY",
        "ENCRYPTED PRIVATE KEY",
        "PGP PRIVATE KEY BLOCK",
    ],
)
def test_redact_pem_blocks(label: str) -> None:
    text = f"key:\n-----BEGIN {label}-----\nMIIBOgIBAAJBAK\nabc==\n-----END {label}-----\nafter"
    expected = f"key:\n-----BEGIN {label}-----\n{R}\n-----END {label}-----\nafter"
    assert redact(text) == (expected, 1)


def test_redact_pem_after_sensitive_key_counts_once() -> None:
    text = "private_key: -----BEGIN RSA PRIVATE KEY-----\nMIIB\n-----END RSA PRIVATE KEY-----"
    masked, count = redact(text)
    assert masked == (
        f"private_key: -----BEGIN RSA PRIVATE KEY-----\n{R}\n-----END RSA PRIVATE KEY-----"
    )
    assert count == 1


def test_redact_multiline_env_file() -> None:
    text = "HOST=db\nDB_PASSWORD=pw1\nexport GITHUB_TOKEN='t2'\nDEBUG=1\n"
    expected = f"HOST=db\nDB_PASSWORD={R}\nexport GITHUB_TOKEN='{R}'\nDEBUG=1\n"
    assert redact(text) == (expected, 2)


def test_redact_is_idempotent() -> None:
    text = f'export API_KEY="abc"\nAuthorization: Bearer {GHP}\npostgres://u:p@h/db'
    once, n = redact(text)
    assert n == 3
    assert redact(once) == (once, 0)
