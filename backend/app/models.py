from sqlalchemy import JSON, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class Candidate(Base):
    __tablename__ = "candidates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    cv_text: Mapped[str] = mapped_column(Text)
    interview_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # criterion_id -> {"rating": 0-100 | None, "evidence": [...]}; reviewer-entered/confirmed
    ratings: Mapped[dict] = mapped_column(JSON, default=dict)
