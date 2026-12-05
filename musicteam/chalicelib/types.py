from datetime import date
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from typing import Annotated
from typing import Any
from typing import Literal
from typing import Self

import jwt
from chalice.app import HeadersType
from chalice.app import Response
from chalicelib.config import SITE_SECRET
from pydantic import BaseModel
from pydantic import Field
from pydantic import field_validator
from pydantic import model_validator


class _ReplacementModel(BaseModel):
    @property
    def any_replacements(self) -> bool:
        return bool(self.model_fields_set)

    @property
    def replacement_sql(self) -> str:
        return ", ".join(f"{field} = :{field}" for field in self.model_fields_set)

    @property
    def replacement_params(self) -> dict[str, Any]:
        return {field: getattr(self, field) for field in self.model_fields_set}


class _CoreModel(BaseModel):
    id: str
    created_on: datetime
    creator_id: str


class _CoreRevisionModel(BaseModel):
    rev_id: str
    rev_created_on: datetime
    rev_changed_by: str | None
    id: str


# API Models


class ServerError(BaseModel):
    Code: str
    Message: str


class IndexResponse(BaseModel):
    status: Literal["ok", "down"]
    version: str
    deployedAt: str


class LoginResponse(BaseModel):
    token: str


UserRole = Literal["admin", "manager", "leader", "viewer", "pending", "inactive"]


class User(BaseModel):
    id: str
    name: str
    provider_id: str
    email: str
    picture: str | None = None
    role: UserRole
    api_key: str | None = None

    @classmethod
    def from_token(cls, token: str) -> Self:
        return cls.model_validate(jwt.decode(token, SITE_SECRET, algorithms="HS256"))

    def to_token(self) -> str:
        return jwt.encode(
            {
                "nbf": datetime.now(tz=timezone.utc),
                "exp": datetime.now(tz=timezone.utc) + timedelta(days=14),
            }
            | self.model_dump(),
            SITE_SECRET,
            algorithm="HS256",
        )

    def has_role(self, role: UserRole) -> bool:
        """True if this user's role is equal or higher to the provided role."""
        role_order: list[UserRole] = [
            "admin",
            "manager",
            "leader",
            "viewer",
            "pending",
            "inactive",
        ]
        return role_order.index(self.role) <= role_order.index(role)

    @classmethod
    def unauthenticated(cls) -> Self:
        return cls(
            id="u:00000000-0000-0000-0000-000000000000",
            name="Unauthenticated",
            provider_id="",
            email="",
            picture="",
            role="pending",
        )


class UpdateUser(_ReplacementModel):
    name: str | None = None
    email: str | None = None
    picture: str | None = None
    role: UserRole | None = None


class UserList(BaseModel):
    users: list[User]


class UserApikey(BaseModel):
    api_key: str


class NewSong(BaseModel):
    title: str
    authors: list[str]
    ccli_num: int | None = Field(title="CCLI Number")
    tags: list[str] = []


class UpdateSong(_ReplacementModel):
    title: str | None = None
    authors: list[str] | None = None
    ccli_num: int | None = Field(None, title="CCLI Number")
    tags: list[str] | None = None


class Song(_CoreModel, NewSong):
    last_modified: datetime


class SongList(BaseModel):
    songs: list[Song]


class ListSongParams(BaseModel):
    ccli_num: int | None = None
    title: str | None = None


class SearchSongParams(BaseModel):
    q: str = Field(title="Search query")


class SearchSongHit(BaseModel):
    song: Song
    highlighted: str
    rank: float


class SearchSongList(BaseModel):
    hits: list[SearchSongHit]


class _SearchSongRow(Song):
    highlighted: str
    rank: float

    @property
    def hit(self) -> SearchSongHit:
        return SearchSongHit(
            song=Song(
                id=self.id,
                title=self.title,
                authors=self.authors,
                ccli_num=self.ccli_num,
                tags=self.tags,
                created_on=self.created_on,
                creator_id=self.creator_id,
                last_modified=self.last_modified,
            ),
            highlighted=self.highlighted,
            rank=self.rank,
        )


class NewSongVersion(BaseModel):
    label: str
    verse_order: str | None = None
    lyrics: str | None = None
    tags: list[str] = []


class UpdateSongVersion(_ReplacementModel):
    label: str | None = None
    verse_order: str | None = None
    lyrics: str | None = None
    tags: list[str] | None = None


class SongVersion(_CoreModel, NewSongVersion):
    song_id: str


class SongVersionList(BaseModel):
    song_versions: list[SongVersion]


class NewSongSheet(BaseModel):
    type: str
    key: str
    tags: list[str] = []
    object_id: str
    object_type: str
    auto_verse_order: bool = True


class UpdateSongSheet(_ReplacementModel):
    type: str | None = None
    key: str | None = None
    tags: list[str] | None = None
    object_id: str | None = None
    object_type: str | None = None
    auto_verse_order: bool | None = None


class SongSheet(_CoreModel, NewSongSheet):
    song_version_id: str


