"""The print record: one ``document_print`` row per copy of a print (F-11-T3; PRD #95 req. 18; REQ-PRT-005,
REQ-PRT-008; tech spec #95 §Architecture, Prints; Open architecture decision 9).

Copy 1 is the original; every later copy of the same document, printed or downloaded, is DUPLICATE. The
copy number is counted here, never from the audit log (which is change history, not a business authority),
under a transaction advisory lock on the document, so two simultaneous first copies get copies 1 and 2.
The row holds only the kind, the record id, the copy and the purpose; the session hook audits it in the
same transaction without any value of the document (REQ-PRT-008, inv#21).
"""

import hashlib

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.request_context import Actor
from app.modules.billing.models import DOCUMENT_KINDS, PURPOSES, DocumentPrint


def lock_key(organisation_id: int, kind: str, document_id: int) -> int:
    """The signed 64-bit advisory key of one document, worked out here so no value is sent to the
    database as text (as ``daylock.lock_key``)."""
    digest = hashlib.blake2b(
        f"billing.print:{organisation_id}:{kind}:{document_id}".encode(), digest_size=8
    ).digest()
    return int.from_bytes(digest, "big", signed=True)


def record_print(db: Session, actor: Actor, kind: str, document_id: int, branch_id: int, purpose: str) -> int:
    """Record one copy of ``kind`` ``document_id`` (at ``branch_id``) and answer its copy number: 1 for the
    first print or download, 2, 3 ... for every later one (all DUPLICATE). The caller commits."""
    if kind not in DOCUMENT_KINDS or purpose not in PURPOSES:
        raise AppError("This print is not available.", code="invalid_value", status_code=422, field="kind")
    db.execute(select(func.pg_advisory_xact_lock(lock_key(actor.organisation_id, kind, document_id))))
    last = db.scalar(
        select(func.max(DocumentPrint.copy_number)).where(
            DocumentPrint.organisation_id == actor.organisation_id,
            DocumentPrint.document_kind == kind,
            DocumentPrint.document_id == document_id,
        )
    )
    row = DocumentPrint(
        organisation_id=actor.organisation_id,
        branch_id=branch_id,
        document_kind=kind,
        document_id=document_id,
        copy_number=(last or 0) + 1,
        purpose=purpose,
    )
    with db.begin_nested():
        db.add(row)
        db.flush()
    return row.copy_number
