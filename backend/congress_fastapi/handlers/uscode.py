import asyncio
import logging
import os
from typing import List
from fastapi import HTTPException, status
from sqlalchemy import func, select, or_

from congress_fastapi.db.postgres import get_database
from congress_db.models import (
    USCContent,
    USCChapter,
    USCRelease,
    USCSection,
)
from congress_db.releases import latest_release_query
from congress_parser import uscode_vectors
from congress_parser.prompt_runners.llm import TaskUnavailable

chroma_host = (
    os.environ.get(
        "CHROMA_HOST",
        os.environ.get("LLM_HOST", "10.0.0.120"),
    )
    .split("http://")[-1]
    .split(":")[0]
)


async def get_latest_release() -> USCRelease:
    database = await get_database()
    release = await database.fetch_one(latest_release_query())
    if release is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No US Code release has been imported",
        )
    return release


async def get_usc_content_by_citations(citations: List[str]) -> List[USCContent]:
    database = await get_database()
    query = select(
        USCContent,
    ).where(
        or_(*[USCContent.usc_ident == cite for cite in citations]),
        USCContent.version_id == (await get_latest_release()).version_id,
    )
    results = await database.fetch_all(query)
    return results


async def get_usc_chapter_by_short_titles(short_titles: List[str]) -> List[USCChapter]:
    r = []
    for title in short_titles:
        if len(title) < 2:
            title = "0" + title
        r.append(title)
    short_titles = r
    database = await get_database()
    query = select(
        USCChapter,
    ).where(
        or_(*[USCChapter.short_title == title for title in short_titles]),
        USCChapter.usc_release_id == (await get_latest_release()).usc_release_id,
    )
    results = await database.fetch_all(query)
    return results


async def read_usc_section(citation: str) -> List[USCContent]:
    """
    Everything in the section with this citation, in order, from the latest release
    """
    release = await get_latest_release()
    database = await get_database()
    section = (
        select(USCSection.usc_section_id)
        .where(
            USCSection.version_id == release.version_id,
            func.lower(USCSection.usc_ident) == citation.lower(),
        )
        .order_by((USCSection.usc_ident == citation).desc(), USCSection.usc_section_id)
        .limit(1)
        .scalar_subquery()
    )
    query = (
        select(USCContent)
        .where(
            USCContent.usc_section_id == section,
            # Bills add content to the same section, with their own version
            USCContent.version_id == release.version_id,
        )
        .order_by(USCContent.usc_content_id)
    )
    return await database.fetch_all(query)


async def search_chroma(query: str, num: int) -> List[str]:
    """The search from before the vectors in Postgres, until those are complete"""
    # Not at the top, because chromadb can't be imported where sqlite is too old, such as
    # on the CI runner
    import chromadb
    from chromadb.api.types import IncludeEnum
    from chromadb.config import Settings

    CHROMADB = await chromadb.AsyncHttpClient(
        host=chroma_host,
        port=8000,
        ssl=False,
        headers=None,
        settings=Settings(),
        tenant="congress-dev",
        database="usc-chat",
    )
    collection = await CHROMADB.get_collection("uscode")
    response = await collection.query(
        query_texts=[query], n_results=num, include=[IncludeEnum.metadatas]
    )
    return response["ids"][0]


async def search_uscode(query: str, num: int) -> List[dict]:
    """The sections that are about a text, the closest first"""
    try:
        # In a thread, other requests don't wait for the model
        idents = await asyncio.to_thread(uscode_vectors.search, query, num)
    except TaskUnavailable:
        idents = await search_chroma(query, num)
    except Exception as error:
        # Only the kind of error, messages can hold parts of the request
        logging.error(f"Could not search the vectors: {type(error).__name__}")
        idents = await search_chroma(query, num)
    if not idents:
        return []
    usc_contents = await get_usc_content_by_citations(idents)
    short_titles = [x.usc_ident.split("/")[3].split("t")[-1] for x in usc_contents]
    usc_chapters = await get_usc_chapter_by_short_titles(short_titles)
    chapters_by_id = {f"t{x.short_title.strip()}": x for x in usc_chapters}

    contents_by_id = {x.usc_ident: x for x in usc_contents}

    results_by_id = {}
    for ident, content in contents_by_id.items():
        result = {}
        short_title = ident.split("/")[3]
        chapter = chapters_by_id.get(short_title.lower().strip())
        if chapter:
            result["title"] = chapter.long_title.capitalize().strip()
        else:
            result["title"] = short_title.capitalize()
        result["section_display"] = content.heading.strip()
        result["usc_link"] = f"{short_title[1:]}/{content.number}"
        result["usc_ident"] = ident
        results_by_id[ident] = result
    return [results_by_id[ident] for ident in idents if ident in results_by_id]
