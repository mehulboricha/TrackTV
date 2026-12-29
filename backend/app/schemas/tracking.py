from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator

from app.schemas.media import MediaType

REACTION_TAGS = (
    "Mind-Blown",
    "Cozy",
    "Cried",
    "Tense",
    "Hilarious",
    "Slow Burn",
)

ReactionTag = Literal["Mind-Blown", "Cozy", "Cried", "Tense", "Hilarious", "Slow Burn"]


def _validate_half_star(v: Optional[float]) -> Optional[float]:
    if v is None:
        return None
    if v < 0.5 or v > 5.0 or (round(v * 2) != v * 2):
        raise ValueError("Rating must be between 0.5 and 5.0 in 0.5 increments")
    return v


class EpisodeLogResponse(BaseModel):
    id: int
    user_id: int
    tmdb_id: int
    season_number: int
    episode_number: int
    watched_at: Optional[datetime] = None
    rewatch_number: int
    rating: Optional[float] = None
    reaction_tag: Optional[str] = None
    favorite_character: Optional[str] = None
    notes: Optional[str] = None


class EpisodeWatchRequest(BaseModel):
    tmdb_id: int
    season_number: int = Field(ge=0)
    episode_number: int = Field(ge=1)
    rewatch_number: Optional[int] = Field(default=None, ge=0)
    watched_at: Optional[datetime] = None
    undated: bool = False
    rating: Optional[float] = None
    reaction_tag: Optional[ReactionTag] = None
    favorite_character: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = None
    watched_with_user_ids: list[int] = Field(default_factory=list)

    @field_validator("rating")
    @classmethod
    def check_rating(cls, v: Optional[float]) -> Optional[float]:
        return _validate_half_star(v)


class EpisodeLogUpdateRequest(BaseModel):
    tmdb_id: int
    season_number: int = Field(ge=0)
    episode_number: int = Field(ge=1)
    rewatch_number: Optional[int] = Field(default=None, ge=0)
    watched_at: Optional[datetime] = None
    clear_watched_at: bool = False
    rating: Optional[float] = None
    clear_rating: bool = False
    reaction_tag: Optional[ReactionTag] = None
    clear_reaction: bool = False
    favorite_character: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = None

    @field_validator("rating")
    @classmethod
    def check_rating(cls, v: Optional[float]) -> Optional[float]:
        return _validate_half_star(v)


class BulkSeasonWatchRequest(BaseModel):
    tmdb_id: int
    season_number: int = Field(ge=0)
    watched: bool = True
    watched_at: Optional[datetime] = None
    undated: bool = False


class MarkUpToHereRequest(BaseModel):
    tmdb_id: int
    season_number: int = Field(ge=1)
    episode_number: Optional[int] = Field(default=None, ge=1)
    watched_at: Optional[datetime] = None
    undated: bool = False


class RewatchCycleResponse(BaseModel):
    id: int
    tmdb_id: int
    media_type: MediaType
    cycle_number: int
    started_at: datetime
    completed_at: Optional[datetime] = None
    rating: Optional[float] = None
    notes: Optional[str] = None


class RewatchCompleteRequest(BaseModel):
    rating: Optional[float] = None
    notes: Optional[str] = None
    watched_with_user_ids: list[int] = Field(default_factory=list)

    @field_validator("rating")
    @classmethod
    def check_rating(cls, v: Optional[float]) -> Optional[float]:
        return _validate_half_star(v)


class SeasonProgressSummary(BaseModel):
    season_number: int
    watched_count: int
    episode_count: int


class ShowProgressResponse(BaseModel):
    tmdb_id: int
    current_rewatch: int
    rewatch_count: int
    watched_episodes: list[EpisodeLogResponse] = Field(default_factory=list)
    season_progress: list[SeasonProgressSummary] = Field(default_factory=list)
    rewatch_cycles: list[RewatchCycleResponse] = Field(default_factory=list)
    total_regular_episodes: int = 0
    watched_regular_count: int = 0


class UpNextItem(BaseModel):
    tmdb_id: int
    title: str
    poster_path: Optional[str] = None
    backdrop_path: Optional[str] = None
    library_status: str
    rewatch_number: int
    next_season: int
    next_episode: int
    next_episode_name: str
    next_episode_overview: str = ""
    next_episode_still: Optional[str] = None
    next_episode_air_date: Optional[str] = None
    next_episode_runtime: Optional[int] = None
    watched_count: int
    total_episodes: int
    progress_percent: int
    remaining_minutes: int
    is_upcoming: bool = False
    days_until_air: Optional[int] = None


class WaitingForSeasonItem(BaseModel):
    tmdb_id: int
    title: str
    poster_path: Optional[str] = None
    backdrop_path: Optional[str] = None
    watched_count: int
    total_episodes: int
    status: str = "Returning Series"
    next_air_date: Optional[str] = None
    catch_up_eps_per_week: Optional[float] = None
    catch_up_tight: bool = False


class UpNextQueueResponse(BaseModel):
    items: list[UpNextItem] = Field(default_factory=list)
    waiting_for_season: list[WaitingForSeasonItem] = Field(default_factory=list)
    spoiler_shield: bool = True


class SmartListRule(BaseModel):
    media_type: Literal["all", "movie", "tv"] = "all"
    statuses: list[str] = Field(default_factory=list)
    genres: list[str] = Field(default_factory=list)
    min_rating: Optional[float] = Field(default=None, ge=0.0, le=10.0)
    year_min: Optional[int] = Field(default=None, ge=1900, le=2100)
    year_max: Optional[int] = Field(default=None, ge=1900, le=2100)
    max_runtime: Optional[int] = Field(default=None, ge=5, le=600)
    added_within_days: Optional[int] = Field(default=None, ge=1, le=3650)
    on_streaming: bool = False


class CustomListCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: Optional[str] = None
    is_shared: bool = False
    rule: Optional[SmartListRule] = None


class CustomListUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = None
    is_shared: Optional[bool] = None
    rule: Optional[SmartListRule] = None


class CustomListItemAddRequest(BaseModel):
    tmdb_id: int
    media_type: MediaType


class CustomListItemView(BaseModel):
    id: int
    tmdb_id: int
    media_type: MediaType
    position: int
    added_at: datetime
    title: str
    poster_path: Optional[str] = None
    year: Optional[str] = None
    vote_average: float = 0.0
    library_status: Optional[str] = None


class CustomListResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    is_shared: bool = False
    rule: Optional[SmartListRule] = None
    owner_username: Optional[str] = None
    item_count: int = 0
    preview_posters: list[str] = Field(default_factory=list)
    created_at: datetime


class CustomListDetailResponse(BaseModel):
    id: int
    name: str
    description: Optional[str] = None
    is_shared: bool = False
    rule: Optional[SmartListRule] = None
    owner_username: Optional[str] = None
    created_at: datetime
    items: list[CustomListItemView] = Field(default_factory=list)


class HouseholdNudgeCreateRequest(BaseModel):
    recipient_id: int = Field(ge=1)
    tmdb_id: int
    media_type: MediaType
    title: str = Field(min_length=1, max_length=255)
    poster_path: Optional[str] = None
    is_mystery: bool = False
    note: Optional[str] = Field(default=None, max_length=280)


class HouseholdNudgeResponse(BaseModel):
    id: int
    sender_id: int
    sender_name: str
    tmdb_id: int
    media_type: MediaType
    title: str
    poster_path: Optional[str] = None
    is_mystery: bool = False
    note: Optional[str] = None
    seen: bool = False
    created_at: datetime
