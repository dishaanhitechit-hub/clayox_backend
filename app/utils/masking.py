"""Hide secrets before anything is stored in history or audit tables."""

MASK = "***"
SENSITIVE_PARTS = (
    "password", "secret", "token", "api_key", "authorization",
    "account_number", "bank_account",
)
# Short names that also occur inside ordinary words, such as footpath.
SENSITIVE_WORDS = {"otp", "ifsc"}


def is_sensitive(name: str) -> bool:
    name = name.lower()
    return (any(part in name for part in SENSITIVE_PARTS)
            or not SENSITIVE_WORDS.isdisjoint(name.split("_")))


def mask(value, extra: frozenset[str] = frozenset(), marker=lambda item: MASK):
    """marker(item) gives the text shown instead of a secret."""
    if isinstance(value, dict):
        return {
            key: marker(item) if item is not None and (is_sensitive(str(key)) or key in extra)
            else mask(item, extra, marker)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [mask(item, extra, marker) for item in value]
    return value
