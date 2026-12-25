from typing import Literal, Optional
from pydantic import BaseModel, Field

from app.schemas.media import MediaType


class RecommendationCard(BaseModel):
    tmdb_id: int
    media_type: MediaType
    title: str
    poster_path: Optional[str] = None
    backdrop_path: Optional[str] = None
    year: Optional[str] = None
    runtime_minutes: Optional[int] = None
    original_language: Optional[str] = None
    genres: list[str] = Field(default_factory=list)
    vote_average: float = 0.0
    imdb_rating: Optional[float] = None
    match_percent: int = 0
    match_reasons: list[str] = Field(default_factory=list)
    in_watchlist: bool = False
    partner_in_watchlist: bool = False
    partner_match_percent: Optional[int] = None


class TasteSignalSummary(BaseModel):
    positive_titles_count: int = 0
    negative_titles_count: int = 0
    top_genres: list[str] = Field(default_factory=list)
    top_people: list[str] = Field(default_factory=list)
    avoided_signals: list[str] = Field(default_factory=list)


class RecommendationsResponse(BaseModel):
    mode: Literal["for_you", "tonight", "blend"]
    results: list[RecommendationCard] = Field(default_factory=list)
    taste_summary: TasteSignalSummary
    partner_display_name: Optional[str] = None
    pivot_reason: Optional[str] = None
