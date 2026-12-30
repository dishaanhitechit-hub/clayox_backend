from marshmallow import Schema, ValidationError, fields, post_load, validate, validates_schema

from app.common.fields import Code, Text, Upper, gstin, ifsc, optional_email, pan, phone
from app.common.schemas import PageQuery

STATE_CODE = r"(0[1-9]|[12][0-9]|3[0-8]|97|99)\Z"


class SupplierFields(Schema):
    name = Text(max_length=200, required=True)
    gstin = gstin()
    pan = pan()
    state_code = Text(max_length=2, validate=validate.Regexp(
        STATE_CODE, error="Not a valid GST state code."), metadata={
            "description": "Taken from the GSTIN when there is one", "example": "19"})
    address = Text(max_length=1000)
    contact_person = Text(max_length=150)
    email = optional_email()
    phone = phone()
    payment_terms = Text(max_length=500)

    @validates_schema(skip_on_field_errors=True)
    def parts_match_the_gstin(self, data, **kwargs):
        number = data["gstin"]
        if number and data["pan"] and number[2:12] != data["pan"]:
            raise ValidationError("The PAN does not match the GSTIN.", "pan")
        if number and data["state_code"] and number[:2] != data["state_code"]:
            raise ValidationError("The state does not match the GSTIN.", "state_code")

    @post_load
    def fill_from_gstin(self, data, **kwargs):
        if data["gstin"]:
            data["state_code"], data["pan"] = data["gstin"][:2], data["gstin"][2:12]
        return data


class SupplierCreate(SupplierFields):
    code = Code(max_length=30, required=True)


class SupplierUpdate(SupplierFields):
    row_version = fields.Integer(required=True)


SupplierQuery = PageQuery


class SupplierOutput(Schema):
    id = fields.UUID()
    code = fields.String()
    name = fields.String()
    gstin = fields.String()
    pan = fields.String()
    state_code = fields.String()
    address = fields.String()
    contact_person = fields.String()
    email = fields.String()
    phone = fields.String()
    payment_terms = fields.String()
    bank_account_masked = fields.Function(
        lambda row: row.bank_account_last4 and f"****{row.bank_account_last4}",
        metadata={"type": "string", "description": "Null when no bank details were saved"})
    is_active = fields.Boolean()
    created_at = fields.AwareDateTime()
    row_version = fields.Integer()


class BankDetails(Schema):
    account_holder = Text(max_length=150, required=True)
    bank_name = Text(max_length=150, required=True)
    branch = Text(max_length=150)
    ifsc = ifsc()
    account_number = Upper(max_length=34, required=True, validate=validate.Regexp(
        r"[A-Z0-9]{9,34}\Z", error="Use 9 or more digits, without spaces."))


class BankDetailsInput(BankDetails):
    row_version = fields.Integer(required=True, metadata={
        "description": "The supplier's row_version"})


class BankDetailsOutput(BankDetails):
    row_version = fields.Integer()
