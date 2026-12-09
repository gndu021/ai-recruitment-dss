from fastapi import APIRouter

from . import audit_logs, auth, candidates, health, rubrics, scoring, trial

router = APIRouter()
router.include_router(health.router, tags=["health"])
router.include_router(auth.router, prefix="/auth", tags=["auth"])
router.include_router(audit_logs.router, prefix="/audit-logs", tags=["audit"])
router.include_router(rubrics.router, prefix="/rubrics", tags=["rubrics"])
router.include_router(candidates.router, prefix="/candidates", tags=["candidates"])
router.include_router(scoring.router, prefix="/scoring", tags=["scoring"])
router.include_router(trial.router, prefix="/trial", tags=["trial"])
