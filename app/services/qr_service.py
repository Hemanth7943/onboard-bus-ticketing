"""Secure QR payload helpers for issued digital tickets."""
import re
import secrets


class TicketQRError(ValueError):
    pass


class QRService:
    PREFIX = "BMTC-TICKET:"
    TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{32,64}$")

    @classmethod
    def new_token(cls) -> str:
        return secrets.token_urlsafe(32)

    @classmethod
    def encode(cls, token: str) -> str:
        if not cls.TOKEN_RE.fullmatch(token or ""):
            raise TicketQRError("Invalid ticket token.")
        return cls.PREFIX + token

    @classmethod
    def decode(cls, payload: str) -> str:
        if not isinstance(payload, str) or not payload.startswith(cls.PREFIX):
            raise TicketQRError("This QR code is invalid or unknown.")
        token = payload[len(cls.PREFIX):]
        if not cls.TOKEN_RE.fullmatch(token):
            raise TicketQRError("This QR code is invalid or unknown.")
        return token
