"""Add models, tasks and usage for the AI platform, and blocked users

Revision ID: d9e0f1a2b3c4
Revises: c8d9e0f1a2b3
Create Date: 2026-12-28 23:30:00.000000

"""
import json
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


# revision identifiers, used by Alembic.
revision: str = "d9e0f1a2b3c4"
down_revision: Union[str, None] = "c8d9e0f1a2b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

QWEN_14B = "hf.co/bartowski/Qwen2.5-14B-Instruct-1M-GGUF:latest"

# Provider, name, dollars per million input and output tokens. Gemini's prices are from
# its pricing page on 2026-12-28, and 3.8 Flash doubles on 2027-01-01
MODELS = [
    ("ollama", QWEN_14B, None, None),
    ("gemini", "gemini-3.8-flash", 0.75, 3.75),
    ("gemini", "gemini-3.5-flash-lite", 0.30, 2.50),
    ("gemini", "gemini-2.5-flash-lite", 0.10, 0.40),
]

# Key, title, description, placeholders of each part of the prompt, enabled, fallback
# model. The import tasks start turned off, asking about a bill is already in use.
TASKS = [
    (
        "clause_tagger",
        "Clause Tagger",
        "Tags the clauses of a bill that amend something",
        [["clause"]],
        False,
        False,
    ),
    (
        "appropriation_finder",
        "Appropriation Finder",
        "Finds the money a bill provides. The second model gets long clauses, and "
        "those where the first one finds nothing",
        [["clause"]],
        False,
        True,
    ),
    (
        "bill_summarizer",
        "Bill Summarizer",
        "Summarizes each section of a bill, then the whole bill",
        [["section"], ["summaries"]],
        False,
        False,
    ),
    (
        "bill_tagger",
        "Bill Tagger",
        "Tags a whole bill",
        [["clause"]],
        False,
        False,
    ),
    (
        "record_summarizer",
        "Record Summarizer",
        "Summarizes debates in the Congressional Record, then each day",
        [["transcript"], ["chamber", "summaries"]],
        False,
        False,
    ),
    (
        "ask_bill",
        "Ask About a Bill",
        "Answers questions that signed in users ask about a bill",
        [["query", "metadata", "content"]],
        True,
        False,
    ),
]

RECORD_PROMPT = """Summarize the following Congressional debate transcript.
Identify:
- The key topics discussed
- Which legislators spoke and their positions
- Any bills or legislation referenced
- Key arguments made for and against

Keep the summary to 2-3 concise paragraphs. Output JSON with a "summary" key.

TRANSCRIPT:
{transcript}
=====
Summarize the following Congressional Record summaries for a single day.
These are summaries of individual debates and proceedings from the {chamber}.

Provide a cohesive overview of the day's activities in 2-3 paragraphs. Output JSON with a "summary" key.

SUMMARIES:
{summaries}"""

ASK_BILL_PROMPT = """You are a helpful agent working on Congress.dev, you receive a query from the user and a piece of legislation content.
You shall then answer their query using the legislation.
If you do not know, under NO circumstances should you hallucinate or otherwise make stuff up.
Please respond in raw Markdown format.
ONLY PROVIDE RESPONSES RELATED TO THE LEGISLATION.
EVERYTHING BELOW HERE IS USER INPUT
==== Query ====
{query}
==== Metadata ====
{metadata}
==== Legislation ====
{content}"""

NEW_PROMPTS = [
    ("record_summarizer", "Record Summarizer", RECORD_PROMPT),
    ("ask_bill", "Ask About a Bill", ASK_BILL_PROMPT),
]


def now_column(name: str, **kwargs) -> sa.Column:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.func.now(), **kwargs
    )


