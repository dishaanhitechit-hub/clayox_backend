from zoneinfo import available_timezones

from marshmallow import Schema, ValidationError, fields, validate, validates_schema

from app.common.fields import Code, Email, Text, optional_email, phone
from app.common.schemas import PageQuery
from app.core import numbering_engine

GSTIN = r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]\Z"
PAN = r"[A-Z]{5}[0-9]{4}[A-Z]\Z"


class CompanyFields(Schema):
    name = Text(max_length=200, required=True)
    gstin = Text(max_length=15, validate=validate.Regexp(GSTIN, error="Not a valid GSTIN."))
    pan = Text(max_length=10, validate=validate.Regexp(PAN, error="Not a valid PAN."))
    address = Text(max_length=1000)
    email = optional_email()
    phone = phone()

    @validates_schema
    def pan_is_part_of_gstin(self, data, **kwargs):
        if data.get("gstin") and data.get("pan") and data["gstin"][2:12] != data["pan"]:
            raise ValidationError("The PAN does not match the GSTIN.", "pan")


class CompanyCreate(CompanyFields):
    code = Code(max_length=20, required=True)


class CompanyUpdate(CompanyFields):
    row_version = fields.Integer(required=True)


class CompanyOutput(Schema):
    id = fields.UUID()
    code = fields.String()
    name = fields.String()
    gstin = fields.String()
    pan = fields.String()
    address = fields.String()
    email = fields.String()
    phone = fields.String()
    is_active = fields.Boolean()
    created_at = fields.AwareDateTime()
    row_version = fields.Integer()


class CompanySettings(Schema):
    currency = fields.String(required=True, validate=validate.Regexp(r"[A-Z]{3}\Z"))
    timezone = fields.String(required=True)
    financial_year_start_month = fields.Integer(required=True, validate=validate.Range(1, 12))
    # Optional, so that apps made before this setting existed keep working.
    document_number_format = fields.String(metadata={
        "description": "Must contain {TYPE}, {PROJECT}, {FY} and {SEQ}, with separators"
    })
    row_version = fields.Integer(required=True)

    @validates_schema
    def timezone_exists(self, data, **kwargs):
        if data["timezone"] not in available_timezones():
            raise ValidationError("Unknown time zone.", "timezone")

    @validates_schema
    def number_format_is_usable(self, data, **kwargs):
        number_format = data.get("document_number_format")
        if number_format is not None and not numbering_engine.is_valid_format(number_format):
            raise ValidationError(
                "Use {TYPE}, {PROJECT}, {FY} and {SEQ} once each, separated by / or -.",
                "document_number_format",
            )


class AdminCreate(Schema):
    email = Email(required=True)
    full_name = Text(max_length=150, metadata={"description": "Needed for a new account"})
    phone = phone()


CompanyQuery = PageQuery
