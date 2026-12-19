"""Checklist templates, their versions, questions and options (F-07-T1; Master PRD F-07-T01; PRD #70
req. 1, 2; tech spec #70 §Contracts tables 2 to 5, migration ``f_07_initial_assessment``; Master PRD §12
4.3).

Every table belongs to the organisation (inv#2: ``scoped``; the clinic has one intake form, not one per
branch), has the shared columns, ``version`` and the legacy trace (inv#14), and is audited by the
session hook (inv#6). Nothing is deleted (inv#5): a question or option is deactivated. The current
version of a template is its highest ``number``; there is no draft and no current flag. A question's
``question_key`` and an option's ``option_key`` stay the same across versions (from their own
sequences), so an assessment can be carried into a later version by key.
"""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Sequence,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CoreColumns, LegacyTrace, OrgScoped
from app.modules.checklists import rules
from app.modules.masters.models.lists import sources, table_args

ADDED = "(added)"
QUESTION_KEY_SEQ = Sequence("checklist_question_key_seq")
OPTION_KEY_SEQ = Sequence("checklist_option_key_seq")


def _fk(table: str) -> ForeignKey:
    return ForeignKey(f"{table}.id", ondelete="RESTRICT")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


class ChecklistTemplate(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A checklist template: a name and a use (reception intake; consultation from F-09)."""

    __tablename__ = "checklist_template"

    name: Mapped[str] = mapped_column(String(rules.NAME_MAX), nullable=False)
    use: Mapped[str] = mapped_column(
        String(rules.USE_MAX), nullable=False, comment="reception_intake (F-07) or consultation (F-09)"
    )

    __table_args__ = table_args(
        "checklist_template",
        "Added (Master PRD §12 4.3); the reception-intake template is created by the migration from "
        "Tbl_Questionnaire (A.1 9.13.9) or by the administrator",
        CheckConstraint(_in("use", rules.USES), name="use"),
    )


class ChecklistTemplateVersion(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A numbered version of a template; the highest number is the current one. A version used by an
    assessment is never changed."""

    __tablename__ = "checklist_template_version"

    template_id: Mapped[int] = mapped_column(BigInteger, _fk("checklist_template"), nullable=False)
    number: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="1, 2, 3 ...; the highest is current"
    )

    __table_args__ = table_args(
        "checklist_template_version",
        "Added (Master PRD §12 4.3); version 1 of the reception intake from Tbl_Questionnaire (A.1 9.13.9)",
        CheckConstraint("number >= 1", name="number_range"),
        UniqueConstraint("template_id", "number"),
    )


class ChecklistQuestion(CoreColumns, OrgScoped, LegacyTrace, Base):
    """A question of a template version: its text, kind, whether it is required and its order."""

    __tablename__ = "checklist_question"

    template_version_id: Mapped[int] = mapped_column(
        BigInteger, _fk("checklist_template_version"), nullable=False
    )
    question_key: Mapped[int] = mapped_column(
        BigInteger,
        QUESTION_KEY_SEQ,
        nullable=False,
        comment="The same in every version of the template; a new question gets a new key",
    )
    text: Mapped[str] = mapped_column(String(rules.QUESTION_TEXT_MAX), nullable=False)
    kind: Mapped[str] = mapped_column(
        String(rules.KIND_MAX), nullable=False, comment="single_choice, multiple_choice, free_text or yes_no"
    )
    required: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = table_args(
        "checklist_question",
        "Source: Tbl_Questionnaire (A.1 9.13.9) for version 1; legacy_id <- qid; copies in later "
        "versions carry no legacy trace",
        CheckConstraint(_in("kind", rules.KINDS), name="kind"),
        UniqueConstraint("template_version_id", "question_key"),
    )


class ChecklistOption(CoreColumns, OrgScoped, LegacyTrace, Base):
    """An option of a choice question, in order."""

    __tablename__ = "checklist_option"

    question_id: Mapped[int] = mapped_column(BigInteger, _fk("checklist_question"), nullable=False)
    option_key: Mapped[int] = mapped_column(
        BigInteger,
        OPTION_KEY_SEQ,
        nullable=False,
        comment="The same in every version of the template; a new option gets a new key",
    )
    label: Mapped[str] = mapped_column(String(rules.OPTION_LABEL_MAX), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)

    __table_args__ = table_args(
        "checklist_option",
        "Source: the distinct answer values of the question in Tbl_QuestionnaireAnswers (A.2 9.14.12, "
        "loaded by F-07-T3), else entered by the clinic",
        UniqueConstraint("question_id", "option_key"),
    )


# One active template per organisation and use.
Index(
    "uq_checklist_template_use",
    ChecklistTemplate.organisation_id,
    ChecklistTemplate.use,
    unique=True,
    postgresql_where=text("is_active"),
)
Index(
    "ix_checklist_question_version_order", ChecklistQuestion.template_version_id, ChecklistQuestion.sort_order
)
Index("ix_checklist_option_question_order", ChecklistOption.question_id, ChecklistOption.sort_order)

sources(ChecklistTemplate, name=ADDED, use=ADDED)
sources(ChecklistTemplateVersion, template_id=ADDED, number=ADDED)
sources(
    ChecklistQuestion,
    template_version_id=ADDED,
    question_key=ADDED,
    text="Tbl_Questionnaire.question",
    kind="Tbl_Questionnaire.type (Selective -> single choice; descriptive -> free text)",
    required=ADDED,
    sort_order="Tbl_Questionnaire.qid (order of the keys)",
)
sources(
    ChecklistOption,
    question_id=ADDED,
    option_key=ADDED,
    label="Tbl_QuestionnaireAnswers answer value (distinct values per question)",
    sort_order=ADDED,
)
