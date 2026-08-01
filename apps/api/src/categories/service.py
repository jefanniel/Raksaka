from src.categories.schemas import CategoryListResponse, CategoryResponse
from src.core.auth_dependency import CurrentUser, get_user_scoped_client


def list_categories(user: CurrentUser) -> CategoryListResponse:
    client = get_user_scoped_client(user)

    result = client.table("categories").select("id, label").execute()

    categories = [CategoryResponse(id=row["id"], label=row["label"]) for row in result.data]
    return CategoryListResponse(categories=categories)