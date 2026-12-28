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
