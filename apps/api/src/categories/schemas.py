from pydantic import BaseModel


class CategoryResponse(BaseModel):
    id: str
    label: str


class CategoryListResponse(BaseModel):
    categories: list[CategoryResponse]