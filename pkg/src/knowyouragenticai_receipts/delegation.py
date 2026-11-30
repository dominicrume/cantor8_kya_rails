"""A pointer to a KYA-OS delegation credential, in the form SPEC.md section 6e recommends.

The pointer is `kya-os-delegation:sha256:` followed by exactly 64 lowercase hexadecimal digits,
89 characters in all, which fits `agent_ref` (at most 256). It is a pointer and nothing more:

  * the receipt does not carry the credential, so a stranger must obtain it from the issuer or
    the agent, and with the pointer alone can only confirm that a credential they were HANDED
    matches it, not that it was valid when the receipt was sealed;
  * this function does not compute a KYA-OS digest. It checks the shape of one the caller already
    has (KYA-OS names it `delegationRef`, `sha256:` and 64 hex digits when an id is long), because
    the digest algorithm has not been checked here against KYA-OS's own test vectors;
  * the scheme name is this format's convention. KYA-OS does not define it, and a receipt carrying
    it has not consulted KYA-OS. A verifier still reports `self-attested`.
"""
from __future__ import annotations

import re

__all__ = ["delegation_ref", "is_delegation_ref", "SCHEME"]

SCHEME = "kya-os-delegation:"
_DIGEST = re.compile(r"(?:sha256:)?([0-9a-f]{64})")
_POINTER = re.compile(r"kya-os-delegation:sha256:[0-9a-f]{64}")


def delegation_ref(digest: str) -> str:
    """The pointer for a digest given as 64 lowercase hex digits, or as `sha256:` plus those.

    Refuses anything else rather than repairing it: upper case, a short or long digest, or a
    different hash would produce a pointer that points at nothing, and a receipt is permanent.
    """
    found = _DIGEST.fullmatch(digest) if isinstance(digest, str) else None
    if found is None:
        raise ValueError(
            "a delegation digest is 64 lowercase hexadecimal digits, optionally after 'sha256:'; "
            "it is not repaired, because a pointer to nothing is sealed forever")
    return SCHEME + "sha256:" + found.group(1)


def is_delegation_ref(value: object) -> bool:
    """True if `value` is exactly the pointer form. It says nothing about the credential."""
    return isinstance(value, str) and _POINTER.fullmatch(value) is not None
