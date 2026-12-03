from fastapi import APIRouter

from finanzas.api.schemas import HealthOut

router = APIRouter(tags=["platform"])


@router.get("/health", summary="Health check")
def health() -> HealthOut:
    return HealthOut()
