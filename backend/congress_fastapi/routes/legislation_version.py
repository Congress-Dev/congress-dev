import asyncio
from typing import Dict, List

from congress_fastapi.models.legislation.diff import BillDiffMetadataList
from congress_db.models import UserIdent
from congress_fastapi.models.legislation.bill_search import BillSearchResult
from congress_parser import bill_search
from congress_parser.prompt_runners.llm import ModelUnavailable, TaskUnavailable
from congress_parser.prompt_runners.utils import get_legis_by_parent_and_id, print_clause
from congress_fastapi.handlers.user import get_llm_query_result, insert_llm_query_result
from congress_fastapi.models.legislation.content import LegislationContent
from congress_fastapi.handlers.legislation.actions import (
    get_legislation_version_actions_by_legislation_id,
)
from congress_fastapi.handlers.legislation.content import (
    get_legislation_content_by_legislation_version_id,
)
from congress_fastapi.handlers.legislation_metadata import (
    get_legislation_metadata_by_version_id,
)
from congress_fastapi.models.legislation.actions import LegislationActionParse
from congress_fastapi.models.legislation.llm import LLMRequest, LLMResponse
from congress_fastapi.routes.user import user_from_cookie
from congress_fastapi.utils.limiter import limiter
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from congress_fastapi.handlers.legislation_version import (
    get_legislation_version_tags_by_legislation_id,
    get_legislation_version_summaries_by_legislation_id,
    get_legislation_version_summary_by_version,
    run_talk_to_bill_prompt,
    get_legislation_version_diff_metadata_fastapi
)
from congress_fastapi.models.errors import Error
from congress_fastapi.models.legislation import (
    LegislationVersionTag,
    LegislationClauseSummary,
    LegislationVersionMetadata,
)

router = APIRouter(tags=["Legislation", "Legislation Version"])


@router.get(
    "/legislation_version/{legislation_version_id}/tags",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": Error,
            "detail": "Legislation not found",
        },
        status.HTTP_200_OK: {
            "model": List[LegislationVersionTag],
            "detail": "Tags for the clauses in the legislation",
        },
    },
)
async def get_legislation_version_tags(
    legislation_version_id: int,
) -> List[LegislationVersionTag]:
    """Returns a list of LegislationVersionTag objects for a given legislation_id"""
    obj = await get_legislation_version_tags_by_legislation_id(legislation_version_id)
    if obj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Legislation not found"
        )
    return obj


@router.get(
    "/legislation_version/{legislation_version_id}/summaries",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": Error,
            "detail": "Legislation not found",
        },
        status.HTTP_200_OK: {
            "model": List[LegislationClauseSummary],
            "detail": "Summaries for the sections in the legislation",
        },
    },
)
async def get_legislation_version_summaries(
    legislation_version_id: int,
) -> List[LegislationClauseSummary]:
    """Returns a list of LegislationClauseSummary objects for a given legislation_id"""
    obj = await get_legislation_version_summaries_by_legislation_id(
        legislation_version_id
    )
    if obj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Legislation not found"
        )
    return obj


@router.get(
    "/legislation_version/{legislation_version_id}/actions",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": Error,
            "detail": "Legislation not found",
        },
        status.HTTP_200_OK: {
            "model": List[LegislationActionParse],
            "detail": "Actions for the clauses in the legislation",
        },
    },
)
async def get_legislation_version_actions(
    legislation_version_id: int,
) -> List[LegislationActionParse]:
    """Returns a list of LegislationActionParse objects for a given legislation_id"""
    obj = await get_legislation_version_actions_by_legislation_id(
        legislation_version_id
    )
    if obj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Legislation not found"
        )
    return obj


@router.get(
    "/legislation_version/{legislation_version_id}/text",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": Error,
            "detail": "Legislation not found",
        },
        status.HTTP_200_OK: {
            "model": List[LegislationContent],
            "detail": "Text for the clauses in the legislation",
        },
    },
)
async def get_legislation_version_text(
    legislation_version_id: int,
    include_parsed: bool = Query(False, description="Include parsed actions"),
) -> List[LegislationContent]:
    """Returns a list of LegislationContent objects for a given legislation_id"""
    content_list = await get_legislation_content_by_legislation_version_id(
        legislation_version_id
    )
    if content_list is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Legislation not found"
        )

    if include_parsed:
        obj = await get_legislation_version_actions_by_legislation_id(
            legislation_version_id
        )
        action_by_content_id: Dict[int, List[LegislationActionParse]] = {}
        for action in obj:
            if action.legislation_content_id not in action_by_content_id:
                action_by_content_id[action.legislation_content_id] = []
            action_by_content_id[action.legislation_content_id].append(action)

        for content in content_list:
            if content.legislation_content_id in action_by_content_id:
                content.actions = action_by_content_id[content.legislation_content_id]
    return content_list


