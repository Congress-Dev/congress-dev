import enum

from sqlalchemy import (
    Boolean,
    Column,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    DateTime,
    Date,
    UniqueConstraint,
    MetaData,
)
from sqlalchemy.sql import func
from sqlalchemy.dialects.postgresql import JSONB, ARRAY, BIGINT
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
import sqlalchemy as sa
from sqlalchemy.schema import Index

Base = declarative_base()

# This will hold various things related to my appropriation parsing
AppropriationsBase = declarative_base(metadata=MetaData(schema="appropriations"))
PromptsBase = declarative_base(metadata=MetaData(schema="prompts"))
SensitiveBase = declarative_base(metadata=MetaData(schema="sensitive"))
AuthenticationBase = declarative_base(metadata=MetaData(schema="authentication"))

def merge_metadata(*metadata):
    merged = MetaData()
    for metadatum in metadata:
        for table in metadatum.tables.values():
            table.to_metadata(merged)
    return merged

merge_metadata(Base.metadata, AppropriationsBase.metadata)
merge_metadata(Base.metadata, PromptsBase.metadata)
merge_metadata(Base.metadata, SensitiveBase.metadata)
merge_metadata(Base.metadata, AuthenticationBase.metadata)


class Vector(sa.types.UserDefinedType):
    """
    The type of the pgvector extension, for lists of numbers. It's a list to write, and
    compared in SQL: reading it gives text.
    """

    cache_ok = True

    def get_col_spec(self, **kw):
        return "vector"

    def bind_processor(self, dialect):
        def process(value):
            if value is None:
                return None
            return "[" + ",".join(f"{x:.7g}" for x in value) + "]"

        return process


class CastingArray(ARRAY):
    def bind_expression(self, bindvalue):
        return sa.cast(bindvalue, self)


class CRECSection(str, enum.Enum):
    Senate = "Senate"
    House = "House"
    Extensions = "Extensions"
    DailyDigest = "DailyDigest"


class LegislatorJob(str, enum.Enum):
    Senator = "Senator"
    Representative = "Representative"


class LegislatorVoteType(str, enum.Enum):
    yay = "yay"
    nay = "nay"
    present = "present"
    abstain = "abstain"

    @classmethod
    def from_string(cls, string: str) -> "LegislationChamber":
        if string.lower() == "yea":
            return cls.yay
        elif string.lower() == "aye":
            return cls.yay
        elif string.lower() == "nay":
            return cls.nay
        elif string.lower() == "no":
            return cls.nay
        elif string.lower() == "present":
            return cls.present
        elif string.lower() == "not voting":
            return cls.abstain
        else:
            raise ValueError(f"Invalid LegislatorVoteType: {string}")


class LegislationType(str, enum.Enum):
    Bill = "Bill"
    CRes = "Continuing Resolution"
    Res = "Resolution"
    JRes = "Joint Resolution"


class LegislationChamber(str, enum.Enum):
    House = "House"
    Senate = "Senate"

    @classmethod
    def from_string(cls, string: str) -> "LegislationChamber":
        if string.lower() == "house":
            return cls.House
        elif string.lower() == "senate":
            return cls.Senate
        else:
            raise ValueError(f"Invalid chamber: {string}")


# https://www.senate.gov/legislative/KeytoVersionsofPrintedLegislation.htm
class LegislationVersionEnum(str, enum.Enum):
    IS = "IS"  # Introduced in the Senate
    IH = "IH"  # Introduced in the House
    RAS = "RAS"  # Referred with Amendments Senate
    RAH = "RAH"  # Referred with Amendments House
    RFS = "RFS"  # Referred in Senate
    RFH = "RFH"  # Referred in House
    RDS = "RDS"  # Received in Senate
    RHS = "RHS"  # Received in House
    RCS = "RCS"  # Reference Change Senate
    RCH = "RCH"  # Reference Change House
    RS = "RS"  # Reported in the Senate
    RH = "RH"  # Reported in the House
    PCS = "PCS"  # Placed on Calendar Senate
    PCH = "PCH"  # Placed on Calendar House
    CPS = "CPS"  # Considered and Passed Senate
    CPH = "CPH"  # Considered and Passed House
    EAS = "EAS"  # Engrossed amendment Senate
    EAH = "EAH"  # Engrossed amendment House
    ES = "ES"  # Engrossed in the Senate
    EH = "EH"  # Engrossed in the House
    ENR = "ENR"  # Enrolled
    RIS = "RIS"  # Referral Instructions Senate
    RHUC = "RHUC"  # Returned to the House by Unanimous Consent
    CDH = "CDH"  # Committee Discharged House

    @classmethod
    def from_string(cls, string: str) -> "LegislationVersionEnum":
        try:
            return cls(string.upper())
        except ValueError:
            raise ValueError(f"Invalid version: {string}")

    def __eq__(self, value):
        return self.value == value

    def __hash__(self):
        return hash(self.value)


class LegislationVote(Base):
    __tablename__ = "legislation_vote"

    id = Column(Integer, primary_key=True, index=True)
    number = Column(Integer, index=True, nullable=False)
    datetime = Column(DateTime)

    chamber = Column(Enum(LegislationChamber))
    congress_id = Column(
        Integer, ForeignKey("congress.congress_id", ondelete="CASCADE"), index=True
    )

    legislation_id = Column(
        Integer,
        ForeignKey("legislation.legislation_id", ondelete="CASCADE"),
        index=True,
    )

    question = Column(String, index=True)
    independent = Column(JSONB)
    republican = Column(JSONB)
    democrat = Column(JSONB)
    total = Column(JSONB)

    passed = Column(Boolean)


class LegislatorVote(Base):
    __tablename__ = "legislator_vote"

    id = Column(Integer, primary_key=True, index=True)

    legislation_vote_id = Column(
        Integer, ForeignKey("legislation_vote.id", ondelete="CASCADE"), index=True
    )

    legislator_bioguide_id = Column(
        String, ForeignKey("legislator.bioguide_id", ondelete="CASCADE"), index=True
    )

    vote = Column(Enum(LegislatorVoteType))


class UserIdent(SensitiveBase):
    """
    Holds the relationships for the website user
    """

    __tablename__ = "user_ident"

    user_id = Column(String, primary_key=True)
    user_first_name = Column(String, nullable=False)
    user_last_name = Column(String, nullable=False)
    user_state = Column(String, nullable=True)
    user_image = Column(String, nullable=True)

    user_auth_password = Column(String, nullable=True)
    user_auth_google = Column(String, nullable=True)
    user_auth_expiration = Column(DateTime(timezone=False), nullable=True)
    user_auth_cookie = Column(String, nullable=True)


class UserLegislation(SensitiveBase):
    """
    Holds the relationship between User and favorited Legislation
    """

    __tablename__ = "user_legislation"

    user_legislation_id = Column(Integer, primary_key=True)

    user_id = Column(
        String,
        ForeignKey("sensitive.user_ident.user_id", ondelete="CASCADE"),
        index=True,
    )

    legislation_id = Column(
        Integer,
        ForeignKey("legislation.legislation_id", ondelete="CASCADE"),
        index=True,
    )


