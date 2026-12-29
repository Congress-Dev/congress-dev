import traceback
from typing import List, Optional
from congress_db.models import UserIdent
from pydantic import BaseModel
from fastapi import (
    APIRouter,
    HTTPException,
    Path,
    Query,
    status,
    Response,
    Request,
    Cookie,
    Depends,
)

from congress_fastapi.handlers.user import (
    handle_get_usc_tracking_results,
    handle_user_login,
    handle_user_logout,
    handle_get_user,
    handle_get_user_legislation,
    handle_get_user_legislator,
    handle_get_user_legislation_feed,
    handle_get_user_legislator_feed,
    handle_get_user_legislation_update,
    handle_get_user_legislator_update,
    handle_get_user_stats,
    InvalidTokenException,
    handle_get_usc_tracking_folders
)
from congress_fastapi.handlers.interest import (
    handle_get_interest,
    handle_save_interest,
    handle_toggle_interest_section,
    handle_add_interest_section,
    handle_get_interest_legislation,
)
from congress_fastapi.models.errors import Error
from congress_fastapi.models.user import (
    UserLoginRequest,
    UserLoginResponse,
    UserLogoutResponse,
    UserLegislationResponse,
    UserLegislatorResponse,
    UserLegislationFeedResponse,
    UserLegislatorFeedResponse,
    UserLegislationUpdateResponse,
    UserLegislatorUpdateResponse,
    UserStatsResponse,
    UserUSCContentFolder,
)

router = APIRouter(tags=["User"])


async def user_from_cookie(authentication: Optional[str] = Cookie(None)) -> Optional[UserIdent]:
    try:
        return await handle_get_user(authentication)
    except InvalidTokenException:
        # No cookie. The routes answer with 403 when there is no user
        return None


@router.get("/user")
async def user(request: Request) -> Optional[UserLoginResponse]:
    try:
        cookie = request.cookies.get("authentication")

        user = await handle_get_user(
            cookie=cookie
        )

    except InvalidTokenException:
        return None
    except Exception as e:
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"An error occurred: {str(e)}")

    if user is not None:
        return UserLoginResponse(**user)


@router.post(
    "/user/login",
)
async def user_login(request: UserLoginRequest, response: Response) -> UserLoginResponse:
    try:
        user = await handle_user_login(
            access_token=request.access_token,
            expires_in=request.expires_in
        )

        response.set_cookie(key="authentication", value=user["user_auth_cookie"], max_age=604800)
    except InvalidTokenException:
        raise HTTPException(status_code=403, detail="Invalid or expired authentication token")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"An error occurred: {str(e)}")

    return UserLoginResponse(**user)


@router.get(
    "/user/logout"
)
async def user_logout(request: Request, response: Response) -> UserLogoutResponse:
    try:
        cookie = request.cookies.get("authentication")

        logout = await handle_user_logout(cookie)

        response.set_cookie(key="authentication", value=None, max_age=0)
    except InvalidTokenException:
        raise HTTPException(status_code=403, detail="Invalid or expired authentication token")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"An error occurred: {str(e)}")

    return UserLogoutResponse(**logout)

@router.get(
    "/user/stats"
)
async def user_stats(request: Request) -> Optional[UserStatsResponse]:
    try:
        cookie = request.cookies.get("authentication")

        user_stats = await handle_get_user_stats(
            cookie=cookie
        )

    except InvalidTokenException:
        return None
    except Exception as e:
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"An error occurred: {str(e)}")

    if user_legislation is not None:
        return UserStatsResponse(**user_stats)

@router.get(
    "/user/legislation"
)
async def user_legislation(request: Request) -> Optional[UserLegislationResponse]:
    try:
        cookie = request.cookies.get("authentication")

        user_legislation = await handle_get_user_legislation(
            cookie=cookie
        )

    except InvalidTokenException:
        return None
    except Exception as e:
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"An error occurred: {str(e)}")

    if user_legislation is not None:
        return UserLegislationResponse(**user_legislation)


@router.get(
    "/user/legislation/feed"
)
async def user_legislation_feed(request: Request) -> Optional[UserLegislationFeedResponse]:
    try:
        cookie = request.cookies.get("authentication")

        user_legislation = await handle_get_user_legislation_feed(
            cookie=cookie
        )

    except InvalidTokenException:
        return None
    except Exception as e:
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"An error occurred: {str(e)}")

    if user_legislation is not None:
        return UserLegislationFeedResponse(**user_legislation)