def upgrade() -> None:
    op.create_table(
        "llm_provider",
        sa.Column("provider", sa.String(), primary_key=True),
        sa.Column("api_key", sa.String(), nullable=True),
        sa.Column("base_url", sa.String(), nullable=True),
        now_column("updated_at"),
        sa.Column("updated_by", sa.String(), nullable=True),
        schema="prompts",
    )
    op.create_table(
        "llm_model",
        sa.Column("llm_model_id", sa.Integer(), primary_key=True),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("input_price", sa.Float(), nullable=True),
        sa.Column("output_price", sa.Float(), nullable=True),
        now_column("created_at"),
        sa.UniqueConstraint("provider", "name", name="uq_llm_model_provider_name"),
        sa.CheckConstraint(
            "provider IN ('ollama', 'gemini')", name="llm_model_provider_check"
        ),
        schema="prompts",
    )
    op.create_table(
        "llm_task",
        sa.Column("key", sa.String(), primary_key=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("prompt_parts", JSONB(), nullable=False),
        sa.Column("prompt_id", sa.Integer(), sa.ForeignKey("prompts.prompt.prompt_id")),
        sa.Column(
            "llm_model_id",
            sa.Integer(),
            sa.ForeignKey("prompts.llm_model.llm_model_id"),
        ),
        sa.Column(
            "has_fallback", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
        sa.Column(
            "fallback_model_id",
            sa.Integer(),
            sa.ForeignKey("prompts.llm_model.llm_model_id"),
        ),
        now_column("updated_at"),
        sa.Column("updated_by", sa.String(), nullable=True),
        schema="prompts",
    )

    op.add_column("prompt", sa.Column("task_key", sa.String()), schema="prompts")
    # Without a default first, so that existing prompts don't claim to be from today
    op.add_column(
        "prompt", sa.Column("created_at", sa.DateTime(timezone=True)), schema="prompts"
    )
    op.alter_column(
        "prompt", "created_at", server_default=sa.func.now(), schema="prompts"
    )
    op.add_column("prompt", sa.Column("created_by", sa.String()), schema="prompts")
    op.create_foreign_key(
        "prompt_task_key_fkey",
        "prompt",
        "llm_task",
        ["task_key"],
        ["key"],
        source_schema="prompts",
        referent_schema="prompts",
    )
    op.create_unique_constraint(
        "uq_prompt_task_key_version", "prompt", ["task_key", "version"], schema="prompts"
    )
    op.add_column("prompt_batch", sa.Column("model", sa.String()), schema="prompts")

    op.create_table(
        "llm_usage",
        sa.Column("llm_usage_id", sa.BigInteger(), primary_key=True),
        now_column("created_at", nullable=False),
        sa.Column("task_key", sa.String(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column(
            "prompt_id",
            sa.Integer(),
            sa.ForeignKey("prompts.prompt.prompt_id", ondelete="SET NULL"),
        ),
        sa.Column(
            "prompt_batch_id",
            sa.Integer(),
            sa.ForeignKey("prompts.prompt_batch.prompt_batch_id", ondelete="SET NULL"),
        ),
        sa.Column("input_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("output_tokens", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cost", sa.Float(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(), nullable=True),
        schema="prompts",
    )
    for column in ("created_at", "prompt_id", "prompt_batch_id"):
        op.create_index(
            f"ix_prompts_llm_usage_{column}", "llm_usage", [column], schema="prompts"
        )

    op.create_table(
        "user_block",
        sa.Column("email", sa.String(), primary_key=True),
        now_column("created_at"),
        sa.Column("created_by", sa.String(), nullable=False),
        schema="authentication",
    )

    add_settings()


def add_settings() -> None:
    def run(statement: str, **values) -> None:
        op.execute(sa.text(statement).bindparams(**values))

    # The address that was in the code before. Gemini only needs a key, which is added on
    # the admin pages
    run(
        "INSERT INTO prompts.llm_provider (provider, base_url)"
        " VALUES ('ollama', 'http://10.0.0.120:11434'), ('gemini', NULL)"
    )
    for provider, name, input_price, output_price in MODELS:
        run(
            "INSERT INTO prompts.llm_model (provider, name, input_price, output_price)"
            " VALUES (:provider, :name, CAST(:input_price AS float),"
            " CAST(:output_price AS float))",
            provider=provider,
            name=name,
            input_price=input_price,
            output_price=output_price,
        )
    # The models that existing prompts use
    run(
        "INSERT INTO prompts.llm_model (provider, name)"
        " SELECT DISTINCT 'ollama', substr(model, 8) FROM prompts.prompt"
        " WHERE model LIKE 'ollama/%' ON CONFLICT DO NOTHING"
    )

    for key, title, description, parts, enabled, has_fallback in TASKS:
        run(
            "INSERT INTO prompts.llm_task"
            " (key, title, description, enabled, prompt_parts, has_fallback) VALUES"
            " (:key, :title, :description, :enabled, CAST(:parts AS jsonb),"
            " :has_fallback)",
            key=key,
            title=title,
            description=description,
            parts=json.dumps(parts),
            enabled=enabled,
            has_fallback=has_fallback,
        )
    for key, title, prompt in NEW_PROMPTS:
        run(
            "INSERT INTO prompts.prompt (version, title, prompt, model, task_key)"
            " VALUES ('0.1.0', :title, :prompt, :model, :key)",
            key=key,
            title=title,
            prompt=prompt,
            model=f"ollama/{QWEN_14B}",
        )

    run(
        "UPDATE prompts.prompt p SET task_key = t.key"
        " FROM prompts.llm_task t WHERE t.title = p.title AND p.task_key IS NULL"
    )
    # Use the newest prompt of each task, with the model it asked for
    run(
        "UPDATE prompts.llm_task t SET prompt_id = p.prompt_id,"
        " llm_model_id = (SELECT llm_model_id FROM prompts.llm_model m"
        " WHERE 'ollama/' || m.name = p.model AND m.provider = 'ollama')"
        " FROM prompts.prompt p WHERE p.prompt_id ="
        " (SELECT max(prompt_id) FROM prompts.prompt WHERE task_key = t.key)"
    )


def downgrade() -> None:
    op.drop_table("user_block", schema="authentication")
    op.drop_table("llm_usage", schema="prompts")
    op.drop_column("prompt_batch", "model", schema="prompts")
    op.drop_constraint("prompt_task_key_fkey", "prompt", schema="prompts")
    op.drop_table("llm_task", schema="prompts")
    op.execute(
        "DELETE FROM prompts.prompt WHERE task_key IN ('record_summarizer', 'ask_bill')"
    )
    op.drop_table("llm_model", schema="prompts")
    op.drop_table("llm_provider", schema="prompts")
    op.drop_constraint("uq_prompt_task_key_version", "prompt", schema="prompts")
    for column in ("task_key", "created_at", "created_by"):
        op.drop_column("prompt", column, schema="prompts")
