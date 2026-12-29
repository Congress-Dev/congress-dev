import logging
from typing import List
from congress_db.models import (
    LegislationContentTag,
    PromptBatch,
)
from congress_db.session import Session
import json
from congress_parser.utils.logger import LogContext
import jsonschema
from collections import defaultdict

from datetime import datetime
from congress_parser.prompt_runners.llm import ModelUnavailable, Task, run_query
from congress_parser.prompt_runners.utils import (
    discard_batch,
    get_existing_batch_or_content,
    get_legis_by_parent_and_id,
    print_clause,
)

"""
class Categorization(TypedDict):
    tags: List[str]
"""
SCHEMA = {
    "type": "object",
    "properties": {
        "tags": {"type": "array", "items": {"type": "string"}},
    },
}


def normalize_tags(tags: List[str]) -> List[str]:
    # Convert everything to title case
    # Replace underscores with spaces
    # Remove any leading or trailing whitespace
    return list(
        set(
            [
                tag.replace("_", " ").replace(" and ", " & ").strip().title()
                for tag in tags
            ]
        )
    )


def clause_tagger(legis_version_id: int, task: Task):
    with LogContext(
        {"legislation_version": {"legislation_version_id": legis_version_id}}
    ):
        session = Session()
        existing_prompt_batch, prompt, legis_content = get_existing_batch_or_content(
            legis_version_id, task.prompt_id, session
        )
        if existing_prompt_batch:
            return
        legis_by_parent, legis_by_id = get_legis_by_parent_and_id(legis_content)

        prompt_text = task.prompt
        prompt_batch = PromptBatch(
            prompt_id=task.prompt_id,
            model=task.model.full_name,
            legislation_version_id=legis_version_id,
            attempted=0,
            successful=0,
            failed=0,
            skipped=0,
            created_at=datetime.now(),
        )
        session.add(prompt_batch)
        session.commit()
        full_tags = set()
        legis_body = None
        for lc in legis_content:
            if lc.content_type == "legis-body":
                legis_body = lc
                continue
            if lc.content_str and "amended" in lc.content_str:
                prompt_batch.attempted += 1
                try:
                    clause = print_clause(
                        legis_by_id, legis_by_parent, lc.legislation_content_id
                    )
                    query = prompt_text.format(clause=clause)
                    response = run_query(
                        query, task, prompt_batch_id=prompt_batch.prompt_batch_id
                    )
                    resp_dict = json.loads(response.choices[0].message.content)
                    jsonschema.validate(resp_dict, SCHEMA)
                    tags = normalize_tags(resp_dict["tags"])
                    full_tags.update(tags)
                    tag_obj = LegislationContentTag(
                        prompt_batch_id=prompt_batch.prompt_batch_id,
                        legislation_content_id=lc.legislation_content_id,
                        tags=tags,
                    )
                    session.add(tag_obj)
                    logging.debug(f"Tagged {lc.legislation_content_id} with {tags}")
                    prompt_batch.successful += 1
                except ModelUnavailable:
                    discard_batch(session, prompt_batch.prompt_batch_id)
                    raise
                except Exception as e:
                    prompt_batch.failed += 1
                    logging.exception("Failed to tag clause")
                    if full_tags is None:
                        logging.warning("full_tags became None")
                        full_tags = set()
            else:
                prompt_batch.skipped += 1
        # Create the full set of tags for the legis body
        if full_tags:
            tag_obj = LegislationContentTag(
                prompt_batch_id=prompt_batch.prompt_batch_id,
                legislation_content_id=legis_body.legislation_content_id,
                tags=list(full_tags),
            )
            session.add(tag_obj)
        else:
            logging.warning("No tags found for the legislation body")
        prompt_batch.completed_at = datetime.now()
        # Store the prompt batch
        session.add(prompt_batch)
        session.commit()
