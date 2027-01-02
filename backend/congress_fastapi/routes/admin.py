"""
What the admin pages can't do themselves, because only this service reaches the models.
Every route here requires an admin.
"""

import time
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as OrmSession

from congress_db.models import LLMModel
from congress_db.session import engine
from congress_fastapi.utils.admin import require_admin
from congress_parser.prompt_runners.llm import (
    ModelUnavailable,
    Task,
    available_models,
    count_tokens,
    run_query,
    to_model,
)

router = APIRouter(
    prefix="/admin/ai", tags=["Admin"], dependencies=[Depends(require_admin)]
)


class ProviderModels(BaseModel):
    available: bool
    models: List[str]
    detail: Optional[str]


class TestRequest(BaseModel):
    llm_model_id: int
    prompt: str = Field(min_length=1, max_length=50_000)
    json_output: bool = False


class TestResponse(BaseModel):
    response: str
    input_tokens: int
    output_tokens: int
    cost: Optional[float]
    seconds: float


# These are not async, so FastAPI runs them in threads and other requests don't wait


@router.get("/available_models")
def get_available_models() -> Dict[str, ProviderModels]:
    """The models that each provider offers right now"""
    return available_models()


@router.post("/test")
def post_test(request: TestRequest) -> TestResponse:
    """Runs a prompt on a model. The usage is recorded as the task admin_test"""
    with OrmSession(engine) as session:
        row = session.get(LLMModel, request.llm_model_id)
        if row is None or not row.enabled:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, detail="No such model, or it is turned off"
            )
        if row.kind != "text":
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, detail="This model does not write answers"
            )
        model = to_model(row)

    start_time = time.monotonic()
    try:
        response = run_query(
            request.prompt,
            Task(key="admin_test", model=model),
            json=request.json_output,
            num_ctx=32768,
            wait_for_limit=False,
        )
    except ModelUnavailable as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error))
    except Exception as error:
        # Only the kind of error, messages can hold parts of the request
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            detail=f"The model failed: {type(error).__name__}",
        )
    input_tokens, output_tokens = count_tokens(response)
    return TestResponse(
        response=response.choices[0].message.content or "",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost=model.cost(input_tokens, output_tokens),
        seconds=round(time.monotonic() - start_time, 1),
    )
