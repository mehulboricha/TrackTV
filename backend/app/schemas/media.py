from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

MediaType = Literal["movie", "tv"]


class WatchProviderItem(BaseModel):
    provider_id: int
    provider_name: str
    logo_path: Optional[str] = None
    display_priority: int = 999


class WatchProviderCountry(BaseModel):
    country_code: str
    link: Optional[str] = None
    flatrate: list[WatchProviderItem] = Field(default_factory=list)
    rent: list[WatchProviderItem] = Field(default_factory=list)
    buy: list[WatchProviderItem] = Field(default_factory=list)
    free: list[WatchProviderItem] = Field(default_factory=list)


class MediaSummary(BaseModel):
    tmdb_id: int
    media_type: MediaType
    title: str
    original_title: Optional[str] = None
    overview: str = ""
    poster_path: Optional[str] = None
    backdrop_path: Optional[str] = None
    release_date: Optional[str] = None
    year: Optional[str] = None
    vote_average: float = 0.0
    vote_count: int = 0
    genres: list[str] = Field(default_factory=list)
    in_library: bool = False
    library_status: Optional[str] = None
    hidden: bool = False
    source: Literal["local_fts", "tmdb", "cache"] = "tmdb"


class SharedLibraryTitle(BaseModel):
    tmdb_id: int
    media_type: MediaType
    title: str
    status: str
    poster_path: Optional[str] = None
    character: Optional[str] = None


class CastMember(BaseModel):
    id: int
    name: str
    character: Optional[str] = None
    profile_path: Optional[str] = None
    order: int = 999
    shared_titles: list[SharedLibraryTitle] = Field(default_factory=list)


class CrewMember(BaseModel):
    id: int
    name: str
    job: str
    department: str
    profile_path: Optional[str] = None
    shared_titles: list[SharedLibraryTitle] = Field(default_factory=list)


class SeasonSummary(BaseModel):
    id: Optional[int] = None
    season_number: int
    name: str
    overview: str = ""
    poster_path: Optional[str] = None
    air_date: Optional[str] = None
    episode_count: int = 0


class EpisodeItem(BaseModel):
    id: int
    episode_number: int
    season_number: int
    name: str
    overview: str = ""
    air_date: Optional[str] = None
    runtime: Optional[int] = None
    still_path: Optional[str] = None
    vote_average: float = 0.0


class SeasonDetailResponse(BaseModel):
    tmdb_id: int
    season_number: int
    name: str
    overview: str = ""
    air_date: Optional[str] = None
    poster_path: Optional[str] = None
    episodes: list[EpisodeItem] = Field(default_factory=list)
    cast: list[CastMember] = Field(default_factory=list)
    crew: list[CrewMember] = Field(default_factory=list)
    cache_status: Literal["fresh", "stale_revalidating", "fetched"] = "fresh"


class BingeMetrics(BaseModel):
    total_episodes: int = 0
    average_runtime_min: int = 0
    total_minutes: int = 0
    hours_label: str = "0m"
    days_at_2h_per_day: float = 0.0
    weekend_feasible: bool = False


class BackdropAccent(BaseModel):
    dominant_hex: str = "#F59E0B"
    muted_hex: str = "#1E293B"


class ExternalIds(BaseModel):
    imdb_id: Optional[str] = None
    tvdb_id: Optional[int] = None


class LibraryEntryResponse(BaseModel):
    id: int
    user_id: int
    tmdb_id: int
    media_type: MediaType
    imdb_id: Optional[str] = None
    tvdb_id: Optional[int] = None
    title: str
    poster_path: Optional[str] = None
    status: str
    rating: Optional[float] = None
    reaction_tag: Optional[str] = None
    rewatch_count: int = 0
    current_rewatch: int = 0
    include_specials: bool = False
    notes: Optional[str] = None
    added_at: datetime
    updated_at: datetime


