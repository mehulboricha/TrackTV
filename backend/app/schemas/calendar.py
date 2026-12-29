from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

WebhookProvider = Literal["ntfy", "telegram", "discord", "home_assistant"]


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
    catch_up_eps_per_week: Optional[float] = None
    catch_up_tight: bool = False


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
