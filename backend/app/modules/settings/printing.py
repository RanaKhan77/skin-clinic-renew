"""The print header, paper size per print and footer texts (F-03-T04; REQ-PRT-002, REQ-PRT-003,
REQ-PRT-006; PRD #19 req. 10, 12; tech spec #19 req. 10).

One source per field, nothing stored twice (decided in definition):

- clinic name, logo and header lines: F-02 branding, the branch's value when it sets one (a blank
  value is not set), else the organisation's; the name finally falls back to the organisation's
  name;
- address, phone, email, GSTIN and drug licence numbers: always the branch's own fields;
- paper size per print (``print.paper.<print>``) and the declaration and terms text
  (``print.declaration_text``, ``print.terms_text``): organisation settings of the registry.

Later print features (F-11, F-15) call these functions; no header text is written into a template.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.core.request_context import Actor
from app.core.scoping import ensure_visible
from app.modules.org.models import Branch, Organisation
from app.modules.settings.service import get_setting

PAPER_KEY = "print.paper.{}"


@dataclass(frozen=True)
class PrintHeader:
    branch_id: int
    name: str
    logo_file_id: int | None
    header_lines: list[str]
    address: str | None
    phone: str | None
    email: str | None
    gstin: str | None
    drug_licence_numbers: str | None


@dataclass(frozen=True)
class FooterTexts:
    declaration: str | None
    terms: str | None


def _set(value: object) -> bool:
    """A branding value counts as set unless it is null or blank."""
    return value is not None and not (isinstance(value, str) and not value.strip())


def _lines(text: str | None) -> list[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def print_header(db: Session, *, organisation_id: int, branch_id: int) -> PrintHeader:
    """The header for prints of ``branch_id``. A branch of another organisation, or no such
    branch, raises ``NotFound`` (inv#2)."""
    organisation = db.get(Organisation, organisation_id)
    branch = db.scalar(
        select(Branch).where(Branch.id == branch_id, Branch.organisation_id == organisation_id)
    )
    if organisation is None or branch is None:
        raise NotFound("Record not found.")

    def branding(field: str) -> object:
        own = getattr(branch, field)
        return own if _set(own) else getattr(organisation, field)

    name = branding("display_name")
    lines = branding("bill_header_lines")
    logo = branding("logo_file_id")
    return PrintHeader(
        branch_id=branch.id,
        name=str(name).strip() if _set(name) else organisation.name,
        logo_file_id=logo if isinstance(logo, int) else None,
        header_lines=_lines(lines if isinstance(lines, str) else None),
        address=branch.address,
        phone=branch.phone,
        email=branch.email,
        gstin=branch.gstin,
        drug_licence_numbers=branch.drug_licence_numbers,
    )


def header_for(db: Session, actor: Actor, branch_id: int) -> PrintHeader:
    """The header of a branch the actor may see; another organisation's or an invisible branch
    answers 404 (inv#2)."""
    ensure_visible(db.get(Branch, branch_id), actor)
    if not actor.can_see_branch(branch_id):  # a branch row has no branch_id of its own
        raise NotFound("Record not found.")
    return print_header(db, organisation_id=actor.organisation_id, branch_id=branch_id)


def paper_size(db: Session, organisation_id: int, print_code: str) -> str:
    """The paper size (``A4`` or ``A5``) of a print of Master PRD §10.1. An unknown print raises
    ``KeyError``, as reading any undeclared setting does."""
    return str(get_setting(PAPER_KEY.format(print_code), organisation_id=organisation_id, db=db))


def footer_texts(db: Session, organisation_id: int) -> FooterTexts:
    """The declaration and terms text printed at the foot of bills (null when not set)."""
    declaration = get_setting("print.declaration_text", organisation_id=organisation_id, db=db)
    terms = get_setting("print.terms_text", organisation_id=organisation_id, db=db)
    return FooterTexts(
        declaration=declaration if _set(declaration) else None,
        terms=terms if _set(terms) else None,
    )
