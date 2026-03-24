from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Platform(str, Enum):
    TIKTOK = "tiktok"
    REELS = "reels"
    SHORTS = "shorts"
    VK = "vk"


class SourceStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"


class SourceCreate(BaseModel):
    platform: Platform
    url: str
    status: SourceStatus = SourceStatus.ACTIVE
    parse_interval_minutes: Optional[int] = 30


class SourceBulkCreate(BaseModel):
    platform: Platform
    urls: list[str]
    status: SourceStatus = SourceStatus.ACTIVE
    parse_interval_minutes: Optional[int] = 30


class SourceResponse(BaseModel):
    id: str
    platform: str  # accept any DB value; UI supports tiktok/reels/shorts/vk
    url: str
    status: SourceStatus
    parse_interval_minutes: Optional[int] = 30
    last_parsed_at: Optional[datetime] = None
    avg_views_last_20: Optional[int] = None
    avg_views_last_20_count: Optional[int] = None
    avg_views_last_20_updated_at: Optional[datetime] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class TopicCreate(BaseModel):
    keyword: str
    description: Optional[str] = None


class TopicResponse(BaseModel):
    id: str
    keyword: str
    description: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class VideoResponse(BaseModel):
    id: str
    source_id: str
    external_id: str
    title: str
    description: Optional[str] = None
    ai_summary: Optional[str] = None
    virality_score: int = Field(ge=1, le=10)
    is_viral: bool
    storage_path: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class PublishedVideoAnalytics(BaseModel):
    """Analytics for videos distributed to performers and published with links."""

    distribution_id: str
    result_id: Optional[str] = None
    video_id: str
    user_id: Optional[str] = None
    user_name: Optional[str] = None
    video_title: str
    video_platform: Optional[str] = None
    topic_id: Optional[str] = None
    performer_code: Optional[str] = None
    performer_sequence: Optional[int] = None
    completed: bool = False
    assigned_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    result_url: Optional[str] = None
    result_platform: Optional[str] = None
    result_created_at: Optional[datetime] = None
    analyze_interval_minutes: Optional[int] = None
    last_analyzed_at: Optional[datetime] = None
    views: Optional[int] = None
    likes: Optional[int] = None
    comments: Optional[int] = None
    shares: Optional[int] = None