class UserLegislator(SensitiveBase):
    """
    Holds the relationship between User and favorited Legislator
    """

    __tablename__ = "user_legislator"

    user_legislator_id = Column(Integer, primary_key=True)

    user_id = Column(
        String,
        ForeignKey("sensitive.user_ident.user_id", ondelete="CASCADE"),
        index=True,
    )

    bioguide_id = Column(
        String, ForeignKey("legislator.bioguide_id", ondelete="CASCADE"), index=True
    )


class UserUSCContentFolder(SensitiveBase):
    """
    Folders for grouping tracked sections
    """

    __tablename__ = "user_usc_content_folder"

    user_usc_content_folder_id = Column(Integer, primary_key=True)

    user_id = Column(
        String,
        ForeignKey("sensitive.user_ident.user_id", ondelete="CASCADE"),
        index=True,
    )

    name = Column(String, nullable=False)


class UserUSCContent(SensitiveBase):
    """
    Tracks which sections of the USC a user has favorited
    """

    __tablename__ = "user_usc_content"

    user_usc_content_id = Column(Integer, primary_key=True)

    user_id = Column(
        String,
        ForeignKey("sensitive.user_ident.user_id", ondelete="CASCADE"),
        index=True,
    )
    user_usc_content_folder_id = Column(
        Integer,
        ForeignKey(
            "sensitive.user_usc_content_folder.user_usc_content_folder_id",
            ondelete="CASCADE",
        ),
        index=True,
    )

    usc_ident = Column(String)


class UserInterest(SensitiveBase):
    """
    Natural language interest statement for a user, used to auto-match USC sections
    """

    __tablename__ = "user_interest"

    user_interest_id = Column(Integer, primary_key=True)

    user_id = Column(
        String,
        ForeignKey("sensitive.user_ident.user_id", ondelete="CASCADE"),
        index=True,
    )
    interest_text = Column(String)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class UserInterestUscContent(SensitiveBase):
    """
    USC content sections matched to a user's interest, either automatically or manually
    """

    __tablename__ = "user_interest_usc_content"

    user_interest_usc_content_id = Column(Integer, primary_key=True)

    user_interest_id = Column(
        Integer,
        ForeignKey(
            "sensitive.user_interest.user_interest_id",
            ondelete="CASCADE",
        ),
        index=True,
    )
    usc_ident = Column(String, index=True)
    match_source = Column(String, default="auto")  # 'auto' or 'manual'
    is_active = Column(Boolean, default=True)
    match_rank = Column(Integer, nullable=True)
    created_at = Column(DateTime, server_default=func.now())


class UserLLMQuery(SensitiveBase):
    """
    Acts as a log of all user queries into legislation, for tracking purposes
    """

    __tablename__ = "user_llm_query"

    user_llm_query_id = Column(Integer, primary_key=True)

    user_id = Column(
        String,
        ForeignKey("sensitive.user_ident.user_id", ondelete="CASCADE"),
        index=True,
    )
    legislation_version_id = Column(
        Integer,
        ForeignKey("legislation_version.legislation_version_id", ondelete="CASCADE"),
        index=True,
    )
    query = Column(String, nullable=False, index=True)
    response = Column(String, nullable=False)
    safe = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=False), server_default=func.now())


class Congress(Base):
    """
    Holds the relationships for the Congress sessions
    """

    __tablename__ = "congress"

    congress_id = Column(Integer, primary_key=True)
    session_number = Column(Integer)

    start_year = Column(Integer)
    end_year = Column(Integer)


class Version(Base):

    __tablename__ = "version"

    version_id = Column(Integer, primary_key=True)
    base_id = Column(
        Integer, ForeignKey("version.version_id", ondelete="CASCADE"), index=True
    )

    def to_dict(self):
        boi = {
            "version_id": self.version_id,
            "title": "Legacy Title",
            "base_id": self.base_id,
        }
        return {k: v for (k, v) in boi.items() if v is not None}


