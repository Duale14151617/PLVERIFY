"""Signed verification tokens: <public_id hex>.<HMAC signature>.

The server checks the signature BEFORE touching the database, so guessed
or forged codes never reach a lookup.
"""
import base64
import hashlib
import hmac
import uuid

from django.conf import settings


def _sig(public_id_hex: str) -> str:
    mac = hmac.new(
        settings.VERIFY_SIGNING_KEY.encode(), public_id_hex.encode(), hashlib.sha256
    ).digest()[:16]  # 128 bits is plenty and keeps the QR small
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode()


def make_token(public_id: uuid.UUID) -> str:
    h = public_id.hex
    return f"{h}.{_sig(h)}"


def parse_token(token: str):
    """Return the UUID if the signature is valid, else None."""
    try:
        h, sig = token.split(".", 1)
        public_id = uuid.UUID(hex=h)
    except (ValueError, AttributeError):
        return None
    if not hmac.compare_digest(sig, _sig(public_id.hex)):
        return None
    return public_id


def verify_url(document) -> str:
    return f"{settings.VERIFY_BASE_URL}/v/{make_token(document.public_id)}"
