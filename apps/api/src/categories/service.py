from src.categories.schemas import CategoryListResponse, CategoryResponse
from src.core.auth_dependency import CurrentUser
from src.core.supabase_client import get_service_role_client


def list_categories(user: CurrentUser) -> CategoryListResponse:
    del user  # Auth enforced at route boundary; categories is fixed shared taxonomy.
    service_client = get_service_role_client()

    result = service_client.table("categories").select("id, label").execute()

    categories = [
        CategoryResponse(id=str(row["id"]), label=row["label"])
        for row in (result.data or [])
    ]
    return CategoryListResponse(categories=categories)
