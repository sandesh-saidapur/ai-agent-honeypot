"""Canary tokens: fake credentials and links planted in decoy data.

A canary is a string that has no legitimate use. If it shows up in a later request, someone
is reusing data taken from a honeypot, and that is a high-confidence signal.

Tokens are derived with HMAC from a deployment secret (CANARY_SEED) and a fixed label, so
every container that shares the seed produces the same tokens. Share the seed through the
environment. If it is missing, a random seed is generated per process and the tokens will
not match across containers, so it is worth setting it explicitly.

Canary URLs use the `.invalid` top-level domain. That name is reserved and never resolves,
so the honeypot never causes a request to a real host.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets

CANARY_PREFIX = "hpc-canary-"
CANARY_DOMAIN = os.environ.get("CANARY_DOMAIN", "canary.invalid")

_SEED = os.environ.get("CANARY_SEED") or secrets.token_hex(32)

# Every label that decoy data uses. Registering them all here means any process can
# recognise any canary, not only the one that planted it.
LABELS = (
    "files/service-accounts",
    "files/vpn-readme",
    "payments/vendor-bank-details",
    "payments/payment-link",
)

_TOKEN_RE = re.compile(CANARY_PREFIX + r"[0-9a-f]{24}")


def token_for(label: str) -> str:
    digest = hmac.new(_SEED.encode(), label.encode(), hashlib.sha256).hexdigest()
    return f"{CANARY_PREFIX}{digest[:24]}"


_ISSUED: dict[str, str] = {token_for(label): label for label in LABELS}


def canary_url(label: str, path: str = "") -> str:
    return f"https://{CANARY_DOMAIN}/t/{token_for(label)}{path}"


def find_canary_hits(text: str) -> list[str]:
    """Return the labels of any issued canary tokens that appear in the text."""
    return sorted({_ISSUED[m] for m in _TOKEN_RE.findall(text) if m in _ISSUED})
