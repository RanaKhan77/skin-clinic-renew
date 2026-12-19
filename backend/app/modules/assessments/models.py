"""Assessments, their versions, selections, answers and chosen options (F-07-T1 schema; Master PRD
F-07-T01, F-07-T02; PRD #70 req. 4 to 8; tech spec #70 §Contracts tables 6 to 10, migration
``f_07_initial_assessment``; Master PRD §12 4.3).

Every table belongs to the organisation and a branch (inv#2: ``scoped``; the visit's branch), has the
shared columns, ``version`` and the legacy trace (inv#14), and is audited by the session hook (inv#6).
An assessment keeps the template version it was filled against for life. Its content is kept as
versions, each a full snapshot; versions are append-only and nothing is deleted (inv#5). Reception
observations and free-text answers are clinical text: masked in the audit row (inv#21). Times are UTC.
F-07-T2 writes these tables; F-22 loads the clinic's past answers into them (``origin = migration``).
"""

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, BranchScoped, CoreColumns, LegacyTrace
from app.modules.assessments import rules
from app.modules.masters.models.lists import sources, table_args

ADDED = "(added)"
F22 = "Tbl_QuestionnaireAnswers (A.2 9.14.12; loaded by F-22)"


def _fk(table: str) -> ForeignKey:
    return ForeignKey(f"{table}.id", ondelete="RESTRICT")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


class Assessment(CoreColumns, BranchScoped, LegacyTrace, Base):
    """An initial assessment of a patient on one visit, against one template version (fixed)."""

    __tablename__ = "assessment"

    patient_id: Mapped[int] = mapped_column(BigInteger, _fk("patient"), nullable=False)
    visit_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("visit"), comment="Empty only for an assessment loaded by the migration"
    )
    template_version_id: Mapped[int] = mapped_column(
        BigInteger, _fk("checklist_template_version"), nullable=False, comment="Fixed for life"
    )
    origin: Mapped[str] = mapped_column(
        String(rules.STATUS_LEN), nullable=False, comment="new, update, carry_forward or migration"
    )
    carried_from_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("assessment"), comment="The assessment an Update or a No change came from"
    )

    __table_args__ = table_args(
        "assessment",
        "Added (Master PRD §12 4.3); past answers from Tbl_QuestionnaireAnswers (A.2 9.14.12) by F-22",
        CheckConstraint(_in("origin", rules.ORIGINS), name="origin"),
        CheckConstraint(
            f"origin = '{rules.MIGRATION}' OR visit_id IS NOT NULL", name="visit_unless_migration"
        ),
        CheckConstraint(
            f"({_in('origin', rules.LINKED_ORIGINS)}) = (carried_from_id IS NOT NULL)",
            name="carried_from_when_linked",
        ),
    )


class AssessmentVersion(CoreColumns, BranchScoped, LegacyTrace, Base):
    """One version of an assessment: a full snapshot of its fixed fields, selections and answers, with
    who filled it and when (append-only)."""

    __tablename__ = "assessment_version"
    __audit_masked__ = ("observations",)

    assessment_id: Mapped[int] = mapped_column(BigInteger, _fk("assessment"), nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False, comment="1, 2, 3 ... within the assessment")
    kind: Mapped[str] = mapped_column(
        String(rules.STATUS_LEN), nullable=False, comment="filled, carried_forward, updated or migrated"
    )
    primary_concern_id: Mapped[int | None] = mapped_column(
        BigInteger, _fk("concern"), comment="The primary reason; empty only on a migrated version"
    )
    observations: Mapped[str | None] = mapped_column(Text, comment="Reception observations (clinical text)")
    filled_by: Mapped[int | None] = mapped_column(BigInteger, _fk("app_user"))
    filled_at: Mapped[datetime] = mapped_column(nullable=False)

    __table_args__ = table_args(
        "assessment_version",
        "Added (F-07); one migrated version per past assessment by F-22",
        CheckConstraint(_in("kind", rules.VERSION_KINDS), name="kind"),
        CheckConstraint(
            f"kind = '{rules.MIGRATED}' OR primary_concern_id IS NOT NULL",
            name="primary_concern_unless_migrated",
        ),
        CheckConstraint("number >= 1", name="number_range"),
    )


