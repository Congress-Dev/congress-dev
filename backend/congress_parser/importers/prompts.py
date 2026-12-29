"""
Runs the tasks that are turned on for the bills they have not looked at yet. Tasks, prompts
and models are chosen on the admin pages.
"""

import logging
from typing import List

from sqlalchemy import and_, select

from congress_db.models import LegislationVersion, Prompt, PromptBatch
from congress_db.session import Session
from congress_parser.prompt_runners.appropriation_finder import appropriation_finder
from congress_parser.prompt_runners.bill_tagger import bill_tagger
from congress_parser.prompt_runners.clause_tagger import clause_tagger
from congress_parser.prompt_runners.crec_summarizer import run_crec_summarizer
from congress_parser.prompt_runners.llm import (
    ModelUnavailable,
    TaskUnavailable,
    get_task,
)
from congress_parser.prompt_runners.section_summarizer import section_summarizer
from congress_parser.utils.logger import LogContext

RUNNERS = {
    "bill_summarizer": section_summarizer,
    "appropriation_finder": appropriation_finder,
    "bill_tagger": bill_tagger,
    "clause_tagger": clause_tagger,
}


def get_outstanding_legis_versions(task_key: str) -> List[int]:
    """
    Get all legislation versions that no prompt of the task was run on, newest first
    """
    session = Session()
    prompt_ids = select(Prompt.prompt_id).where(Prompt.task_key == task_key)
    query = (
        select(LegislationVersion.legislation_version_id)
        .outerjoin(
            PromptBatch,
            and_(
                LegislationVersion.legislation_version_id
                == PromptBatch.legislation_version_id,
                PromptBatch.prompt_id.in_(prompt_ids),
            ),
        )
        .where(PromptBatch.legislation_version_id == None)
        .order_by(LegislationVersion.legislation_version_id.desc())
    )
    results = session.execute(query).scalars().all()
    # Ends the transaction, running the prompts can take days
    session.rollback()
    return results


def run_task(task_key: str) -> None:
    try:
        get_task(task_key)
        outstanding = get_outstanding_legis_versions(task_key)
        logging.info(f"Found {len(outstanding)} versions for {task_key}")
        for legislation_version_id in outstanding:
            # Read again each time, so that changes and turning it off work right away
            RUNNERS[task_key](legislation_version_id, get_task(task_key))
    except (TaskUnavailable, ModelUnavailable) as reason:
        logging.warning(f"Stopped {task_key}: {reason}")


if __name__ == "__main__":
    for key in RUNNERS:
        with LogContext({"prompt": {"name": key}}):
            run_task(key)
    with LogContext({"prompt": {"name": "record_summarizer"}}):
        try:
            run_crec_summarizer()
        except (TaskUnavailable, ModelUnavailable) as reason:
            logging.warning(f"Stopped record_summarizer: {reason}")
