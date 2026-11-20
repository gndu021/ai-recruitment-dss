"""FastAPI entrypoint. Decision support only: humans make all hiring decisions."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config
from .api.v1 import router as v1_router
from .database import SessionLocal
from .db_migrate import upgrade_to_head
from .seed import seed_sample_candidates, sync_rubric_from_file


@asynccontextmanager
async def lifespan(_: FastAPI):
    upgrade_to_head()
    with SessionLocal() as db:
        rubric = sync_rubric_from_file(db)
        if config.SEED_SAMPLE_DATA:
            seed_sample_candidates(db, rubric)
    yield


app = FastAPI(title="Recruitment Decision Support System", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS,
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(v1_router, prefix=config.API_V1_PREFIX)