class LibraryUpsertRequest(BaseModel):
    tmdb_id: int
    media_type: MediaType
    title: Optional[str] = None
    poster_path: Optional[str] = None
    status: Optional[
        Literal[
            "Watching",
            "Plan to Watch",
            "On Hold",
            "Dropped",
            "Completed",
        ]
    ] = None
    include_specials: Optional[bool] = None
    rating: Optional[float] = Field(default=None, ge=0.5, le=5.0)
    clear_rating: bool = False
    reaction_tag: Optional[str] = Field(default=None, max_length=32)
    clear_reaction: bool = False
    notes: Optional[str] = None


class TrailerVideo(BaseModel):
    key: str
    name: str
    site: str = "YouTube"
    type: str = "Trailer"
    official: bool = False


class HouseholdMemberEntry(BaseModel):
    user_id: int
    username: str
    display_name: str
    avatar_color: str
    status: str
    rating: Optional[float] = None
    updated_at: datetime


class MediaDetailResponse(BaseModel):
    tmdb_id: int
    media_type: MediaType
    title: str
    original_title: Optional[str] = None
    tagline: Optional[str] = None
    overview: str = ""
    status: Optional[str] = None
    poster_path: Optional[str] = None
    backdrop_path: Optional[str] = None
    release_date: Optional[str] = None
    year: Optional[str] = None
    runtime: Optional[int] = None
    episode_run_time: list[int] = Field(default_factory=list)
    number_of_seasons: Optional[int] = None
    number_of_episodes: Optional[int] = None
    vote_average: float = 0.0
    vote_count: int = 0
    imdb_rating: Optional[float] = None
    imdb_votes: Optional[int] = None
    genres: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    origin_country: list[str] = Field(default_factory=list)
    original_language: Optional[str] = None
    networks: list[str] = Field(default_factory=list)
    external_ids: ExternalIds = Field(default_factory=ExternalIds)
    cast: list[CastMember] = Field(default_factory=list)
    crew: list[CrewMember] = Field(default_factory=list)
    seasons: list[SeasonSummary] = Field(default_factory=list)
    watch_providers: WatchProviderCountry
    recommendations: list[MediaSummary] = Field(default_factory=list)
    binge_metrics: BingeMetrics = Field(default_factory=BingeMetrics)
    accent: BackdropAccent = Field(default_factory=BackdropAccent)
    library_entry: Optional[LibraryEntryResponse] = None
    in_media_server: list[str] = Field(default_factory=list)
    trailers: list[TrailerVideo] = Field(default_factory=list)
    household_members: list[HouseholdMemberEntry] = Field(default_factory=list)
    cache_status: Literal["fresh", "stale_revalidating", "fetched"] = "fresh"
    cached_at: datetime
    expires_at: datetime


class PersonCreditItem(BaseModel):
    tmdb_id: int
    media_type: MediaType
    title: str
    character_or_job: Optional[str] = None
    poster_path: Optional[str] = None
    release_date: Optional[str] = None
    vote_average: float = 0.0
    in_library: bool = False
    library_status: Optional[str] = None


class PersonDetailResponse(BaseModel):
    id: int
    name: str
    biography: str = ""
    birthday: Optional[str] = None
    place_of_birth: Optional[str] = None
    known_for_department: Optional[str] = None
    profile_path: Optional[str] = None
    credits: list[PersonCreditItem] = Field(default_factory=list)
    library_overlap_count: int = 0
    cache_status: Literal["fresh", "stale_revalidating", "fetched"] = "fresh"


class SearchResponse(BaseModel):
    query: str
    local_results: list[MediaSummary] = Field(default_factory=list)
    remote_results: list[MediaSummary] = Field(default_factory=list)
    tmdb_configured: bool = True
    notice: Optional[str] = None


class TrendingResponse(BaseModel):
    results: list[MediaSummary] = Field(default_factory=list)
    source: Literal["tmdb_cached", "local_fallback"] = "tmdb_cached"
    tmdb_configured: bool = True


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    app: str
    version: str
    sqlite_wal: bool
    data_dir_writable: bool
    tmdb_configured: bool
    default_country: str


class CacheStatsResponse(BaseModel):
    tmdb_client: dict[str, Any]
    database_counts: dict[str, int]
    image_cache: dict[str, Any]
