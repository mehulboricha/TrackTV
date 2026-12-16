from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

ImportFormat = Literal[
    "auto",
    "tvtime_gdpr",
    "imdb_csv",
    "letterboxd",
    "trakt_json",
    "simkl",
    "mal_xml",
    "tracktv_json",
]

WebhookProvider = Literal["ntfy", "telegram", "discord", "home_assistant"]


class ImportJobResponse(BaseModel):
    id: int
    user_id: int
    source_format: str
    filename: str
    status: str
    total_items: int
    processed_items: int
    imported_items: int
    skipped_items: int
    failed_items: int
    checkpoint_index: int
    errors: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None


class CalendarEvent(BaseModel):
    date: str  # YYYY-MM-DD
    event_type: Literal["episode", "movie"]
    tmdb_id: int
    title: str
    poster_path: Optional[str] = None
    season_number: Optional[int] = None
    episode_number: Optional[int] = None
    episode_name: Optional[str] = None
    overview: str = ""
    library_status: Optional[str] = None
    days_until: int = 0


class CalendarResponse(BaseModel):
    start_date: str
    end_date: str
    timezone: str
    events: list[CalendarEvent] = Field(default_factory=list)
    upcoming_countdown: list[CalendarEvent] = Field(default_factory=list)


class CalendarTokenResponse(BaseModel):
    ics_token: str
    feed_path: str


class NotificationChannelCreateRequest(BaseModel):
    provider: WebhookProvider
    name: str = Field(min_length=1, max_length=120)
    config: dict[str, Any]
    notify_episodes: bool = True
    notify_status_changes: bool = True


class NotificationChannelResponse(BaseModel):
    id: int
    provider: WebhookProvider
    name: str
    config: dict[str, Any]
    notify_episodes: bool
    notify_status_changes: bool
    is_active: bool
    last_notified_at: Optional[datetime] = None
    created_at: datetime


class StatsBreakdownItem(BaseModel):
    label: str
    count: int
    minutes: int = 0


class HeatmapDay(BaseModel):
    date: str
    count: int


class YearlyWrappedSummary(BaseModel):
    year_label: str
    total_hours: float
    total_movies: int
    total_episodes: int
    top_genre: Optional[str] = None
    top_reaction: Optional[str] = None
    top_binged_show: Optional[str] = None
    top_binged_episodes: int = 0
    longest_streak_days: int = 0
    binge_velocity_eps_per_week: float = 0.0
    completion_rate_percent: float = 0.0
    drop_rate_percent: float = 0.0


class StatsOverviewResponse(BaseModel):
    wrapped: YearlyWrappedSummary
    status_counts: dict[str, int] = Field(default_factory=dict)
    heatmap: list[HeatmapDay] = Field(default_factory=list)
    genres: list[StatsBreakdownItem] = Field(default_factory=list)
    decades: list[StatsBreakdownItem] = Field(default_factory=list)
    countries: list[StatsBreakdownItem] = Field(default_factory=list)
    reactions: list[StatsBreakdownItem] = Field(default_factory=list)
    ratings: list[StatsBreakdownItem] = Field(default_factory=list)


class SyncStatusResponse(BaseModel):
    imdb_ratings_count: int
    imdb_last_sync: Optional[dict[str, Any]] = None
    tv_changes_last_sync: Optional[dict[str, Any]] = None
