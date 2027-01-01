"""
Updates the vectors that search of the US Code uses, with the model that is chosen for the
task "US Code Search" on the admin pages. The first time takes hours without a GPU. It can
be stopped, and continues where it was. After that it only does sections that changed.

    python3 -m congress_parser.importers.embeddings
"""

import argparse
import logging
import sys

from congress_db.session import Session
from congress_parser.prompt_runners.embeddings import EmbeddingError
from congress_parser.prompt_runners.llm import ModelUnavailable, TaskUnavailable
from congress_parser.uscode_vectors import update_vectors


def main() -> None:
    argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    ).parse_args()
    try:
        counts = update_vectors(Session())
        logging.info(
            "{embedded} of {sections} sections embedded, {removed} removed".format(**counts)
        )
    except TaskUnavailable as reason:
        logging.warning(f"Stopped: {reason}")
    except (EmbeddingError, ModelUnavailable) as error:
        logging.error(f"Stopped, the next run continues: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()