@router.get(
    "/user/legislation/update"
)
async def user_legislation_update(
    request: Request,
    legislation_id: str = Query(None),
    action: str = Query(None),
) -> UserLegislationResponse:
    try:
        cookie = request.cookies.get("authentication")

        user_legislation_update = await handle_get_user_legislation_update(
            cookie=cookie,
            legislation_id=legislation_id,
            action=action,
        )
    except InvalidTokenException:
        return None
    except Exception as e:
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"An error occurred: {str(e)}")

    return UserLegislationResponse(**user_legislation_update)

@router.get(
    "/user/legislator"
)
async def user_legislator(request: Request) -> Optional[UserLegislatorResponse]:
    try:
        cookie = request.cookies.get("authentication")

        user_legislator = await handle_get_user_legislator(
            cookie=cookie
        )

    except InvalidTokenException:
        return None
    except Exception as e:
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"An error occurred: {str(e)}")

    if user_legislator is not None:
        return UserLegislatorResponse(**user_legislator)

@router.get(
    "/user/legislator/feed"
)
async def user_legislator_feed(request: Request) -> Optional[UserLegislatorFeedResponse]:
    try:
        cookie = request.cookies.get("authentication")

        user_legislator = await handle_get_user_legislator_feed(
            cookie=cookie
        )

    except InvalidTokenException:
        return None
    except Exception as e:
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"An error occurred: {str(e)}")

    if user_legislator is not None:
        return UserLegislatorFeedResponse(**user_legislator)

@router.get(
    "/user/legislator/update"
)
async def user_legislator_update(
    request: Request,
    bioguide_id: str = Query(None),
    action: str = Query(None)
) -> UserLegislatorResponse:
    try:
        cookie = request.cookies.get("authentication")

        user_legislator_update = await handle_get_user_legislator_update(
            cookie=cookie,
            bioguide_id=bioguide_id,
            action=action,
        )
    except InvalidTokenException:
        return None
    except Exception as e:
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"An error occurred: {str(e)}")

    return UserLegislatorResponse(**user_legislator_update)


@router.get("/user/usc_tracking/folders")
async def user_usc_tracking_folders(
    user: UserIdent = Depends(user_from_cookie),
) -> List[UserUSCContentFolder]:
    if user is None:
        raise HTTPException(
            status_code=403, detail="Invalid or expired authentication token"
        )

    return await handle_get_usc_tracking_folders(user.user_id)

@router.get("/user/usc_tracking/folder/{folder_id}")
async def user_usc_tracking_folder_results(
    user: UserIdent = Depends(user_from_cookie),
    folder_id: int = Path(...),
)-> UserLegislationFeedResponse:
    if user is None:
        raise HTTPException(
            status_code=403, detail="Invalid or expired authentication token"
        )

    return await handle_get_usc_tracking_results(user.user_id, folder_id)


class InterestSaveRequest(BaseModel):
    interest_text: str


class InterestToggleRequest(BaseModel):
    usc_ident: str
    is_active: bool


class InterestAddSectionRequest(BaseModel):
    usc_ident: str


@router.get("/user/interest")
async def user_interest_get(
    user: UserIdent = Depends(user_from_cookie),
) -> dict:
    if user is None:
        raise HTTPException(
            status_code=403, detail="Invalid or expired authentication token"
        )
    return await handle_get_interest(user.user_id)


@router.post("/user/interest")
async def user_interest_save(
    body: InterestSaveRequest,
    user: UserIdent = Depends(user_from_cookie),
) -> dict:
    if user is None:
        raise HTTPException(
            status_code=403, detail="Invalid or expired authentication token"
        )
    return await handle_save_interest(user.user_id, body.interest_text)


@router.patch("/user/interest/section")
async def user_interest_toggle_section(
    body: InterestToggleRequest,
    user: UserIdent = Depends(user_from_cookie),
) -> dict:
    if user is None:
        raise HTTPException(
            status_code=403, detail="Invalid or expired authentication token"
        )
    await handle_toggle_interest_section(
        user.user_id, body.usc_ident, body.is_active
    )
    return {"ok": True}


@router.post("/user/interest/section")
async def user_interest_add_section(
    body: InterestAddSectionRequest,
    user: UserIdent = Depends(user_from_cookie),
) -> dict:
    if user is None:
        raise HTTPException(
            status_code=403, detail="Invalid or expired authentication token"
        )
    await handle_add_interest_section(user.user_id, body.usc_ident)
    return {"ok": True}


@router.get("/user/interest/legislation")
async def user_interest_legislation(
    user: UserIdent = Depends(user_from_cookie),
) -> dict:
    if user is None:
        raise HTTPException(
            status_code=403, detail="Invalid or expired authentication token"
        )
    return await handle_get_interest_legislation(user.user_id)