class SongSheetList(BaseModel):
    song_sheets: list[SongSheet]


class SongRevisionSong(_CoreRevisionModel, NewSong):
    rev_type: Literal["song"]


class SongRevisionSongVersion(_CoreRevisionModel, NewSongVersion):
    rev_type: Literal["song_version"]
    song_id: str


class SongRevisionSongSheet(_CoreRevisionModel, NewSongSheet):
    rev_type: Literal["song_sheet"]
    song_id: str
    song_version_id: str


SongRevision = Annotated[
    SongRevisionSong | SongRevisionSongVersion | SongRevisionSongSheet,
    Field(discriminator="rev_type"),
]


class SongRevisionList(BaseModel):
    song_revisions: list[SongRevision]


class _Object(BaseModel):
    object_id: str
    object_type: str


class NewSongMedia(BaseModel):
    title: str
    url: str | None = None
    object_id: str | None = None
    media_type: str | None = None
    tags: list[str] = []

    @model_validator(mode="after")
    def must_set_either_object_or_url(self) -> Self:
        if not self.url and not self.object_id:
            raise ValueError("Must provide either URL or uploaded object ID")
        if self.url and self.object_id:
            raise ValueError("Cannot provide both URL and uploaded object ID")
        if self.object_id and not self.media_type:
            raise ValueError("Must provide media type when using object ID")
        if self.url and self.media_type:
            raise ValueError("Cannot provide media type when using URL")
        return self


class UpdateSongMedia(_ReplacementModel):
    title: str | None = None
    url: str | None = None
    object_id: str | None = None
    media_type: str | None = None
    tags: list[str] | None = None


class SongMedia(_CoreModel, NewSongMedia):
    song_version_id: str


class SongMediaList(BaseModel):
    song_media: list[SongMedia]


class NewSetlist(BaseModel):
    leader_name: str
    service_date: date | None = None
    tags: list[str] = []
    title: str | None = None
    participants: list[str] = []

    @field_validator("participants", mode="before")
    @classmethod
    def ensure_participants(cls, value: Any) -> Any:
        if value is None:
            return []
        return value


class UpdateSetlist(_ReplacementModel):
    leader_name: str | None = None
    service_date: date | None = None
    tags: list[str] | None = None
    title: str | None = None
    participants: list[str] | None = None


class Setlist(_CoreModel, NewSetlist):
    music_packet_object_id: str | None = None
    recording: Literal["uploaded", "marked"] | None = None


class SetlistList(BaseModel):
    setlists: list[Setlist]


class GetPacketPdfParams(BaseModel):
    two_page_align: bool = False


class NewSetlistPosition(BaseModel):
    index: int
    label: str
    is_music: bool
    presenter: str | None = None
    status: Literal["open", "in-progress", "final"] | None = None


class UpdateSetlistPosition(_ReplacementModel):
    index: int | None = None
    label: str | None = None
    is_music: bool | None = None
    presenter: str | None = None
    status: Literal["open", "in-progress", "final"] | None = None


class UpdateSetlistPositions(BaseModel):
    new_indexes: dict[str, int] | None = None


class SetlistPosition(NewSetlistPosition):
    id: str
    setlist_id: str


class SetlistPositionList(BaseModel):
    positions: list[SetlistPosition]


SetlistSheetType = Literal[
    "1:primary",
    "2:secondary",
    "3:extra",
    "4:candidate-high",
    "5:candidate",
    "6:candidate-low",
]


class NewSetlistSheet(BaseModel):
    type: SetlistSheetType
    song_sheet_id: str
    setlist_position_id: str | None = None


class UpdateSetlistSheet(_ReplacementModel):
    type: SetlistSheetType | None = None
    setlist_position_id: str | None = None


class SetlistSheet(NewSetlistSheet):
    id: str
    setlist_id: str
    song_version_id: str
    song_id: str


class SetlistSheetList(BaseModel):
    sheets: list[SetlistSheet]


class PositionLyricDetails(BaseModel):
    position_id: str
    title: str
    lyrics: str | None
    verse_order: str | None = None


class _PositionSheetDetails(BaseModel):
    position_id: str
    title: str
    verse_order: str | None = None
    key: str
    auto_verse_order: bool
    object_id: str
    object_type: str


class SetlistInfo(BaseModel):
    service_date: date | None
    title: str | None
    lyrics: list[PositionLyricDetails]


class NewSetlistRecording(BaseModel):
    tags: list[str] = []
    object_id: str
    object_type: str
    duration: float
    waveform: str | None = None


class UpdateSetlistRecording(_ReplacementModel):
    tags: list[str] | None = None
    object_id: str | None = None
    object_type: str | None = None
    duration: float | None = None
    waveform: str | None = None


class SetlistRecording(_CoreModel, NewSetlistRecording):
    setlist_id: str


class SetlistRecordingList(BaseModel):
    recordings: list[SetlistRecording]


class NewSetlistRecordingMark(BaseModel):
    offset_sec: float
    setlist_position_id: str | None
    song_version_id: str | None
    cue_title: str | None


