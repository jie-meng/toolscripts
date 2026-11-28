"""``redact-clipboard`` - mask credentials/secrets in clipboard text."""

from __future__ import annotations

import argparse
import re
import sys

from toolscripts.core.clipboard import copy_to_clipboard, paste_from_clipboard
from toolscripts.core.log import add_logging_flags, configure_from_args, get_logger

log = get_logger(__name__)

MASK = "[REDACTED]"

SENSITIVE_KEYWORDS: tuple[str, ...] = (
    "api_key",
    "apikey",
    "api-key",
    "secret",
    "secret_key",
    "secretkey",
    "secret-key",
    "token",
    "access_token",
    "access-token",
    "auth_token",
    "auth-token",
    "refresh_token",
    "refresh-token",
    "bearer",
    "password",
    "passwd",
    "pwd",
    "credential",
    "private_key",
    "privatekey",
    "private-key",
    "public_key",
    "publickey",
    "public-key",
    "client_secret",
    "client-secret",
    "aws_access_key_id",
    "aws_secret_access_key",
    "connection_string",
    "connection-string",
    "database_url",
    "database-url",
    "db_password",
    "db-password",
    "db_secret",
    "db-secret",
    "encryption_key",
    "encryption-key",
    "signing_key",
    "signing-key",
    "session_id",
    "sessionid",
    "session-id",
    "session_secret",
    "session-secret",
    "jwt_secret",
    "jwt-secret",
    "oauth_secret",
    "oauth-secret",
    "webhook_secret",
    "webhook-secret",
    "stripe_key",
    "stripe-key",
    "stripe_secret",
    "stripe-secret",
    "github_token",
    "github-token",
    "gitlab_token",
    "gitlab-token",
    "slack_token",
    "slack-token",
    "slack_secret",
    "slack-secret",
    "sendgrid_key",
    "sendgrid-key",
    "twilio_token",
    "twilio-token",
    "twilio_secret",
    "twilio-secret",
    "firebase_key",
    "firebase-key",
    "openai_key",
    "openai-key",
    "anthropic_key",
    "anthropic-key",
    "hf_token",
    "hf-token",
    "huggingface_token",
    "huggingface-token",
    "cohere_key",
    "cohere-key",
    "replicate_token",
    "replicate-token",
    "groq_key",
    "groq-key",
    "perplexity_key",
    "perplexity-key",
    "together_key",
    "together-key",
    "mistral_key",
    "mistral-key",
    "deepseek_key",
    "deepseek-key",
    "xai_key",
    "xai-key",
    "gemini_key",
    "gemini-key",
)

_PLACEHOLDERS = frozenset(
    {
        "",
        "null",
        "none",
        "nil",
        "undefined",
        "changeme",
        "your_key_here",
        "your_secret_here",
        "<your-key-here>",
        MASK.lower(),
    }
)

_KW = "|".join(re.escape(k) for k in sorted(SENSITIVE_KEYWORDS, key=len, reverse=True))
_IDENT = r"[A-Za-z0-9_.\-]"

# A key that *contains* a sensitive keyword (MY_PASSWORD, X-Api-Key, db.password),
# optionally quoted, then ``=`` or ``:``, then a double-, single- or un-quoted value.
_KV_RE = re.compile(
    rf"""
    (?<![A-Za-z0-9_.\-])
    (?P<kq>["']?)(?P<key>{_IDENT}*(?:{_KW}){_IDENT}*)(?P=kq)
    [ \t]*[:=][ \t]*
    (?:
        "(?P<dq>(?:[^"\\\n]|\\.)*)"
      | '(?P<sq>(?:[^'\\\n]|\\.)*)'
      | (?=(?P<uq>[^\n]*))  # lookahead: later keys on the same line still match
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)
# Text allowed before a key for it to count as "owning the line" (.env/YAML/shell).
_LINE_LEAD_RE = re.compile(r"^[ \t]*(?:(?:export|set|declare)[ \t]+|-[ \t]+)?$", re.IGNORECASE)
_INLINE_VALUE_RE = re.compile(r"""[^\s"',;&<>(){}\[\]]+""")
_VAR_REF_RE = re.compile(r"^\$\{?[A-Za-z_][A-Za-z0-9_]*\}?$")

_PEM_RE = re.compile(
    r"-----BEGIN (?P<label>(?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?)-----"
    r"(?P<body>.*?)"
    r"-----END (?P=label)-----",
    re.DOTALL,
)
_AUTH_HEADER_RE = re.compile(
    r"""\b(?:Proxy-)?Authorization["']?[ \t]*[:=][ \t]*["']?"""
    r"(?:(?:Basic|Bearer|Token|Bot|Digest|Negotiate|NTLM|ApiKey|Key)[ \t]+)?"
    r"""(?P<v>[^\s"'\\][^"'\r\n\\]*?)(?=[ \t]*(?:["'\r\n\\]|$))""",
    re.IGNORECASE | re.MULTILINE,
)
# "Bearer <token>" outside an Authorization header; the token must contain a
# digit so prose like "bearer authentication" is left alone.
_BEARER_RE = re.compile(r"\bBearer[ \t]+(?P<v>(?=[\w\-.~+/]*\d)[\w\-.~+/]{8,}=*)", re.IGNORECASE)
_URL_CRED_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9+.\-]*://[^\s:/@]+:(?P<v>[^\s/@]+)@")
_CURL_USER_RE = re.compile(r"""(?:^|\s)(?:-u|--user)[ =]["']?[^\s:"']+:(?P<v>[^\s"']+)""")
_JWT_RE = re.compile(r"\b(?P<v>eyJ[A-Za-z0-9\-_]+(?:\.[A-Za-z0-9\-_]+){2,})")
_TOKEN_SHAPES_RE = re.compile(
    r"\b(?P<v>"
    r"gh[pousr]_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|glpat-[A-Za-z0-9_\-]{20,}"
    r"|xox[abposr]-[A-Za-z0-9\-]{10,}"
    r"|sk-(?:ant-|proj-)?[A-Za-z0-9_\-]{20,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|AIza[0-9A-Za-z_\-]{35}"
    r"|hf_[A-Za-z0-9]{30,}"
    r")\b"
)