class LLMProvider(PromptsBase):
    """
    How to reach a provider of models, as set on the admin pages. The key is only read to
    make calls: never log it, and never return it from an API.
    """

    __tablename__ = "llm_provider"
    __table_args__ = {"schema": "prompts"}
    provider = Column(String, primary_key=True)
    api_key = Column(String, nullable=True)
    base_url = Column(String, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_by = Column(String, nullable=True)


class LLMModel(PromptsBase):
    """
    A model that tasks can use
    """

    __tablename__ = "llm_model"
    __table_args__ = (
        UniqueConstraint("provider", "name", name="uq_llm_model_provider_name"),
        sa.CheckConstraint(
            "provider IN ('ollama', 'gemini')", name="llm_model_provider_check"
        ),
        sa.CheckConstraint(
            "kind = 'text' OR (kind = 'embedding' AND provider = 'ollama')",
            name="llm_model_kind_check",
        ),
        {"schema": "prompts"},
    )
    llm_model_id = Column(Integer, primary_key=True)
    provider = Column(String, nullable=False)
    name = Column(String, nullable=False)  # As the provider calls it
    enabled = Column(Boolean, nullable=False, server_default=sa.true())
    # "text" writes answers, "embedding" turns text into vectors
    kind = Column(String, nullable=False, server_default="text")
    # Only for embedding models: the most tokens it takes, and the words it wants before a
    # text. When empty, KNOWN_MODELS in prompt_runners/embeddings.py has them
    context = Column(Integer, nullable=True)
    document_prefix = Column(String, nullable=True)
    query_prefix = Column(String, nullable=True)
    # US dollars per million tokens, empty for models that cost nothing per token
    input_price = Column(Float, nullable=True)
    output_price = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Prompt(PromptsBase):
    """
    Table for holding the prompts. A prompt that was used is never changed, editing one
    adds a new version, so results keep pointing at the text that made them.
    """

    __tablename__ = "prompt"
    __table_args__ = (
        UniqueConstraint("task_key", "version", name="uq_prompt_task_key_version"),
        {"schema": "prompts"},
    )
    prompt_id = Column(Integer, primary_key=True)
    version = Column(String, nullable=False)
    title = Column(String, nullable=False)
    description = Column(String, nullable=True)
    prompt = Column(String, nullable=False)
    # The model it was written for. What runs is chosen by the task
    model = Column(String, nullable=False)
    task_key = Column(
        String,
        ForeignKey("prompts.llm_task.key", use_alter=True, name="prompt_task_key_fkey"),
        nullable=True,
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    created_by = Column(String, nullable=True)


class LLMTask(PromptsBase):
    """
    Something the platform uses a model for, with the prompt and model it uses now
    """

    __tablename__ = "llm_task"
    __table_args__ = {"schema": "prompts"}
    key = Column(String, primary_key=True)
    title = Column(String, nullable=False)
    description = Column(String, nullable=True)
    enabled = Column(Boolean, nullable=False, server_default=sa.false())
    # The placeholders of each part of the prompt. Parts are separated by "=====". Tasks
    # for embedding models have no parts, and no prompt
    prompt_parts = Column(JSONB, nullable=False)
    prompt_id = Column(Integer, ForeignKey(Prompt.prompt_id), nullable=True)
    llm_model_id = Column(Integer, ForeignKey(LLMModel.llm_model_id), nullable=True)
    # Whether the task can hand difficult items to a second model
    has_fallback = Column(Boolean, nullable=False, server_default=sa.false())
    fallback_model_id = Column(
        Integer, ForeignKey(LLMModel.llm_model_id), nullable=True
    )
    updated_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_by = Column(String, nullable=True)


class Legislation(Base):
    """
    Represents a single piece of legislation, attached will be LegislationVersions
    This will be the one that holds the references to the sponsers/cosponsers
    """

    __tablename__ = "legislation"
    __table_args__ = (
        UniqueConstraint(
            "chamber", "number", "legislation_type", "congress_id", name="unq_bill"
        ),
    )
    legislation_id = Column(Integer, primary_key=True)

    chamber = Column(Enum(LegislationChamber), index=True)
    legislation_type = Column(Enum(LegislationType))

    number = Column(Integer)
    title = Column(String)

    congress_id = Column(
        Integer, ForeignKey("congress.congress_id", ondelete="CASCADE")
    )
    version_id = Column(Integer, ForeignKey("version.version_id", ondelete="CASCADE"))
    versions = relationship("LegislationVersion")

    policy_areas = Column(ARRAY(String), index=True)
    legislative_subjects = Column(ARRAY(String), index=True)

    # updateDate of the bill status file that was imported last
    status_updated_at = Column(DateTime(timezone=False))

    def to_dict(self):
        boi = {
            "bill_id": str(self.legislation_id),
            "chamber": self.chamber.value,
            "bill_type": "BillTypes." + self.legislation_type.value,
            "bill_number": str(self.number),
            "bill_title": self.title,
            "policy_areas": self.policy_areas,
            "legislative_subjects": self.legislative_subjects,
        }
        return {k: v for (k, v) in boi.items() if v is not None}


class LegislationVersion(Base):
    """
    Represents a single version of legislation, as described at one of the 11 possible version types
    """

    __tablename__ = "legislation_version"

    legislation_version_id = Column(Integer, primary_key=True)

    legislation_version = Column(Enum(LegislationVersionEnum), index=True)

    effective_date = Column(Date)

    legislation_id = Column(
        Integer,
        ForeignKey("legislation.legislation_id", ondelete="CASCADE"),
        index=True,
    )
    version_id = Column(
        Integer, ForeignKey("version.version_id", ondelete="CASCADE"), index=True
    )

    created_at = Column(DateTime(timezone=False), server_default=func.now())
    completed_at = Column(DateTime)

    # Which PARSER_VERSION of actions/parser.py went through the amendments last. Empty
    # for versions that were not parsed since this was added.
    parser_version = Column(Integer)
    parsed_at = Column(DateTime(timezone=False))
    # Why that didn't finish. The result of the parser before it is then still there.
    parse_error = Column(String)
    # Which MATCHER_VERSION of sections.py compared the sections with other versions last
    matcher_version = Column(Integer)

    def to_dict(self):
        boi = {
            "bill_version_id": str(self.legislation_version_id),
            "bill_id": str(self.legislation_id),
            "bill_version": self.legislation_version.value.lower(),
        }
        return {k: v for (k, v) in boi.items() if v is not None}


try:
    Index(
        "legis_version",
        LegislationVersion.legislation_version,
        LegislationVersion.legislation_id,
    )
except:
    pass


class PromptBatch(PromptsBase):
    """
    Table for holding the records for which legislation versions have run through a prompt
    """

    __tablename__ = "prompt_batch"
    __table_args__ = {"schema": "prompts"}
    prompt_batch_id = Column(Integer, primary_key=True)
    prompt_id = Column(
        Integer,
        ForeignKey(Prompt.prompt_id, ondelete="CASCADE"),
        index=True,
    )
    legislation_version_id = Column(
        Integer,
        ForeignKey(LegislationVersion.legislation_version_id, ondelete="CASCADE"),
        index=True,
    )

    created_at = Column(DateTime(timezone=False), server_default=func.now())
    completed_at = Column(DateTime(timezone=False), nullable=True)

    # Unique to each prompt, but holds info about how many items in the bill have been attempted
    attempted = Column(Integer, nullable=False, default=0)
    successful = Column(Integer, nullable=False, default=0)  # Generated a response
    failed = Column(Integer, nullable=False, default=0)  # Failed to generate a response
    skipped = Column(
        Integer, nullable=False, default=0
    )  # Skipped due to not matching the predicate
    # The model that was used, which can differ from the one the prompt was written for
    model = Column(String, nullable=True)


class LLMUsage(PromptsBase):
    """
    One row for each call to a model. The task and model are kept as text, so the history
    stays right when those are changed later.
    """

    __tablename__ = "llm_usage"
    __table_args__ = (
        Index("ix_prompts_llm_usage_created_at", "created_at"),
        {"schema": "prompts"},
    )
    llm_usage_id = Column(BIGINT, primary_key=True)
    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    task_key = Column(String, nullable=False)
    provider = Column(String, nullable=False)
    model = Column(String, nullable=False)
    prompt_id = Column(
        Integer, ForeignKey(Prompt.prompt_id, ondelete="SET NULL"), index=True
    )
    # Indexed because importing a bill again deletes its batches
    prompt_batch_id = Column(
        Integer,
        ForeignKey(PromptBatch.prompt_batch_id, ondelete="SET NULL"),
        index=True,
    )
    input_tokens = Column(Integer, nullable=False, server_default="0")
    # Includes the tokens a model spends on thinking, which are billed as output
    output_tokens = Column(Integer, nullable=False, server_default="0")
    # US dollars, at the prices when the call was made
    cost = Column(Float, nullable=True)
    duration_ms = Column(Integer, nullable=False)
    # Kind of error if the call failed
    error = Column(String, nullable=True)


class USCEmbeddingIndex(PromptsBase):
    """
    How far a model is with the vectors of the US Code. Search uses the chosen model once
    it is complete, and the previous one until then.
    """

    __tablename__ = "usc_embedding_index"
    __table_args__ = {"schema": "prompts"}
    llm_model_id = Column(
        Integer,
        ForeignKey(LLMModel.llm_model_id, ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    sections = Column(Integer, nullable=False, server_default="0")
    # Of the last run, which starts at 0 and skips what is unchanged
    sections_done = Column(Integer, nullable=False, server_default="0")
    updated_at = Column(DateTime(timezone=True), server_default=func.now())
    # When it first had all sections
    completed_at = Column(DateTime(timezone=True), nullable=True)


class USCEmbedding(PromptsBase):
    """
    The vector of a part of a section of the US Code, in the latest release
    """

    __tablename__ = "usc_embedding"
    __table_args__ = {"schema": "prompts"}
    llm_model_id = Column(
        Integer,
        ForeignKey(LLMModel.llm_model_id, ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    usc_ident = Column(String, primary_key=True)
    part = Column(Integer, primary_key=True, autoincrement=False)
    # Of the whole section and the settings of the model. It's done again when it changes
    text_hash = Column(String, nullable=False)
    vector = Column(Vector, nullable=False)  # Has a length of 1


class LegislationContent(Base):
    __tablename__ = "legislation_content"

    legislation_content_id = Column(Integer, primary_key=True)

    parent_id = Column(
        Integer, ForeignKey("legislation_content.legislation_content_id")
    )

    lc_ident = Column(String)  # Will be used to identify differences between versions

    order_number = Column(Integer, default=0)

    section_display = Column(String)
    heading = Column(String)
    content_str = Column(String)
    content_type = Column(String)

    legislation_version_id = Column(
        Integer,
        ForeignKey("legislation_version.legislation_version_id", ondelete="CASCADE"),
        index=True,
    )

    # TODO: Fix these to use new names
    def to_dict(self):
        ap = {}
        if hasattr(self, "action_parse"):
            for obj in self.action_parse or []:
                keys = [x for x in obj.keys() if x not in ["changed", "parsed_cite"]]
                ap[keys[0]] = obj.get("changed", False)

        boi = {
            "bill_content_id": self.legislation_content_id,
            "content_type": self.content_type,
            "order": self.order_number,
            "parent": self.parent_id,
            # "number": self.number,
            "display": self.section_display,
            "heading": self.heading,
            "content": self.content_str,
            "version": str(self.legislation_version_id),
            "ap": ap,
        }
        return {k: v for (k, v) in boi.items() if v is not None and v != {}}


class LegislationEmbeddingState(PromptsBase):
    """
    That a model has done the sections of a bill version. Without this, the sections are
    embedded in the next run.
    """

    __tablename__ = "legislation_embedding_state"
    __table_args__ = {"schema": "prompts"}
    legislation_version_id = Column(
        Integer,
        ForeignKey(LegislationVersion.legislation_version_id, ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    llm_model_id = Column(
        Integer,
        ForeignKey(LLMModel.llm_model_id, ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    # The settings of the model that the vectors were made with, and when the amendments
    # had been parsed, because the names of what the bill amends are in the text
    settings_hash = Column(String, nullable=False)
    parsed_at = Column(DateTime, nullable=True)


class LegislationEmbedding(PromptsBase):
    """
    The vector of a part of a section of a bill, of the version that the site shows
    """

    __tablename__ = "legislation_embedding"
    __table_args__ = {"schema": "prompts"}
    legislation_content_id = Column(
        Integer,
        ForeignKey(LegislationContent.legislation_content_id, ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    llm_model_id = Column(
        Integer,
        ForeignKey(LLMModel.llm_model_id, ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    part = Column(Integer, primary_key=True, autoincrement=False)
    # Of the whole section and the settings of the model. It's done again when it changes
    text_hash = Column(String, nullable=False)
    vector = Column(Vector, nullable=False)  # Has a length of 1


class LegislationSectionMatch(Base):
    """
    Where a section of a bill comes from in the earlier versions of the bill. Only bills
    with more than one version have these. See congress_parser/sections.py.
    """

    __tablename__ = "legislation_section_match"

    legislation_content_id = Column(
        Integer,
        ForeignKey("legislation_content.legislation_content_id", ondelete="CASCADE"),
        primary_key=True,
        autoincrement=False,
    )
    legislation_version_id = Column(
        Integer,
        ForeignKey("legislation_version.legislation_version_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    # The most similar section of an earlier version, empty if the section is new
    previous_content_id = Column(
        Integer,
        ForeignKey("legislation_content.legislation_content_id", ondelete="CASCADE"),
        index=True,
    )
    # How it was found: "text", "ident" or "heading"
    method = Column(String)
    # How much of the text of the two sections is the same, from 0 to 1
    similarity = Column(Float)

    # The earliest section in the chain of matches, and its version. It's the section
    # itself if that is new.
    first_content_id = Column(
        Integer,
        ForeignKey("legislation_content.legislation_content_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    first_version_id = Column(
        Integer,
        ForeignKey("legislation_version.legislation_version_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    # How much of the text was anywhere in any earlier version, from 0 to 1. Empty in the
    # first version of the bill.
    carried_over = Column(Float)
    word_count = Column(Integer, nullable=False)


class LegislationActionParse(Base):
    """
    Represents a parsed action in a piece of legislation
    """

    __tablename__ = "legislation_action_parse"

    legislation_action_parse_id = Column(Integer, primary_key=True)

    legislation_version_id = Column(
        Integer,
        ForeignKey("legislation_version.legislation_version_id", ondelete="CASCADE"),
        index=True,
    )

    legislation_content_id = Column(
        Integer,
        ForeignKey("legislation_content.legislation_content_id", ondelete="CASCADE"),
        index=True,
    )

    actions = Column(CastingArray(JSONB))
    citations = Column(CastingArray(JSONB))
    # Why amendments in this text have no diff, as [{"reason": ..., "detail": ...}] with
    # the reasons of actions/apply.py. Empty if there is nothing to report.
    failures = Column(JSONB(none_as_null=True))

    def to_dict(self):
        boi = {
            "action_id": self.legislation_action_parse_id,
            "version_id": self.legislation_version_id,
            "content_id": self.legislation_content_id,
            "actions": self.actions,
            "citations": self.citations,
        }
        return {k: v for (k, v) in boi.items() if v is not None and v != {}}


class LegislationContentTag(Base):
    """
    Represents a tag on a piece of legislation content
    """

    __tablename__ = "legislation_content_tag"

    legislation_content_tag_id = Column(Integer, primary_key=True)
    prompt_batch_id = Column(
        Integer,
        ForeignKey(PromptBatch.prompt_batch_id, ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    legislation_content_id = Column(
        Integer,
        ForeignKey("legislation_content.legislation_content_id", ondelete="CASCADE"),
        index=True,
    )
    tags = Column(ARRAY(String), index=True)


class LegislationVersionTag(Base):
    """
    Represents a tag on a piece of legislation
    """

    __tablename__ = "legislation_version_tag"

    legislation_version_tag_id = Column(Integer, primary_key=True)
    legislation_version_id = Column(
        Integer,
        ForeignKey(LegislationVersion.legislation_version_id, ondelete="CASCADE"),
        index=True,
    )
    tags = Column(ARRAY(String), index=True)
    prompt_batch_id = Column(
        Integer,
        ForeignKey(PromptBatch.prompt_batch_id, ondelete="CASCADE"),
        index=True,
        nullable=True,
    )


class LegislationContentSummary(Base):
    """
    Represents a summary of a piece of legislation content
    """

    __tablename__ = "legislation_content_summary"

    legislation_content_summary_id = Column(Integer, primary_key=True)
    legislation_content_id = Column(
        Integer,
        ForeignKey("legislation_content.legislation_content_id", ondelete="CASCADE"),
        index=True,
    )
    summary = Column(String)
    prompt_batch_id = Column(
        Integer,
        ForeignKey(PromptBatch.prompt_batch_id, ondelete="CASCADE"),
        index=True,
        nullable=True,
    )


class LegislationAction(Base):
    """
    Actions parsed from the bill status xml
    """

    __tablename__ = "legislation_action"
    legislation_action_id = Column(Integer, primary_key=True)
    legislation_id = Column(
        Integer,
        ForeignKey("legislation.legislation_id", ondelete="CASCADE"),
        index=True,
    )
    action_date = Column(Date)
    text = Column(String)
    action_type = Column(String)
    action_code = Column(String)

    source_code = Column(String)
    source_name = Column(String)

    raw = Column(JSONB)
    created_at = Column(DateTime(timezone=False), server_default=func.now())


class LegislationTitle(Base):
    """
    One of the titles of a bill, such as the official title or a short title. Bills that
    others were added to often have a short title for each of them.
    """

    __tablename__ = "legislation_title"

    legislation_title_id = Column(Integer, primary_key=True)
    legislation_id = Column(
        Integer,
        ForeignKey("legislation.legislation_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title = Column(String, nullable=False)
    title_type = Column(String)  # "Official Title as Introduced"
    chamber = Column(String)  # "House" or "Senate", most types don't have one
    version_code = Column(String)  # The version of the text it is from, like "EH"


class LegislationCRSSummary(Base):
    """
    A summary of a version of a bill by the Congressional Research Service
    """

    __tablename__ = "legislation_crs_summary"

    legislation_crs_summary_id = Column(Integer, primary_key=True)
    legislation_id = Column(
        Integer,
        ForeignKey("legislation.legislation_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    version_code = Column(String)  # Their own numbering, "00" is as introduced
    action_date = Column(Date)
    action_description = Column(String)  # "Introduced in House"
    text = Column(String, nullable=False)  # HTML


class LegislationRelatedBill(Base):
    """
    A bill that the House, the Senate or the Congressional Research Service say is related
    """

    __tablename__ = "legislation_related_bill"
    __table_args__ = (
        UniqueConstraint(
            "legislation_id",
            "congress",
            "bill_type",
            "bill_number",
            name="unq_legislation_related_bill",
        ),
    )

    legislation_related_bill_id = Column(Integer, primary_key=True)
    legislation_id = Column(
        Integer,
        ForeignKey("legislation.legislation_id", ondelete="CASCADE"),
        nullable=False,
    )

    # As in the source, because we don't have every bill
    congress = Column(Integer, nullable=False)  # 119, not a congress_id
    bill_type = Column(String, nullable=False)  # "HR"
    bill_number = Column(Integer, nullable=False)
    title = Column(String)
    related_legislation_id = Column(
        Integer,
        ForeignKey("legislation.legislation_id", ondelete="SET NULL"),
        index=True,
    )

    # [{"type": "Identical bill", "identified_by": "CRS"}]
    relationships = Column(JSONB, nullable=False)


class USCRelease(Base):
    """
    Represents a release point of the USCode, as described by the prior release points page
    """

    __tablename__ = "usc_release"

    usc_release_id = Column(Integer, primary_key=True)

    short_title = Column(String)
    effective_date = Column(Date)
    long_title = Column(String)

    # The name on uscode.house.gov, such as 119-162not155: everything up to Public Law
    # 119-162, except for 119-155
    release_point = Column(String, unique=True)
    congress = Column(Integer)
    law_number = Column(Integer)

    created_at = Column(DateTime(timezone=False), server_default=func.now())
    # Not set while it's being imported, or when that failed. Use
    # congress_db.releases to find the latest one that can be used.
    completed_at = Column(DateTime(timezone=False))
    # Releases are only comparable when they were read by the same version
    parser_version = Column(Integer)
    version_id = Column(Integer, ForeignKey("version.version_id", ondelete="CASCADE"))

    def to_dict(self):

        boi = {"usc_release_id": self.usc_release_id, "version_id": self.version_id}
        return {k: v for (k, v) in boi.items() if v is not None and v != {}}


class USCChapter(Base):
    """
    A single chapter in the USC for a given release point
    """

    __tablename__ = "usc_chapter"

    usc_chapter_id = Column(Integer, primary_key=True)

    short_title = Column(String)
    long_title = Column(String)

    document = Column(String)

    usc_ident = Column(String)

    created_at = Column(DateTime(timezone=False), server_default=func.now())

    usc_release_id = Column(
        Integer, ForeignKey("usc_release.usc_release_id", ondelete="CASCADE")
    )
    version_id = Column(
        Integer, ForeignKey("version.version_id", ondelete="CASCADE"), index=True
    )

    def to_dict(self):
        boi = {
            "chapter_id": self.usc_chapter_id,
            "ident": self.usc_ident,
            "number": self.short_title,
            "name": self.long_title,
            "version": self.version_id,
        }
        return {k: v for (k, v) in boi.items() if v is not None}


class USCSection(Base):
    """
    A section of a chapter in the usc code
    """

    __tablename__ = "usc_section"

    usc_section_id = Column(Integer, primary_key=True)

    usc_ident = Column(String)
    usc_guid = Column(String)  # Might be a useless column

    parent_id = Column(
        Integer,
        ForeignKey("usc_section.usc_section_id", ondelete="CASCADE"),
        index=True,
    )

    number = Column(String)
    section_display = Column(String)
    heading = Column(String)

    content_type = Column(String)  # Holds the tag name

    # The same in two releases when the section's text is the same. The notes, which
    # include the source credit, have their own.
    content_hash = Column(String)
    notes_hash = Column(String)
    # A few sections occur more than once under the same usc_ident
    occurrence = Column(Integer)

    usc_chapter_id = Column(
        Integer,
        ForeignKey("usc_chapter.usc_chapter_id", ondelete="CASCADE"),
        index=True,
    )

    version_id = Column(
        Integer, ForeignKey("version.version_id", ondelete="CASCADE"), index=True
    )

    def to_dict(self):
        boi = {
            "section_id": self.usc_section_id,
            "ident": self.usc_ident,
            "number": self.number,
            "display": self.section_display,
            "heading": self.heading,
            "chapter_id": self.usc_chapter_id,
            "version": self.version_id,
        }
        return {k: v for (k, v) in boi.items() if v is not None}


Index("ix_usc_section_version_ident", USCSection.version_id, USCSection.usc_ident)


class USCNote(Base):
    """
    A note to a section, chapter or title, which isn't part of the law's own text.
    These are kept out of usc_content because bills would be applied to them.
    """

    __tablename__ = "usc_note"

    usc_note_id = Column(Integer, primary_key=True)

    # Empty for the notes of the title itself
    usc_section_id = Column(
        Integer,
        ForeignKey("usc_section.usc_section_id", ondelete="CASCADE"),
        index=True,
    )
    usc_chapter_id = Column(
        Integer,
        ForeignKey("usc_chapter.usc_chapter_id", ondelete="CASCADE"),
        nullable=False,
    )
    version_id = Column(
        Integer, ForeignKey("version.version_id", ondelete="CASCADE"), index=True
    )

    order_number = Column(Integer, nullable=False)
    # sourceCredit, footnote, or the topic in the XML, such as amendments
    note_type = Column(String, nullable=False)
    heading = Column(String)
    content_str = Column(String)
    # [start, end, usc_ident] of each reference to the US Code within content_str
    links = Column(JSONB(none_as_null=True))


Index("ix_usc_note_chapter_section", USCNote.usc_chapter_id, USCNote.usc_section_id)


class USCContent(Base):
    """
    A content of a chapter in the usc code
    """

    __tablename__ = "usc_content"

    usc_content_id = Column(Integer, primary_key=True)

    parent_id = Column(Integer, ForeignKey("usc_content.usc_content_id"), index=True)

    usc_ident = Column(String)
    usc_guid = Column(String)  # Might be a useless column

    order_number = Column(Integer, default=0)

    number = Column(String)
    section_display = Column(String)
    heading = Column(String)
    content_str = Column(String)
    content_type = Column(String)
    # As in USCNote. The positions don't count the <usccite> tags in content_str.
    links = Column(JSONB(none_as_null=True))

    usc_section_id = Column(
        Integer,
        ForeignKey("usc_section.usc_section_id", ondelete="CASCADE"),
        index=True,
    )
    version_id = Column(
        Integer, ForeignKey("version.version_id", ondelete="CASCADE"), index=True
    )

    def to_dict(self):
        boi = {
            "content_id": self.usc_content_id,
            "content_type": self.content_type,
            "section_id": self.usc_section_id,
            "order": self.order_number,
            "parent": self.parent_id,
            "ident": self.usc_ident,
            "number": self.number,
            "display": self.section_display,
            "heading": self.heading,
            "content": self.content_str,
            "version": self.version_id,
        }
        return {k: v for (k, v) in boi.items() if v is not None}


try:
    Index("content_ident", USCContent.usc_ident, USCContent.version_id)
except:
    pass


class USCContentDiff(Base):
    """
    A contentdiff of a specific content
    """

    __tablename__ = "usc_content_diff"

    usc_content_diff_id = Column(Integer, primary_key=True)

    usc_ident = Column(String)
    usc_guid = Column(String)  # Might be a useless column

    order_number = Column(Integer)
    number = Column(String)
    section_display = Column(String)
    heading = Column(String)
    content_str = Column(String)
    content_type = Column(String)

    usc_content_id = Column(
        Integer,
        ForeignKey("usc_content.usc_content_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    usc_section_id = Column(
        Integer,
        ForeignKey("usc_section.usc_section_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    usc_chapter_id = Column(
        Integer,
        ForeignKey("usc_chapter.usc_chapter_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    legislation_content_id = Column(
        Integer,
        ForeignKey("legislation_content.legislation_content_id", ondelete="CASCADE"),
        index=True,
    )
    version_id = Column(
        Integer, ForeignKey("version.version_id", ondelete="CASCADE"), index=True
    )

    def to_dict(self):

        boi = {
            "id": self.usc_content_diff_id,
            "content_id": self.usc_content_id,
            "section_id": self.usc_section_id,
            "chapter_id": self.usc_chapter_id,
            "order": self.order_number,
            "number": self.number,
            "display": self.section_display,
            "heading": self.heading,
            "content": self.content_str,
            "version": self.version_id,
        }
        return {k: v for (k, v) in boi.items() if v is not None}


class USCPopularName(Base):
    """
    A single popular name of a codified act.
    Note: Acts can have multiple popular names
    """

    __tablename__ = "usc_popular_name"

    usc_popular_name_id = Column(Integer, primary_key=True)

    name = Column(String)
    public_law_number = Column(String)
    act_date = Column(Date)

    act_congress = Column(Integer)

    usc_release_id = Column(
        Integer, ForeignKey("usc_release.usc_release_id"), index=True
    )

    def to_dict(self):

        boi = {
            "id": self.usc_popular_name_id,
            "name": self.name,
            "public_law_number": self.public_law_number,
            "act_date": self.act_date,
            "act_congress": self.act_congress,
            "usc_release_id": self.usc_release_id,
        }
        return {k: v for (k, v) in boi.items() if v is not None}


class USCActSection(Base):
    """
    A single act section to translate it to a USC section
    """

    __tablename__ = "usc_act_section"

    usc_act_section_id = Column(Integer, primary_key=True)

    act_section = Column(String)
    usc_title = Column(String)  # TODO: Link these directly to the tables?
    usc_section = Column(String)

    usc_popular_name_id = Column(
        Integer, ForeignKey("usc_popular_name.usc_popular_name_id"), index=True
    )

    def to_dict(self):

        boi = {
            "id": self.usc_act_section_id,
            "act_section": self.act_section,
            "usc_title": self.usc_title,
            "usc_section": self.usc_section,
            "usc_popular_name_id": self.usc_popular_name_id,
        }
        return {k: v for (k, v) in boi.items() if v is not None}


class LegislationCommittee(Base):
    """
    A Congressional Committee, for our purposes, a bill may be related to various committees
    """

    __tablename__ = "legislation_committee"

    legislation_committee_id = Column(Integer, primary_key=True)
    congress_id = Column(
        Integer, ForeignKey("congress.congress_id", ondelete="CASCADE"), index=True
    )

    thomas_id = Column(String, index=True)
    committee_id = Column(String, index=True)
    system_code = Column(String)  # Correspond to the systemCode tag in the statuses xml
    chamber = Column(Enum(LegislationChamber))
    name = Column(String, nullable=False)

    committee_type = Column(String)  # Dunno what this is yet
    parent_id = Column(
        Integer,
        ForeignKey(
            "legislation_committee.legislation_committee_id", ondelete="CASCADE"
        ),
        index=True,
    )

    # New fields from YAML
    url = Column(String)
    minority_url = Column(String)
    address = Column(String)
    phone = Column(String)
    rss_url = Column(String)
    jurisdiction = Column(String)
    youtube_id = Column(String)


class LegislatorCommittee(Base):
    """
    A seat on a committee now. The importer replaces them all, there is no history
    """

    __tablename__ = "legislator_committee"

    legislator_committee_id = Column(Integer, primary_key=True)
    bioguide_id = Column(
        String,
        ForeignKey("legislator.bioguide_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    legislation_committee_id = Column(
        Integer,
        ForeignKey(
            "legislation_committee.legislation_committee_id", ondelete="CASCADE"
        ),
        nullable=False,
        index=True,
    )
    rank = Column(Integer)
    title = Column(String)  # Chairman, Ranking Member and so on
    side = Column(String)  # majority or minority


class LegislationCommitteeAssociation(Base):
    """
    Link a bill to a committee, exists only as a joining table
    """

    __tablename__ = "legislation_committee_association"

    committee_association_id = Column(Integer, primary_key=True)

    legislation_committee_id = Column(
        Integer,
        ForeignKey(
            "legislation_committee.legislation_committee_id", ondelete="CASCADE"
        ),
        index=True,
    )

    referred_date = Column(DateTime)
    discharge_date = Column(DateTime)

    legislation_id = Column(
        Integer,
        ForeignKey("legislation.legislation_id", ondelete="CASCADE"),
        index=True,
    )

    congress_id = Column(
        Integer, ForeignKey("congress.congress_id", ondelete="CASCADE"), index=True
    )


class Legislator(Base):
    """
    Represents an individual Legislator, may be filled out via multiple ways
    """

    __tablename__ = "legislator"

    legislator_id = Column(Integer, primary_key=True)

    bioguide_id = Column(
        String, index=True, unique=True
    )  # https://bioguideretro.congress.gov/

    lis_id = Column(String, index=True, nullable=True)

    first_name = Column(String)
    middle_name = Column(String)
    last_name = Column(String)

    job = Column(Enum(LegislatorJob))
    congress_id = Column(ARRAY(Integer), index=False)

    # TODO: Enum?
    party = Column(String, index=True)
    state = Column(String, index=True)
    district = Column(Integer, index=True)

    image_url = Column(String, index=False, nullable=True)
    image_source = Column(String, index=False, nullable=True)

    profile = Column(String, index=False, nullable=True)

    twitter = Column(String, index=False, nullable=True)
    facebook = Column(String, index=False, nullable=True)
    youtube = Column(String, index=False, nullable=True)
    instagram = Column(String, index=False, nullable=True)


class LegislationSponsorship(Base):
    """
    Represents when a legislator sponsors a bill
    """

    __tablename__ = "legislation_sponsorship"

    legislation_sponsorship_id = Column(Integer, primary_key=True)

    legislator_bioguide_id = Column(
        String, ForeignKey("legislator.bioguide_id", ondelete="CASCADE"), index=True
    )

    legislation_id = Column(
        Integer,
        ForeignKey("legislation.legislation_id", ondelete="CASCADE"),
        index=True,
    )
    cosponsor = Column(Boolean, index=True)
    original = Column(Boolean, index=True)

    sponsorship_date = Column(Date)
    sponsorship_withdrawn_date = Column(Date, index=True, nullable=True)


class LegislativeSubject(Base):
    """
    Represents a subject of a bill
    https://www.congress.gov/browse/legislative-subject-terms/118th-congress
    """

    __tablename__ = "legislative_subject"

    legislative_subject_id = Column(Integer, primary_key=True)

    # TODO: Enum?
    # Probably not, since these don't seem to be set in stone
    subject = Column(String, index=True)
    congress_id = Column(
        Integer, ForeignKey("congress.congress_id", ondelete="CASCADE"), index=True
    )

    __table_args__ = (UniqueConstraint("subject", "congress_id", name="unq_leg_subj"),)


class LegislativeSubjectAssociation(Base):
    """
    The join table for legislative subjects and bills
    """

    __tablename__ = "legislative_subject_association"

    legislative_subject_association_id = Column(Integer, primary_key=True)

    legislative_subject_id = Column(
        Integer,
        ForeignKey("legislative_subject.legislative_subject_id", ondelete="CASCADE"),
        index=True,
    )
    legislation_id = Column(
        Integer,
        ForeignKey("legislation.legislation_id", ondelete="CASCADE"),
        index=True,
    )


class LegislativePolicyArea(Base):
    """
    Represents a policy area of a bill
    https://www.congress.gov/browse/legislative-subject-terms/118th-congress
    """

    __tablename__ = "legislative_policy_area"

    legislative_policy_area_id = Column(Integer, primary_key=True)
    name = Column(String, index=True, unique=True)
    congress_id = Column(
        Integer, ForeignKey("congress.congress_id", ondelete="CASCADE"), index=True
    )

    __table_args__ = (UniqueConstraint("name", "congress_id", name="unq_leg_pol"),)


class LegislativePolicyAreaAssociation(Base):
    """
    The join table for legislative policy areas and bills
    """

    __tablename__ = "legislative_policy_area_association"

    legislative_policy_area_association_id = Column(Integer, primary_key=True)

    legislative_policy_area_id = Column(
        Integer,
        ForeignKey(
            "legislative_policy_area.legislative_policy_area_id", ondelete="CASCADE"
        ),
        index=True,
    )
    legislation_id = Column(
        Integer,
        ForeignKey("legislation.legislation_id", ondelete="CASCADE"),
        index=True,
    )

class Appropriation(AppropriationsBase):
    """
    A table for holding detected appropriations
    """

    __tablename__ = "appropriation"

    appropriation_id = Column(Integer, primary_key=True)
    parent_id = Column(Integer, nullable=True)
    legislation_version_id = Column(
        Integer,
        ForeignKey(LegislationVersion.legislation_version_id, ondelete="CASCADE"),
        index=True,
    )
    prompt_batch_id = Column(
        Integer,
        ForeignKey(PromptBatch.prompt_batch_id, ondelete="CASCADE"),
        index=True,
    )
    # This is what we'll mainly use to actually key it off
    legislation_content_id = Column(
        Integer,
        ForeignKey(LegislationContent.legislation_content_id, ondelete="CASCADE"),
        index=True,
    )
    # For text highlighting
    content_str_indicies = Column(ARRAY(Integer), nullable=False, default=[])
    amount = Column(BIGINT, nullable=True)
    new_spending = Column(Boolean, nullable=False, default=False)

    fiscal_years = Column(ARRAY(Integer), nullable=False, default=[], index=True)

    until_expended = Column(Boolean, nullable=False, default=False)
    expiration_year = Column(Integer, nullable=True)

    # Subject to change tbh
    target = Column(String, nullable=True)

    purpose = Column(String, default="")


class CRECIssue(Base):
    """
    One row per daily Congressional Record issue
    """

    __tablename__ = "crec_issue"

    crec_issue_id = Column(Integer, primary_key=True)
    issue_date = Column(Date, unique=True, index=True)
    congress_id = Column(
        Integer, ForeignKey("congress.congress_id", ondelete="CASCADE"), index=True
    )
    package_id = Column(String, unique=True)
    created_at = Column(DateTime(timezone=False), server_default=func.now())

    granules = relationship("CRECGranule", back_populates="issue")


class CRECGranule(Base):
    """
    A discrete item/debate/segment within a daily Congressional Record issue
    """

    __tablename__ = "crec_granule"

    crec_granule_id = Column(Integer, primary_key=True)
    crec_issue_id = Column(
        Integer,
        ForeignKey("crec_issue.crec_issue_id", ondelete="CASCADE"),
        index=True,
    )
    granule_id = Column(String, unique=True)
    section = Column(Enum(CRECSection), index=True)
    title = Column(String)
    page_start = Column(String, nullable=True)
    page_end = Column(String, nullable=True)
    order_number = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=False), server_default=func.now())

    issue = relationship("CRECIssue", back_populates="granules")
    speeches = relationship("CRECSpeech", back_populates="granule")


class CRECSpeech(Base):
    """
    Individual speech segment within a granule, with speaker attribution
    """

    __tablename__ = "crec_speech"

    crec_speech_id = Column(Integer, primary_key=True)
    crec_granule_id = Column(
        Integer,
        ForeignKey("crec_granule.crec_granule_id", ondelete="CASCADE"),
        index=True,
    )
    speaker_raw = Column(String, nullable=True)
    legislator_bioguide_id = Column(
        String,
        ForeignKey("legislator.bioguide_id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    order_number = Column(Integer, default=0)
    content_text = Column(String)
    word_count = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=False), server_default=func.now())

    granule = relationship("CRECGranule", back_populates="speeches")
    bill_references = relationship("CRECBillReference", back_populates="speech")


class CRECBillReference(Base):
    """
    Bill citations found within speech text in the Congressional Record
    """

    __tablename__ = "crec_bill_reference"

    crec_bill_reference_id = Column(Integer, primary_key=True)
    crec_speech_id = Column(
        Integer,
        ForeignKey("crec_speech.crec_speech_id", ondelete="CASCADE"),
        index=True,
    )
    legislation_id = Column(
        Integer,
        ForeignKey("legislation.legislation_id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    cite_text = Column(String)
    cite_type = Column(String)
    start_offset = Column(Integer)
    end_offset = Column(Integer)

    speech = relationship("CRECSpeech", back_populates="bill_references")


class CRECSummary(PromptsBase):
    """
    LLM-generated summaries of Congressional Record debates
    """

    __tablename__ = "crec_summary"
    __table_args__ = {"schema": "prompts"}

    crec_summary_id = Column(Integer, primary_key=True)
    crec_granule_id = Column(
        Integer,
        ForeignKey("crec_granule.crec_granule_id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    crec_issue_id = Column(
        Integer,
        ForeignKey("crec_issue.crec_issue_id", ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    summary = Column(String)
    summary_type = Column(String)
    prompt_batch_id = Column(
        Integer,
        ForeignKey(PromptBatch.prompt_batch_id, ondelete="CASCADE"),
        index=True,
        nullable=True,
    )
    created_at = Column(DateTime(timezone=False), server_default=func.now())


class AmendmentStatus(str, enum.Enum):
    """
    What became of an amendment. The source only has the text of each action, so this
    is worked out from the wording, see congress_parser.importers.amendments
    """

    submitted = "submitted"  # Filed, but never taken up
    proposed = "proposed"  # Taken up, with no result yet
    agreed = "agreed"
    rejected = "rejected"
    tabled = "tabled"
    withdrawn = "withdrawn"
    fell = "fell"  # Lost its place when something else was decided
    out_of_order = "out_of_order"


class LegislationAmendment(Base):
    """
    An amendment offered in either chamber to a bill, or to another amendment
    """

    __tablename__ = "legislation_amendment"
    __table_args__ = (
        UniqueConstraint("congress_id", "chamber", "number", name="unq_amendment"),
    )

    legislation_amendment_id = Column(Integer, primary_key=True)
    congress_id = Column(
        Integer,
        ForeignKey("congress.congress_id", ondelete="CASCADE"),
        nullable=False,
    )
    chamber = Column(Enum(LegislationChamber), nullable=False)
    number = Column(Integer, nullable=False)

    # The bill as the source names it, such as "HCONRES" and 14. legislation_id is
    # only there when we have that bill.
    bill_type = Column(String, nullable=False)
    bill_number = Column(Integer, nullable=False)
    legislation_id = Column(
        Integer,
        ForeignKey("legislation.legislation_id", ondelete="SET NULL"),
        index=True,
    )
    # The bill version it was written against, which the source does not say
    base_legislation_version_id = Column(
        Integer,
        ForeignKey("legislation_version.legislation_version_id", ondelete="SET NULL"),
        index=True,
    )
    # The amendment this one amends
    parent_amendment_id = Column(
        Integer,
        ForeignKey(
            "legislation_amendment.legislation_amendment_id", ondelete="SET NULL"
        ),
        index=True,
    )

    purpose = Column(String)
    description = Column(String)
    status = Column(Enum(AmendmentStatus), nullable=False, index=True)
    submitted_date = Column(Date)
    proposed_date = Column(Date)
    latest_action_date = Column(Date)
    latest_action_text = Column(String)

    # Kept with its line breaks and indentation. It is a copy, because importing a day
    # of the Congressional Record again replaces the entry it came from.
    text = Column(String)
    crec_granule_id = Column(
        Integer,
        ForeignKey("crec_granule.crec_granule_id", ondelete="SET NULL"),
        index=True,
    )

    source_updated_at = Column(DateTime(timezone=False))
    created_at = Column(DateTime(timezone=False), server_default=func.now())


class LegislationAmendmentSponsorship(Base):
    """
    Represents when a legislator sponsors an amendment
    """

    __tablename__ = "legislation_amendment_sponsorship"

    legislation_amendment_sponsorship_id = Column(Integer, primary_key=True)
    legislation_amendment_id = Column(
        Integer,
        ForeignKey(
            "legislation_amendment.legislation_amendment_id", ondelete="CASCADE"
        ),
        index=True,
        nullable=False,
    )
    legislator_bioguide_id = Column(
        String,
        ForeignKey("legislator.bioguide_id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    cosponsor = Column(Boolean, nullable=False)
    original = Column(Boolean)
    sponsorship_date = Column(Date)
    sponsorship_withdrawn_date = Column(Date)


class LegislationAmendmentAction(Base):
    """
    Something that happened to an amendment, with the vote if there was one
    """

    __tablename__ = "legislation_amendment_action"

    legislation_amendment_action_id = Column(Integer, primary_key=True)
    legislation_amendment_id = Column(
        Integer,
        ForeignKey(
            "legislation_amendment.legislation_amendment_id", ondelete="CASCADE"
        ),
        index=True,
        nullable=False,
    )
    order_number = Column(Integer, nullable=False)  # 0 is the oldest
    action_date = Column(Date)
    text = Column(String)
    action_type = Column(String)

    roll_number = Column(Integer)
    yeas = Column(Integer)
    nays = Column(Integer)
    # Only there when we have that vote
    legislation_vote_id = Column(
        Integer,
        ForeignKey("legislation_vote.id", ondelete="SET NULL"),
        index=True,
    )


class User(AuthenticationBase):
    __tablename__ = "user"

    id = Column(String, primary_key=True, default=lambda: str(func.gen_random_uuid()))
    name = Column(String, nullable=True)
    email = Column(String, unique=True, nullable=False)
    email_verified = Column(DateTime, nullable=True)
    image = Column(String, nullable=True)
    # "admin" can use the admin pages; everyone else is a "user"
    role = Column(String, nullable=False, server_default="user")

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    accounts = relationship("Account", back_populates="user", cascade="all, delete-orphan")
    sessions = relationship("Session", back_populates="user", cascade="all, delete-orphan")


class UserBlock(AuthenticationBase):
    """
    Emails that can't sign in or use an account, on either site
    """

    __tablename__ = "user_block"

    email = Column(String, primary_key=True)  # Lower case
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    created_by = Column(String, nullable=False)


class Account(AuthenticationBase):
    __tablename__ = "account"
    __table_args__ = (
        UniqueConstraint("provider", "provider_account_id", name="account_pk"),
    )

    provider = Column(String, primary_key=True)
    provider_account_id = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("authentication.user.id", ondelete="CASCADE"), nullable=False)
    type = Column(String, nullable=False)
    refresh_token = Column(String, nullable=True)
    access_token = Column(String, nullable=True)
    expires_at = Column(Integer, nullable=True)
    token_type = Column(String, nullable=True)
    scope = Column(String, nullable=True)
    id_token = Column(String, nullable=True)
    session_state = Column(String, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="accounts")


class Session(AuthenticationBase):
    __tablename__ = "session"

    session_token = Column(String, primary_key=True, unique=True)
    user_id = Column(String, ForeignKey("authentication.user.id", ondelete="CASCADE"), nullable=False)
    expires = Column(DateTime(timezone=True), nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="sessions")


class VerificationToken(AuthenticationBase):
    __tablename__ = "verification_token"
    __table_args__ = (
        UniqueConstraint("identifier", "token", name="verification_token_pk"),
    )

    identifier = Column(String, primary_key=True)
    token = Column(String, primary_key=True)
    expires = Column(DateTime(timezone=True), nullable=False)