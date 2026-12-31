"""Camera addresses without their secrets (specs/006-plate-cameras, FR-017)."""

import re
from urllib.parse import unquote, urlsplit, urlunsplit

MASK = "***"
_SECRET_PARAM = re.compile(
    r"([?&;](?:user(?:name)?|usr|login|account|pass(?:word|wd)?|pwd|psw|"
    r"auth|token|key|secret)=)[^&;#]*",
    re.IGNORECASE,
)


def split_credentials(address):
    """``(address without user:password@, username, password)``."""
    try:
        parts = urlsplit(address or "")
    except ValueError:
        return address, "", ""
    userinfo, found, host = parts.netloc.rpartition("@")
    if not found:
        return address, "", ""
    username, _sep, password = userinfo.partition(":")
    return (
        urlunsplit(parts._replace(netloc=host)),
        unquote(username),
        unquote(password),
    )


def mask_address(address):
    """The address as shown to users and kept in the change history."""
    clean = split_credentials(address)[0]
    return _SECRET_PARAM.sub(rf"\g<1>{MASK}", clean or "")
