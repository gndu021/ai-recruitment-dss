"""FastAPI entrypoint. Decision support only: humans make all hiring decisions."""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .database import Base, SessionLocal, engine, get_db
from .models import Candidate
from .modules.cv_parser import parse_cv
from .modules.interview_analyzer import analyze_interview
from .modules.scoring_engine import ScoringError, load_rubric, score_candidate
from .schemas import CandidateCreate, ScoreRequest

RUBRIC = load_rubric(config.RUBRIC_PATH)


def seed_samples(db: Session) -> None:
    if db.scalar(select(Candidate).limit(1)):
        return
    interview = (config.SAMPLE_DATA / "interviews" / "interview_01.txt").read_text(encoding="utf-8")
    for i, f in enumerate(sorted((config.SAMPLE_DATA / "cvs").glob("*.txt"))):
        name = " ".join(f.stem.split("_")[2:]).title()
        db.add(Candidate(name=name, cv_text=f.read_text(encoding="utf-8"),
                         interview_text=interview if i == 0 else None))
    db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed_samples(db)
    yield


app = FastAPI(title="Recruitment Decision Support System", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"],
                   allow_methods=["*"], allow_headers=["*"])


def _view(c: Candidate) -> dict:
    return {
        "id": c.id, "name": c.name, "cv_text": c.cv_text,
        "cv_extraction": parse_cv(c.cv_text),
        "interview": analyze_interview(c.interview_text, RUBRIC) if c.interview_text else None,
        "ratings": c.ratings or {},
        "decision_support_only": True,
    }


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/rubric")
def rubric():
    return RUBRIC


@app.get("/candidates")
def list_candidates(db: Session = Depends(get_db)):
    return [_view(c) for c in db.scalars(select(Candidate).order_by(Candidate.id))]


@app.post("/candidates", status_code=201)
def create_candidate(body: CandidateCreate, db: Session = Depends(get_db)):
    c = Candidate(**body.model_dump())
    db.add(c)
    db.commit()
    db.refresh(c)
    return _view(c)


@app.post("/score")
def score(body: ScoreRequest, db: Session = Depends(get_db)):
    ratings = body.ratings
    if ratings is None:
        if body.candidate_id is None:
            raise HTTPException(422, "Provide candidate_id or ratings")
        c = db.get(Candidate, body.candidate_id)
        if not c:
            raise HTTPException(404, "Candidate not found")
        ratings = c.ratings or {}
    try:
        return score_candidate(RUBRIC, ratings, body.weights)
    except ScoringError as e:
        raise HTTPException(422, str(e))