@router.get(
    "/legislation_version/{legislation_version_id}/summary",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": Error,
            "detail": "Legislation version not found",
        },
        status.HTTP_200_OK: {
            "model": List[LegislationVersionMetadata],
            "detail": "Legislation version metadata",
        },
    },
)
async def get_legislation_version_summary(
    legislation_version_id: int,
) -> List[LegislationVersionMetadata]:
    """Returns a list of LegislationVersionMetadata objects for a given legislation_version_id"""
    obj = await get_legislation_version_summary_by_version(legislation_version_id)
    if obj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Legislation version session not found",
        )
    return obj


@router.post(
    "/legislation_version/{legislation_version_id}/llm",
)
@limiter.limit("5/5minutes")
async def post_legislation_version_llm(
    legislation_version_id: int,
    query_request: LLMRequest,
    request: Request,
    user: UserIdent = Depends(user_from_cookie),
) -> LLMResponse:
    """Returns a list of LegislationContent objects for a given legislation_id"""
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not logged in"
        )

    # Check if the query already exists
    response = await get_llm_query_result(legislation_version_id, query_request.query)
    if response is not None:
        print("Returning cached response")
        return LLMResponse(response=response, tokens=0, time=0)

    legis_content = await get_legislation_content_by_legislation_version_id(
        legislation_version_id
    )
    legis_by_parent, legis_by_id = get_legis_by_parent_and_id(legis_content)
    legis_body = legis_by_parent[None][0]
    content = print_clause(
        legis_by_id, legis_by_parent, legis_body.legislation_content_id
    )

    metadata = await get_legislation_metadata_by_version_id(legislation_version_id)
    metadata_context = """== Sponsor ==
{sponsor}
== Cosponsors ==
{cosponsors}
    """.format(
        sponsor=f"{metadata.sponsor.first_name} {metadata.sponsor.last_name}",
        cosponsors=",".join(
            [
                f"{cosponsor.first_name} {cosponsor.last_name}"
                for cosponsor in metadata.cosponsors
            ]
        ),
    )
    try:
        response = await run_talk_to_bill_prompt(
            query_request.query, content, metadata_context
        )
    except (TaskUnavailable, ModelUnavailable):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Questions about bills are not available right now",
        )
    await insert_llm_query_result(
        legislation_version_id, query_request.query, response.response, user.user_id
    )

    return response


@router.get(
    "/legislation_version/{legislation_version_id}/diffs",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": Error,
            "detail": "Legislation version not found",
        },
        status.HTTP_200_OK: {
            "model": dict,
            "detail": "Diffs for the legislation version",
        },
    },
    response_model=List[BillDiffMetadataList],
    response_model_exclude_unset=True,
)
async def get_legislation_version_diffs(
    legislation_version_id: int,
) -> List[BillDiffMetadataList]:
    """Returns the diffs for a given legislation version"""
    obj = await get_legislation_version_diff_metadata_fastapi(
        legislation_version_id,
    )
    if obj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Legislation version not found",
        )
    return obj


@router.get(
    "/legislation_version/{legislation_version_id}/search",
    responses={
        status.HTTP_404_NOT_FOUND: {
            "model": Error,
            "detail": "Legislation not found",
        },
    },
    tags=["MCP"],
)
async def get_legislation_version_search(
    legislation_version_id: int,
    query: str = Query(min_length=1, max_length=200),
) -> BillSearchResult:
    """
    Searches the text of a bill. Has the clauses with the words or their synonyms, the
    clauses that change a part of the US Code with those, and sections that are related.
    """
    # In a thread, other requests don't wait for the model
    result = await asyncio.to_thread(bill_search.search, legislation_version_id, query)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Legislation not found"
        )
    return result
