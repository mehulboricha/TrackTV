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


class SyncStatusResponse(BaseModel):
    imdb_ratings_count: int
    imdb_last_sync: Optional[dict[str, Any]] = None
    tv_changes_last_sync: Optional[dict[str, Any]] = None
