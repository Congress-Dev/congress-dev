"""
Updates the vectors that find related sections when someone searches within a bill, with
the model that is chosen for the task "Search in Bills" on the admin pages. Only does the
version of each bill that the site shows, newest first. It can be stopped, and continues
where it was. After the first time it only does bills that are new or changed.

    python3 -m congress_parser.importers.bill_embeddings
    python3 -m congress_parser.importers.bill_embeddings --limit 1000
"""

import argparse
import logging
import sys

from congress_db.session import Session
from congress_parser.bill_search import update_vectors
from congress_parser.prompt_runners.embeddings import EmbeddingError
from congress_parser.prompt_runners.llm import ModelUnavailable, TaskUnavailable


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--limit", type=int, help="The most bills to do")
    args = parser.parse_args()
    try:
        counts = update_vectors(Session(), limit=args.limit)
        logging.info("{bills} bills to do, {sections} sections embedded".format(**counts))
    except TaskUnavailable as reason:
        logging.warning(f"Stopped: {reason}")
    except (EmbeddingError, ModelUnavailable) as error:
        logging.error(f"Stopped, the next run continues: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()
