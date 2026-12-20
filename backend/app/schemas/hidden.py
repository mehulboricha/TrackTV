from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from app.schemas.media import MediaType


class HiddenTitleResponse(BaseModel):
    id: int
    tmdb_id: int
    media_type: MediaType
    title: str
    poster_path: Optional[str] = None
    year: Optional[str] = None
    vote_average: float = 0.0
    hidden_at: datetime


class HideTitleRequest(BaseModel):
    tmdb_id: int
    media_type: MediaType
    title: str = Field(min_length=1, max_length=255)
    poster_path: Optional[str] = None