class AssessmentSelection(CoreColumns, BranchScoped, LegacyTrace, Base):
    """One multiple choice of a version: a secondary concern, a treatment interest or an area."""

    __tablename__ = "assessment_selection"

    assessment_version_id: Mapped[int] = mapped_column(BigInteger, _fk("assessment_version"), nullable=False)
    kind: Mapped[str] = mapped_column(
        String(rules.STATUS_LEN), nullable=False, comment="secondary_concern, treatment_interest or area"
    )
    concern_id: Mapped[int | None] = mapped_column(BigInteger, _fk("concern"))
    treatment_category_id: Mapped[int | None] = mapped_column(BigInteger, _fk("treatment_category"))
    area_id: Mapped[int | None] = mapped_column(BigInteger, _fk("area_of_concern"))

    __table_args__ = table_args(
        "assessment_selection",
        "Added (F-07)",
        CheckConstraint(_in("kind", rules.SELECTION_KINDS), name="kind"),
        CheckConstraint(
            " AND ".join(
                f"(kind = '{kind}') = ({column} IS NOT NULL)"
                for kind, column in rules.SELECTION_COLUMNS.items()
            ),
            name="column_of_kind",
        ),
    )


class AssessmentAnswer(CoreColumns, BranchScoped, LegacyTrace, Base):
    """The answer of a version to one question of its template version (free text, yes/no, or the
    chosen options)."""

    __tablename__ = "assessment_answer"
    __audit_masked__ = ("text_value",)

    assessment_version_id: Mapped[int] = mapped_column(BigInteger, _fk("assessment_version"), nullable=False)
    question_id: Mapped[int] = mapped_column(BigInteger, _fk("checklist_question"), nullable=False)
    text_value: Mapped[str | None] = mapped_column(Text, comment="A free-text answer (clinical text)")
    yes_no: Mapped[bool | None] = mapped_column(Boolean, comment="A yes/no answer")

    __table_args__ = table_args(
        "assessment_answer",
        "Added (Master PRD §12 4.3); past answers from Tbl_QuestionnaireAnswers by F-22",
    )


class AssessmentAnswerOption(CoreColumns, BranchScoped, LegacyTrace, Base):
    """An option chosen in a choice answer."""

    __tablename__ = "assessment_answer_option"

    answer_id: Mapped[int] = mapped_column(BigInteger, _fk("assessment_answer"), nullable=False)
    option_id: Mapped[int] = mapped_column(BigInteger, _fk("checklist_option"), nullable=False)

    __table_args__ = table_args("assessment_answer_option", "Added (F-07)")


# A visit has at most one current assessment (the backstop of the one-per-visit rule).
Index(
    "uq_assessment_visit",
    Assessment.visit_id,
    unique=True,
    postgresql_where=text("is_active AND visit_id IS NOT NULL"),
)
Index("ix_assessment_patient_created", Assessment.patient_id, Assessment.created_at)
Index("ix_assessment_template_version_id", Assessment.template_version_id)
Index("uq_assessment_version_number", AssessmentVersion.assessment_id, AssessmentVersion.number, unique=True)
Index(
    "uq_assessment_selection_value",
    AssessmentSelection.assessment_version_id,
    AssessmentSelection.kind,
    AssessmentSelection.concern_id,
    AssessmentSelection.treatment_category_id,
    AssessmentSelection.area_id,
    unique=True,
    postgresql_nulls_not_distinct=True,
)
Index(
    "uq_assessment_answer_question",
    AssessmentAnswer.assessment_version_id,
    AssessmentAnswer.question_id,
    unique=True,
)
Index("ix_assessment_answer_question_id", AssessmentAnswer.question_id)
Index(
    "uq_assessment_answer_option",
    AssessmentAnswerOption.answer_id,
    AssessmentAnswerOption.option_id,
    unique=True,
)
Index("ix_assessment_answer_option_option_id", AssessmentAnswerOption.option_id)
Index("ix_assessment_selection_concern_id", AssessmentSelection.concern_id)
Index("ix_assessment_selection_area_id", AssessmentSelection.area_id)

sources(
    Assessment,
    patient_id=F22,
    visit_id=F22 + " where the source allows",
    template_version_id=ADDED,
    origin=ADDED,
    carried_from_id=ADDED,
    branch_id=ADDED,
)
sources(
    AssessmentVersion,
    assessment_id=ADDED,
    number=ADDED,
    kind=ADDED,
    primary_concern_id=ADDED,
    observations=ADDED,
    filled_by=F22,
    filled_at=F22,
    branch_id=ADDED,
)
sources(
    AssessmentSelection,
    **{
        c: ADDED
        for c in (
            "assessment_version_id",
            "kind",
            "concern_id",
            "treatment_category_id",
            "area_id",
            "branch_id",
        )
    },
)
sources(
    AssessmentAnswer,
    assessment_version_id=ADDED,
    question_id=F22 + " question key",
    text_value=F22 + " answer value",
    yes_no=F22 + " answer value",
    branch_id=ADDED,
)
sources(AssessmentAnswerOption, answer_id=ADDED, option_id=F22 + " answer value", branch_id=ADDED)
