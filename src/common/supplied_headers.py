"""HTTP headers supplied by the gateway rather than API callers.

The sets are canonical casefold values. Conversion drops ref-form gateway
headers, demotes inline gateway headers, and execution validation exempts the
same supplied-header union.
"""

from typing import Any

AUTH_HEADER_NAMES = frozenset({
    "x-auth-token",
    "x-security-token",
    "authorization",
})

GATEWAY_SUPPLIED_HEADER_NAMES = frozenset({"content-type"})

SUPPLIED_HEADER_NAMES = AUTH_HEADER_NAMES | GATEWAY_SUPPLIED_HEADER_NAMES


def _is_header_name(name: Any, names: frozenset[str]) -> bool:
    return isinstance(name, str) and name.casefold() in names


def is_auth_header(name: Any) -> bool:
    return _is_header_name(name, AUTH_HEADER_NAMES)


def is_gateway_supplied_header(name: Any) -> bool:
    return _is_header_name(name, GATEWAY_SUPPLIED_HEADER_NAMES)


def is_supplied_header(name: Any) -> bool:
    return _is_header_name(name, SUPPLIED_HEADER_NAMES)
