"""Input fields used by several modules."""
from marshmallow import ValidationError, fields, validate


class Text(fields.String):
    """Text without surrounding spaces. Empty optional text becomes null."""

    def __init__(self, *, max_length: int, **kwargs):
        self.max_length = max_length
        if not kwargs.get("required"):
            kwargs.setdefault("load_default", None)
            kwargs.setdefault("allow_none", True)
        super().__init__(**kwargs)

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs).strip()
        if "\x00" in value:
            raise ValidationError("Contains characters that are not allowed.")
        if len(value) > self.max_length:
            raise ValidationError(f"Longer than {self.max_length} characters.")
        if not value:
            if self.required:
                raise ValidationError("This field is required.")
            return None
        return value


class Code(Text):
    """Short upper-case code, used in document numbers."""

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs).upper()
        validate.Regexp(r"[A-Z0-9][A-Z0-9_-]*\Z", error=(
            "Use only letters, numbers, - and _."
        ))(value)
        return value


class Upper(Text):
    """Official numbers that are written in capitals, such as a GSTIN."""

    def _deserialize(self, value, attr, data, **kwargs):
        value = super()._deserialize(value, attr, data, **kwargs)
        return value and value.upper()


def _official(pattern: str, name: str, length: int, **kwargs) -> Upper:
    return Upper(max_length=length, validate=validate.Regexp(
        pattern + r"\Z", error=f"Not a valid {name}."), **kwargs)


def gstin() -> Upper:
    return _official(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]", "GSTIN", 15)


def pan() -> Upper:
    return _official(r"[A-Z]{5}[0-9]{4}[A-Z]", "PAN", 10)


def gst_state(**kwargs) -> Text:
    return Text(max_length=2, validate=validate.Regexp(
        r"(0[1-9]|[12][0-9]|3[0-8]|97|99)\Z", error="Not a valid GST state code."), **kwargs)


def ifsc() -> Upper:
    return _official(r"[A-Z]{4}0[A-Z0-9]{6}", "IFSC", 11, required=True)


def _two_decimals(value) -> None:
    # Not round(): that fails on very large numbers.
    if value.normalize().as_tuple().exponent < -2:
        raise ValidationError("Use at most two decimals.")


def quantity(*, least=None, **kwargs) -> fields.Decimal:
    """Up to three decimals, for units such as tonnes."""
    def three_decimals(value):
        if value.normalize().as_tuple().exponent < -3:
            raise ValidationError("Use at most three decimals.")
    return fields.Decimal(as_string=True, validate=[
        validate.Range(least or 0, 10 ** 9, min_inclusive=least is not None), three_decimals,
    ], **kwargs)


def money(**kwargs) -> fields.Decimal:
    """Sent as text. More than two decimals are refused, never rounded away."""
    return fields.Decimal(as_string=True, validate=[
        validate.Range(0, 10 ** 15), _two_decimals], **kwargs)


def percent(**kwargs) -> fields.Decimal:
    return fields.Decimal(as_string=True, validate=[
        validate.Range(0, 100), _two_decimals], **kwargs)


class Email(fields.Email):
    """Lower-case email, so one person cannot get two accounts."""

    def _deserialize(self, value, attr, data, **kwargs):
        if isinstance(value, str):
            value = value.strip().lower()
        value = super()._deserialize(value, attr, data, **kwargs)
        validate.Length(max=254)(value)
        return value


def optional_email(**kwargs) -> Email:
    return Email(load_default=None, allow_none=True, **kwargs)


def phone() -> Text:
    return Text(max_length=20, validate=validate.Regexp(
        r"\+?[0-9][0-9 -]{5,18}\Z", error="Not a valid phone number."
    ))
