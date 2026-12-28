"""Document numbers such as REQ/KOL01/26-27/0001."""
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.dialects.postgresql import insert

from app.extensions import db
from app.models.company import Company
from app.models.number_sequence import NumberSequence
from app.models.project import Project

PARTS = ("TYPE", "PROJECT", "FY", "SEQ")


def is_valid_format(number_format: str) -> bool:
    """All four parts are needed: together they make a number unique."""
    names = re.findall(r"\{(\w+)\}", number_format)
    shape = re.fullmatch(r"\{\w+\}([/-]\{\w+\}){3}", number_format)
    return bool(shape) and sorted(names) == sorted(PARTS)


def financial_year(day: date, start_month: int) -> str:
    if start_month == 1:
        return f"{day.year % 100:02d}"
    first = day.year if day.month >= start_month else day.year - 1
    return f"{first % 100:02d}-{(first + 1) % 100:02d}"


def next_number(company: Company, project: Project, prefix: str) -> str:
    """Take the next number. The counter row stays locked until commit, so two
    people never get the same number, and a rollback gives it back."""
    today = datetime.now(ZoneInfo(company.timezone)).date()
    year = financial_year(today, company.financial_year_start_month)
    statement = insert(NumberSequence).values(
        company_id=company.id, project_id=project.id, prefix=prefix,
        financial_year=year, last_value=1,
    )
    value = db.session.scalar(statement.on_conflict_do_update(
        index_elements=["company_id", "project_id", "prefix", "financial_year"],
        set_={"last_value": NumberSequence.last_value + 1},
    ).returning(NumberSequence.last_value))
    return company.document_number_format.format(
        TYPE=prefix, PROJECT=project.code, FY=year, SEQ=f"{value:04d}"
    )
