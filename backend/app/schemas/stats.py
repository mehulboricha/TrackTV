from typing import Optional
from pydantic import BaseModel, Field


class StatsBreakdownItem(BaseModel):
    label: str
    count: int
    minutes: int = 0


class HeatmapDay(BaseModel):
    date: str
    count: int
    dominant_reaction: Optional[str] = None
    titles: list[str] = Field(default_factory=list)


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
