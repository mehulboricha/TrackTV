from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field

from app.schemas.media import MediaType

ServerType = Literal["jellyfin", "plex", "emby"]


class MediaServerTokenCreateRequest(BaseModel):
    server_type: ServerType
    name: str = Field(min_length=1, max_length=120)


class MediaServerTokenResponse(BaseModel):
    id: int
    server_type: ServerType
    name: str
    webhook_token: str
    webhook_path: str
    last_scrobble_at: Optional[datetime] = None
    created_at: datetime


class ScrobbleEventResponse(BaseModel):
    id: int
    server_type: str
    event_name: str
    title: str
    tmdb_id: Optional[int] = None
    media_type: Optional[str] = None
    season_number: Optional[int] = None
    episode_number: Optional[int] = None
    status: str
    received_at: datetime


class ScrobbleResultResponse(BaseModel):
    status: Literal["matched", "ignored", "unmatched"]
    event_name: str
    title: str
    tmdb_id: Optional[int] = None
    media_type: Optional[str] = None
    season_number: Optional[int] = None
    episode_number: Optional[int] = None


class CollectionPartItem(BaseModel):
    tmdb_id: int
    title: str
    poster_path: Optional[str] = None
    release_date: Optional[str] = None
    vote_average: float = 0.0
    in_library: bool = False
    library_status: Optional[str] = None


class MovieCollectionResponse(BaseModel):
    collection_id: int
    name: str
    parts: list[CollectionPartItem] = Field(default_factory=list)
