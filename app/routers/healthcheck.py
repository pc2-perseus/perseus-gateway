from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()


class HealthCheckResponseModel(BaseModel):
    status: str


@router.get("/health", tags=["General"])
def healt_check() -> HealthCheckResponseModel:
    """
    Health check endpoint returning status ok if the service is healthy.
    """
    return HealthCheckResponseModel(status="ok")
