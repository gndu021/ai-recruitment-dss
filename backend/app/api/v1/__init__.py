from fastapi import APIRouter

from . import candidates, health, rubrics, scoring

router = APIRouter()
router.include_router(health.router, tags=["health"])
router.include_router(rubrics.router, prefix="/rubrics", tags=["rubrics"])
router.include_router(candidates.router, prefix="/candidates", tags=["candidates"])
router.include_router(scoring.router, prefix="/scoring", tags=["scoring"])