class UpdateSetlistRecordingMark(_ReplacementModel):
    offset_sec: float | None = None
    setlist_position_id: str | None = None
    song_version_id: str | None = None
    cue_title: str | None = None


class SetlistRecordingMark(NewSetlistRecordingMark):
    id: str
    recording_id: str
    song_id: str | None
    setlist_id: str | None


class SetlistRecordingMarkList(BaseModel):
    marks: list[SetlistRecordingMark]


class NewSetlistTemplate(BaseModel):
    title: str
    tags: list[str] = []


class UpdateSetlistTemplate(_ReplacementModel):
    title: str | None = None
    tags: list[str] | None = None


class SetlistTemplate(_CoreModel, NewSetlistTemplate):
    pass


class SetlistTemplateList(BaseModel):
    templates: list[SetlistTemplate]


class NewSetlistTemplatePosition(BaseModel):
    index: int
    label: str
    is_music: bool
    presenter: str | None = None


class UpdateSetlistTemplatePosition(_ReplacementModel):
    index: int | None = None
    label: str | None = None
    is_music: bool | None = None
    presenter: str | None = None


class SetlistTemplatePosition(NewSetlistTemplatePosition):
    id: str
    template_id: str


class SetlistTemplatePositionList(BaseModel):
    positions: list[SetlistTemplatePosition]


class NewComment(BaseModel):
    comment: str


class UpdateComment(_ReplacementModel):
    comment: str | None = None


class Comment(_CoreModel, NewComment):
    resource_id: str


class CommentList(BaseModel):
    comments: list[Comment]


class UploadParams(BaseModel):
    base64: bool | None = None


class UploadDirectFields(BaseModel):
    content_type: str


class UploadDirect(BaseModel):
    url: str
    fields: dict[str, str]


class ObjectId(BaseModel):
    id: str


class Entry(BaseModel):
    entry: str
    count: int


class EntryList(BaseModel):
    entries: list[Entry]


class SongHistory(BaseModel):
    recent_played: date | None
    recent_played_setlist_id: str | None
    first_played: date | None
    first_played_setlist_id: str | None
    num_played: int
    num_played_past_year: int


class SongHistorySetlist(BaseModel):
    id: str
    leader_name: str
    service_date: date | None
    sheet_ids: list[str]


class SongHistorySetlists(BaseModel):
    setlists: list[SongHistorySetlist]


class SparkLineHistoryPoint(BaseModel):
    mo_yr: date
    count: int

    def __lt__(self, other: "SparkLineHistoryPoint") -> bool:
        return self.mo_yr < other.mo_yr


class SparkLineHistory(BaseModel):
    songs: dict[str, list[SparkLineHistoryPoint]]


class _SparkLineHistoryRow(BaseModel):
    month_year: date
    song_id: str
    appearances: int


class TopSongParams(BaseModel):
    ranking: Literal["alltime", "recent", "weighted"] = "alltime"
    num: int = 50


class TopSong(Song):
    appearances: int | float


class TopSongs(BaseModel):
    songs: list[TopSong]


# Chalice response types
class KnownResponse(Response):
    _code = 200
    _response_bytes: bool = False
    _response_model: type[BaseModel] | None = None

    def __init__(self, body: Any = "", headers: HeadersType | None = None):
        super().__init__(body, headers, self._code)


class NoContent(KnownResponse):
    """No Content. The request was successful but there is nothing to return."""

    _code = 204


class Found(KnownResponse):
    """Found. The URI of the requested resource has been changed temporarily."""

    _code = 302

    def __init__(self, location: str):
        super().__init__(headers={"Location": location})


class BadRequest(KnownResponse):
    """Bad request. The request could not be completed as specified."""

    _code = 400
    _response_model = ServerError

    def __init__(self, message: str = ""):
        super().__init__(ServerError(Code="BadRequest", Message=message))


class Forbidden(KnownResponse):
    """Forbidden. Based on your user permissions, you may not perform this operation."""

    _code = 403
    _response_model = ServerError

    def __init__(self, message: str = ""):
        super().__init__(ServerError(Code="Forbidden", Message=message))


class NotFound(KnownResponse):
    """Not Found. The requested resource does not exist."""

    _code = 404
    _response_model = ServerError

    def __init__(self, message: str = ""):
        super().__init__(ServerError(Code="NotFound", Message=message))


class Conflict(KnownResponse):
    """Conflict. The request conflicts with the current state of the server."""

    _code = 409
    _response_model = ServerError

    def __init__(self, message: str = ""):
        super().__init__(ServerError(Code="Conflict", Message=message))


class TooManyRequests(KnownResponse):
    """Too Many Requests. The server cannot handle the rate of requests it is
    receiving."""

    _code = 429
    _response_model = ServerError


class Error(KnownResponse):
    """Error. Something went wrong on the server side."""

    _code = 500
    _response_model = ServerError


class Download(KnownResponse):
    """Object download."""

    _response_bytes = True


class PartialDownload(KnownResponse):
    """Range request download."""

    _code = 206
    _response_bytes = True
