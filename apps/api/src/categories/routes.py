from fastapi import APIRouter, Depends

from src.categories.schemas import CategoryListResponse
from src.categories.service import list_categories
from src.core.auth_dependency import CurrentUser, get_current_user

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("", response_model=CategoryListResponse)
def get_categories(user: CurrentUser = Depends(get_current_user)) -> CategoryListResponse:
    return list_categories(user)