Span = tuple[int, int, str]  # start, end, replacement


def _is_placeholder(value: str) -> bool:
    v = value.strip()
    return v.lower() in _PLACEHOLDERS or bool(_VAR_REF_RE.match(v))


def _kv_spans(text: str) -> list[Span]:
    spans: list[Span] = []
    for m in _KV_RE.finditer(text):
        for group in ("dq", "sq"):
            if m.group(group) is not None:
                if not _is_placeholder(m.group(group)):
                    spans.append((m.start(group), m.end(group), MASK))
                break
        else:
            start = m.start("uq")
            raw = m.group("uq")
            line_start = text.rfind("\n", 0, m.start()) + 1
            owns_line = not m.group("kq") and _LINE_LEAD_RE.match(text[line_start : m.start()])
            if owns_line:
                # KEY=value on its own line: the value is the rest of the line,
                # minus a trailing " # comment".
                value = re.split(r"[ \t]+#", raw, maxsplit=1)[0].rstrip()
                if value.startswith("-----BEGIN"):
                    continue  # a PEM block; _PEM_RE masks its body
            else:
                inline = _INLINE_VALUE_RE.match(raw)
                value = inline.group(0) if inline else ""
            if not _is_placeholder(value):
                spans.append((start, start + len(value), MASK))
    return spans


def _group_spans(pattern: re.Pattern[str], text: str, group: str = "v") -> list[Span]:
    return [(m.start(group), m.end(group), MASK) for m in pattern.finditer(text)]


def redact(text: str) -> tuple[str, int]:
    """Mask secrets in ``text``; return ``(redacted_text, number_of_secrets)``.

    Every rule reports only the *span of the secret itself*, all against the
    original text; overlapping spans are resolved (earliest, then longest,
    wins) before anything is replaced. So each secret is masked exactly once
    and keys, separators, quotes and surrounding text are kept verbatim.
    """
    spans: list[Span] = [
        (m.start("body"), m.end("body"), f"\n{MASK}\n") for m in _PEM_RE.finditer(text)
    ]
    spans += _kv_spans(text)
    for pattern in (
        _AUTH_HEADER_RE,
        _BEARER_RE,
        _URL_CRED_RE,
        _CURL_USER_RE,
        _JWT_RE,
        _TOKEN_SHAPES_RE,
    ):
        spans += _group_spans(pattern, text)

    out: list[str] = []
    pos = count = 0
    for start, end, repl in sorted(spans, key=lambda s: (s[0], -(s[1] - s[0]))):
        if start < pos or start == end or text[start:end].strip() == MASK:
            continue
        out.append(text[pos:start])
        out.append(repl)
        pos = end
        count += 1
    out.append(text[pos:])
    return "".join(out), count


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="redact-clipboard",
        description="Mask credentials and secrets in the clipboard so it can be safely shared.",
    )
    add_logging_flags(parser)
    args = parser.parse_args()
    configure_from_args(args)

    text = paste_from_clipboard()
    if text is None:
        log.error("could not read from clipboard")
        sys.exit(1)
    if not text.strip():
        log.warning("clipboard is empty; nothing to do")
        return

    masked, count = redact(text)
    if count == 0:
        log.warning("no credentials detected; nothing changed")
        return

    log.success("masked %d credential(s)", count)
    print()
    print(masked)
    print()
    note = (
        f"[Note: {count} sensitive value(s) above have been masked with [REDACTED] for security.]"
    )
    print(note)
    print()

    clipboard_text = masked.rstrip() + "\n\n" + note + "\n"
    if copy_to_clipboard(clipboard_text):
        log.success("copied to clipboard")
    else:
        log.warning("could not copy to clipboard")


if __name__ == "__main__":
    main()
