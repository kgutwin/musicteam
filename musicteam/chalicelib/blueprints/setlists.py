import hashlib
from io import StringIO

from chalice.app import Blueprint
from chalicelib import db
from chalicelib import pdf
from chalicelib import storage
from chalicelib.middleware import session_role
from chalicelib.middleware import session_user
from chalicelib.types import _Object
from chalicelib.types import _PositionSheetDetails
from chalicelib.types import Conflict
from chalicelib.types import Download
from chalicelib.types import Forbidden
from chalicelib.types import Found
from chalicelib.types import GetPacketPdfParams
from chalicelib.types import NewSetlist
from chalicelib.types import NewSetlistPosition
from chalicelib.types import NewSetlistRecording
from chalicelib.types import NewSetlistRecordingMark
from chalicelib.types import NewSetlistSheet
from chalicelib.types import NewSetlistTemplate
from chalicelib.types import NewSetlistTemplatePosition
from chalicelib.types import NoContent
from chalicelib.types import NotFound
from chalicelib.types import PartialDownload
from chalicelib.types import PositionLyricDetails
from chalicelib.types import Setlist
from chalicelib.types import SetlistInfo
from chalicelib.types import SetlistList
from chalicelib.types import SetlistPosition
from chalicelib.types import SetlistPositionList
from chalicelib.types import SetlistRecording
from chalicelib.types import SetlistRecordingList
from chalicelib.types import SetlistRecordingMark
from chalicelib.types import SetlistRecordingMarkList
from chalicelib.types import SetlistSheet
from chalicelib.types import SetlistSheetList
from chalicelib.types import SetlistTemplate
from chalicelib.types import SetlistTemplateList
from chalicelib.types import SetlistTemplatePosition
from chalicelib.types import SetlistTemplatePositionList
from chalicelib.types import UpdateSetlist
from chalicelib.types import UpdateSetlistPosition
from chalicelib.types import UpdateSetlistPositions
from chalicelib.types import UpdateSetlistRecording
from chalicelib.types import UpdateSetlistRecordingMark
from chalicelib.types import UpdateSetlistSheet
from chalicelib.types import UpdateSetlistTemplate
from chalicelib.types import UpdateSetlistTemplatePosition

bp = Blueprint(__name__)


def build_hash(parts: list[str]) -> str:
    """Turn the string parts into a hash.

    >>> build_hash(["foo", "bar"])
    'c3ab8ff13720e8ad9047dd39466b3c8974e592c2fa383d4a3960714caef0c4f2'

    """
    m = hashlib.sha256()
    for part in parts:
        m.update(part.encode())
    return m.hexdigest()


@bp.route("/setlists", methods=["GET"])
def list_setlists() -> Forbidden | SetlistList:
    if not session_role(bp.current_request, "viewer"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "WITH recording_counts AS ("
            "  SELECT"
            "    setlist_recordings.setlist_id,"
            "    count(DISTINCT setlist_recordings.id) AS num_recordings,"
            "    count(setlist_recording_marks.id) AS num_marks"
            "  FROM setlist_recordings"
            "  LEFT JOIN setlist_recording_marks"
            "  ON setlist_recordings.id = setlist_recording_marks.recording_id"
            "  GROUP BY setlist_recordings.setlist_id"
            ") "
            "SELECT"
            "    id, leader_name, service_date, tags, title, participants,"
            "    CASE"
            "       WHEN recording_counts.num_marks > 0 THEN 'marked'"
            "       WHEN recording_counts.num_recordings > 0 THEN 'uploaded'"
            "       ELSE NULL"
            "    END AS recording,"
            "    music_packet_object_id, created_on, creator_id "
            "FROM setlists "
            "LEFT JOIN recording_counts ON setlists.id = recording_counts.setlist_id "
            "ORDER BY service_date DESC",
            output=Setlist,
        )
        return SetlistList(setlists=curs.fetchall())


@bp.route("/setlists", methods=["POST"])
def new_setlist(request_body: NewSetlist) -> Forbidden | Setlist:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "INSERT INTO setlists ("
            "  leader_name, service_date, tags, title, participants, creator_id"
            ") VALUES ("
            "  :leader_name, :service_date, :tags, :title, :participants, :creator_id"
            ") "
            "RETURNING"
            "  id, leader_name, service_date, tags, title, participants, created_on,"
            "  creator_id",
            request_body.model_dump()
            | {"creator_id": session_user(bp.current_request).id},
            output=Setlist,
        )
        setlist = curs.fetchone()
        assert setlist is not None

    return setlist


@bp.route("/setlists/{setlist_id}", methods=["GET"])
def get_setlist(setlist_id: str) -> Forbidden | NotFound | Setlist:
    if not session_role(bp.current_request, "viewer"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "WITH recording_counts AS ("
            "  SELECT"
            "    setlist_recordings.setlist_id,"
            "    count(DISTINCT setlist_recordings.id) AS num_recordings,"
            "    count(setlist_recording_marks.id) AS num_marks"
            "  FROM setlist_recordings"
            "  LEFT JOIN setlist_recording_marks"
            "  ON setlist_recordings.id = setlist_recording_marks.recording_id"
            "  WHERE setlist_recordings.setlist_id = :setlist_id"
            "  GROUP BY setlist_recordings.setlist_id"
            ") "
            "SELECT"
            "  id, leader_name, service_date, tags, title, participants,"
            "  CASE"
            "     WHEN recording_counts.num_marks > 0 THEN 'marked'"
            "     WHEN recording_counts.num_recordings > 0 THEN 'uploaded'"
            "     ELSE NULL"
            "  END AS recording,"
            "  music_packet_object_id, created_on, creator_id "
            "FROM setlists "
            "LEFT JOIN recording_counts ON setlists.id = recording_counts.setlist_id "
            "WHERE id = :setlist_id",
            {"setlist_id": setlist_id},
            output=Setlist,
        )
        setlist = curs.fetchone()
        return setlist if setlist is not None else NotFound()


@bp.route("/setlists/{setlist_id}", methods=["PUT"])
def update_setlist(
    setlist_id: str, request_body: UpdateSetlist
) -> Forbidden | NotFound | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    if not request_body.any_replacements:
        return NoContent()

    with db.connect() as conn:
        result = conn.execute(
            f"UPDATE setlists SET {request_body.replacement_sql} WHERE id = :id",
            {"id": setlist_id} | request_body.replacement_params,
        )
        return NoContent() if result else NotFound()


@bp.route("/setlists/{setlist_id}", methods=["DELETE"])
def delete_setlist(setlist_id: str) -> Forbidden | NotFound | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        result = conn.execute("DELETE FROM setlists WHERE id = :id", {"id": setlist_id})
        return NoContent() if result else NotFound()


@bp.route("/setlists/{setlist_id}/info", methods=["GET"])
def get_setlist_info(setlist_id: str) -> NotFound | SetlistInfo:
    """Retrieve basic information, including lyrics, for this setlist

    Specifying "LATEST" as the setlist_id will retrieve info about the
    most recent setlist that has passed.

    Note that this endpoint is intentionally unauthenticated to offer
    this info to the general community.

    """
    with db.connect() as conn:
        setlist = conn.execute(
            "SELECT"
            "  id, leader_name, service_date, tags, title, participants, created_on,"
            "  creator_id "
            "FROM setlists "
            "WHERE id = ("
            "  CASE WHEN :setlist_id = 'LATEST' THEN ("
            "    SELECT id FROM setlists WHERE service_date <= current_date"
            "    ORDER BY service_date DESC LIMIT 1"
            "  ) ELSE :setlist_id END"
            ")",
            {"setlist_id": setlist_id},
            output=Setlist,
        ).fetchone()

        if setlist is None:
            return NotFound()

        lyric_details = conn.execute(
            "WITH lyric_versions AS ("
            "  SELECT setlist_sheets.setlist_position_id, song_versions.id"
            "  FROM setlist_sheets"
            "  INNER JOIN song_sheets ON setlist_sheets.song_sheet_id = song_sheets.id"
            "  INNER JOIN song_versions"
            "     ON song_sheets.song_version_id = song_versions.id"
            "  WHERE setlist_sheets.setlist_id = :setlist_id"
            "    AND setlist_sheets.type NOT LIKE '%candidate%'"
            "  GROUP BY setlist_sheets.setlist_position_id, song_versions.id"
            ") "
            "SELECT"
            "  setlist_positions.id AS position_id,"
            "  songs.title,"
            "  song_versions.lyrics,"
            "  song_versions.verse_order "
            "FROM setlists "
            "INNER JOIN setlist_positions"
            "   ON setlists.id = setlist_positions.setlist_id "
            "INNER JOIN lyric_versions"
            "   ON setlist_positions.id = lyric_versions.setlist_position_id "
            "INNER JOIN song_versions"
            "   ON lyric_versions.id = song_versions.id "
            "INNER JOIN songs"
            "   ON song_versions.song_id = songs.id "
            "WHERE setlists.id = :setlist_id "
            "ORDER BY setlist_positions.index",
            {"setlist_id": setlist.id},
            output=PositionLyricDetails,
        ).fetchall()

    return SetlistInfo(
        service_date=setlist.service_date, title=setlist.title, lyrics=lyric_details
    )


@bp.route("/setlists/{setlist_id}/packet/lyrics", methods=["GET"])
def get_setlist_packet_lyrics(setlist_id: str) -> Forbidden | NotFound | Download:
    """Retrieve the text-format lyric packet for this setlist"""
    if not session_role(bp.current_request, "viewer"):
        return Forbidden()

    with db.connect() as conn:
        setlist = conn.execute(
            "SELECT"
            "  id, leader_name, service_date, tags, title, participants, created_on,"
            "  creator_id "
            "FROM setlists WHERE id = :setlist_id",
            {"setlist_id": setlist_id},
            output=Setlist,
        ).fetchone()

        if setlist is None:
            return NotFound()

        positions = conn.execute(
            "SELECT id, setlist_id, index, label, is_music, presenter, status "
            "FROM setlist_positions WHERE setlist_id = :setlist_id "
            "ORDER BY index",
            {"setlist_id": setlist_id},
            output=SetlistPosition,
        ).fetchall()

        lyric_details = conn.execute(
            "WITH lyric_versions AS ("
            "  SELECT setlist_sheets.setlist_position_id, song_versions.id"
            "  FROM setlist_sheets"
            "  INNER JOIN song_sheets ON setlist_sheets.song_sheet_id = song_sheets.id"
            "  INNER JOIN song_versions"
            "     ON song_sheets.song_version_id = song_versions.id"
            "  WHERE setlist_sheets.setlist_id = :setlist_id"
            "    AND setlist_sheets.type NOT LIKE '%candidate%'"
            "  GROUP BY setlist_sheets.setlist_position_id, song_versions.id"
            ") "
            "SELECT"
            "  setlist_positions.id AS position_id,"
            "  songs.title,"
            "  song_versions.lyrics,"
            "  song_versions.verse_order "
            "FROM setlists "
            "INNER JOIN setlist_positions"
            "   ON setlists.id = setlist_positions.setlist_id "
            "INNER JOIN lyric_versions"
            "   ON setlist_positions.id = lyric_versions.setlist_position_id "
            "INNER JOIN song_versions"
            "   ON lyric_versions.id = song_versions.id "
            "INNER JOIN songs"
            "   ON song_versions.song_id = songs.id "
            "WHERE setlists.id = :setlist_id "
            "ORDER BY setlist_positions.index",
            {"setlist_id": setlist_id},
            output=PositionLyricDetails,
        ).fetchall()

    fp = StringIO()
    fp.write(f"# Set list for {setlist.service_date}\n")
    fp.write(f"## Leader: {setlist.leader_name}\n")
    if setlist.title:
        fp.write(f"## Title: {setlist.title}\n")
    if setlist.participants:
        fp.write(f"## Team: {', '.join(setlist.participants)}\n")
    fp.write("\n\n")

    fp.write("Set list:\n")
    fp.write("---------\n")
    for pos in positions:
        fp.write(f"- {pos.label}")
        if pos.presenter:
            fp.write(f" ({pos.presenter})")
        fp.write("\n")

        for lyric in lyric_details:
            if lyric.position_id == pos.id:
                fp.write(f"   - ** {lyric.title} **\n")

    fp.write("\n\n\n")

    for pos in positions:
        for lyric in lyric_details:
            if lyric.position_id != pos.id:
                continue

            if lyric.verse_order:
                fp.write(f"[[ Verse order: {lyric.verse_order} ]]\n")

            if lyric.lyrics:
                fp.write(lyric.lyrics)
            else:
                fp.write(f"** LYRICS NOT AVAILABLE FOR {lyric.title} **")
            fp.write("\n\n")

    fp.seek(0)

    return Download(fp.read().encode(), headers={"Content-Type": "text/plain"})


@bp.route("/setlists/{setlist_id}/packet/pdf", methods=["GET"])
def get_setlist_packet_pdf(
    setlist_id: str, query_params: GetPacketPdfParams
) -> Forbidden | NotFound | Download | PartialDownload | Found:
    """Retrieve the PDF-format packet for this setlist"""
    if not session_role(bp.current_request, "viewer"):
        return Forbidden()

    with db.connect() as conn:
        setlist = conn.execute(
            "SELECT"
            "  id, leader_name, service_date, tags, title, participants,"
            "  music_packet_object_id, created_on, creator_id "
            "FROM setlists WHERE id = :setlist_id",
            {"setlist_id": setlist_id},
            output=Setlist,
        ).fetchone()

        if setlist is None:
            return NotFound()

        positions = conn.execute(
            "SELECT id, setlist_id, index, label, is_music, presenter, status "
            "FROM setlist_positions WHERE setlist_id = :setlist_id "
            "ORDER BY index",
            {"setlist_id": setlist_id},
            output=SetlistPosition,
        ).fetchall()

        sheet_details = conn.execute(
            "SELECT"
            "  setlist_positions.id AS position_id,"
            "  songs.title,"
            "  song_versions.verse_order,"
            "  song_sheets.key,"
            "  song_sheets.auto_verse_order,"
            "  song_sheets.object_type,"
            "  song_sheets.object_id "
            "FROM setlists "
            "INNER JOIN setlist_positions"
            "   ON setlists.id = setlist_positions.setlist_id "
            "INNER JOIN setlist_sheets"
            "   ON setlist_positions.id = setlist_sheets.setlist_position_id "
            "INNER JOIN song_sheets"
            "   ON setlist_sheets.song_sheet_id = song_sheets.id "
            "INNER JOIN song_versions"
            "   ON song_sheets.song_version_id = song_versions.id "
            "INNER JOIN songs"
            "   ON song_versions.song_id = songs.id "
            "WHERE setlists.id = :setlist_id "
            "  AND setlist_sheets.type NOT LIKE '%candidate%' "
            "ORDER BY setlist_positions.index, setlist_sheets.type",
            {"setlist_id": setlist_id},
            output=_PositionSheetDetails,
        ).fetchall()

        packet_hash = build_hash(
            [
                setlist.model_dump_json(exclude={"music_packet_object_id"}),
                query_params.model_dump_json(),
            ]
            + [p.model_dump_json() for p in positions]
            + [d.model_dump_json() for d in sheet_details]
        )
        packet_object_id = storage.to_object_id(packet_hash)

        if setlist.music_packet_object_id == packet_object_id:
            return storage.get_download(
                setlist.music_packet_object_id, "application/pdf"
            )

    # build packet
    music_sheets = [pdf.make_cover_sheet(setlist, positions, sheet_details)]
    for obj in sheet_details:
        if obj.object_type == "application/pdf":
            sheet = pdf.read(obj.object_id)
        elif obj.object_type == "text/plain":
            sheet = pdf.text_to_pdf(
                storage.get(obj.object_id).read().decode(errors="replace")
            )
        else:
            raise NotImplementedError(f"file type not supported: {obj.object_type}")

        if obj.verse_order and obj.auto_verse_order:
            sheet = pdf.add_verse_order(sheet, obj.verse_order.split())

        music_sheets.append(sheet)

    packet = pdf.concatenate(
        music_sheets, two_page_align=query_params.two_page_align
    ).tobytes(garbage=3, deflate=True, use_objstms=1)

    storage.put(packet_object_id, packet)

    with db.connect() as conn:
        conn.execute(
            "UPDATE setlists SET music_packet_object_id = :music_packet_object_id "
            "WHERE id = :setlist_id",
            {"music_packet_object_id": packet_object_id, "setlist_id": setlist_id},
        )

    return Download(packet, headers={"Content-Type": "application/pdf"})


@bp.route("/setlists/{setlist_id}/pos", methods=["GET"])
def list_setlist_positions(setlist_id: str) -> Forbidden | SetlistPositionList:
    if not session_role(bp.current_request, "viewer"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "SELECT id, setlist_id, index, label, is_music, presenter, status "
            "FROM setlist_positions WHERE setlist_id = :setlist_id "
            "ORDER BY index",
            {"setlist_id": setlist_id},
            output=SetlistPosition,
        )
        return SetlistPositionList(positions=curs.fetchall())


@bp.route("/setlists/{setlist_id}/pos", methods=["POST"])
def new_setlist_position(
    setlist_id: str, request_body: NewSetlistPosition
) -> Forbidden | SetlistPosition:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "INSERT INTO setlist_positions ("
            "    setlist_id, index, label, is_music, presenter, status"
            ") VALUES ("
            "    :setlist_id, :index, :label, :is_music, :presenter, :status"
            ") "
            "RETURNING id, setlist_id, index, label, is_music, presenter, status",
            request_body.model_dump() | {"setlist_id": setlist_id},
            output=SetlistPosition,
        )
        setlist_position = curs.fetchone()
        assert setlist_position is not None

    return setlist_position


@bp.route("/setlists/{setlist_id}/pos", methods=["PUT"])
def update_setlist_positions(
    setlist_id: str, request_body: UpdateSetlistPositions
) -> Forbidden | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    if request_body.new_indexes:
        new_indexes = [
            {"index": v, "id": k, "setlist_id": setlist_id}
            for k, v in request_body.new_indexes.items()
        ]
        with db.connect() as conn:
            conn.executemany(
                "UPDATE setlist_positions SET index = :index "
                "WHERE id = :position_id AND setlist_id = :setlist_id",
                new_indexes,
            )

    return NoContent()


@bp.route("/setlists/{setlist_id}/pos/{position_id}", methods=["GET"])
def get_setlist_position(
    setlist_id: str, position_id: str
) -> Forbidden | NotFound | SetlistPosition:
    if not session_role(bp.current_request, "viewer"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "SELECT"
            "  id, setlist_id, index, label, is_music, presenter, status "
            "FROM setlist_positions "
            "WHERE id = :position_id AND setlist_id = :setlist_id",
            {"position_id": position_id, "setlist_id": setlist_id},
            output=SetlistPosition,
        )
        setlist_position = curs.fetchone()
        return setlist_position if setlist_position is not None else NotFound()


@bp.route("/setlists/{setlist_id}/pos/{position_id}", methods=["PUT"])
def update_setlist_position(
    setlist_id: str, position_id: str, request_body: UpdateSetlistPosition
) -> Forbidden | NotFound | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    if not request_body.any_replacements:
        return NoContent()

    with db.connect() as conn:
        result = conn.execute(
            f"UPDATE setlist_positions SET {request_body.replacement_sql} "
            f"WHERE id = :position_id AND setlist_id = :setlist_id",
            {"position_id": position_id, "setlist_id": setlist_id}
            | request_body.replacement_params,
        )
        return NoContent() if result else NotFound()


@bp.route("/setlists/{setlist_id}/pos/{position_id}", methods=["DELETE"])
def delete_setlist_position(
    setlist_id: str, position_id: str
) -> Forbidden | NotFound | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        result = conn.execute(
            "DELETE FROM setlist_positions "
            "WHERE id = :position_id AND setlist_id = :setlist_id",
            {"position_id": position_id, "setlist_id": setlist_id},
        )
        return NoContent() if result else NotFound()


@bp.route("/setlists/{setlist_id}/sheets", methods=["GET"])
def list_setlist_sheets(setlist_id: str) -> Forbidden | SetlistSheetList:
    if not session_role(bp.current_request, "viewer"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "SELECT"
            "  setlist_sheets.id,"
            "  setlist_sheets.setlist_id,"
            "  setlist_sheets.type,"
            "  setlist_sheets.song_sheet_id,"
            "  setlist_sheets.setlist_position_id,"
            "  song_versions.id AS song_version_id, "
            "  song_versions.song_id AS song_id "
            "FROM setlist_sheets "
            "INNER JOIN song_sheets ON song_sheets.id = setlist_sheets.song_sheet_id "
            "INNER JOIN song_versions ON"
            "  song_versions.id = song_sheets.song_version_id "
            "INNER JOIN songs ON songs.id = song_versions.song_id "
            "WHERE setlist_sheets.setlist_id = :setlist_id "
            "ORDER BY songs.title, song_sheets.key",
            {"setlist_id": setlist_id},
            output=SetlistSheet,
        )
        return SetlistSheetList(sheets=curs.fetchall())


@bp.route("/setlists/{setlist_id}/sheets", methods=["POST"])
def new_setlist_sheet(
    setlist_id: str, request_body: NewSetlistSheet
) -> Forbidden | Conflict | SetlistSheet:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        try:
            curs = conn.execute(
                "INSERT INTO setlist_sheets ("
                "  setlist_id, type, song_sheet_id, setlist_position_id"
                ") VALUES ("
                "  :setlist_id, :type, :song_sheet_id, :setlist_position_id"
                ") "
                "RETURNING id, setlist_id, type, song_sheet_id, setlist_position_id,"
                "  '' AS song_version_id, '' AS song_id",
                request_body.model_dump() | {"setlist_id": setlist_id},
                output=SetlistSheet,
            )
            sheet = curs.fetchone()
            assert sheet is not None
        except db.UniqueViolation:
            return Conflict("The selected sheet is already in this setlist position")

    return sheet


@bp.route("/setlists/{setlist_id}/sheets/{sheet_id}", methods=["GET"])
def get_setlist_sheet(
    setlist_id: str, sheet_id: str
) -> Forbidden | NotFound | SetlistSheet:
    if not session_role(bp.current_request, "viewer"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "SELECT"
            "  setlist_sheets.id,"
            "  setlist_sheets.setlist_id,"
            "  setlist_sheets.type,"
            "  setlist_sheets.song_sheet_id,"
            "  setlist_sheets.setlist_position_id,"
            "  song_versions.id AS song_version_id, "
            "  song_versions.song_id AS song_id "
            "FROM setlist_sheets "
            "INNER JOIN song_sheets ON song_sheets.id = setlist_sheets.song_sheet_id "
            "INNER JOIN song_versions ON"
            "  song_versions.id = song_sheets.song_version_id "
            "WHERE setlist_sheets.setlist_id = :setlist_id"
            "  AND setlist_sheets.id = :sheet_id",
            {"sheet_id": sheet_id, "setlist_id": setlist_id},
            output=SetlistSheet,
        )
        sheet = curs.fetchone()
        return sheet if sheet is not None else NotFound()


@bp.route("/setlists/{setlist_id}/sheets/{sheet_id}", methods=["PUT"])
def update_setlist_sheet(
    setlist_id: str, sheet_id: str, request_body: UpdateSetlistSheet
) -> Forbidden | NotFound | Conflict | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    if not request_body.any_replacements:
        return NoContent()

    with db.connect() as conn:
        try:
            result = conn.execute(
                f"UPDATE setlist_sheets SET {request_body.replacement_sql} "
                f"WHERE id = :sheet_id AND setlist_id = :setlist_id",
                {"sheet_id": sheet_id, "setlist_id": setlist_id}
                | request_body.replacement_params,
            )
            return NoContent() if result else NotFound()
        except db.UniqueViolation:
            return Conflict("The chosen sheet is already in this setlist position")


@bp.route("/setlists/{setlist_id}/sheets/{sheet_id}", methods=["DELETE"])
def delete_setlist_sheet(
    setlist_id: str, sheet_id: str
) -> Forbidden | NotFound | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        result = conn.execute(
            "DELETE FROM setlist_sheets "
            "WHERE id = :sheet_id AND setlist_id = :setlist_id",
            {"sheet_id": sheet_id, "setlist_id": setlist_id},
        )
        return NoContent() if result else NotFound()


@bp.route("/setlists/{setlist_id}/recordings", methods=["GET"])
def list_setlist_recordings(setlist_id: str) -> Forbidden | SetlistRecordingList:
    if not session_role(bp.current_request, "viewer"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "SELECT"
            "    id, setlist_id, tags, object_id, object_type, duration, waveform,"
            "    created_on, creator_id "
            "FROM setlist_recordings "
            "WHERE setlist_id = :setlist_id "
            "ORDER BY created_on ASC",
            {"setlist_id": setlist_id},
            output=SetlistRecording,
        )
        return SetlistRecordingList(recordings=curs.fetchall())


@bp.route("/setlists/{setlist_id}/recordings", methods=["POST"])
def new_setlist_recording(
    setlist_id: str, request_body: NewSetlistRecording
) -> Forbidden | SetlistRecording:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "INSERT INTO setlist_recordings ("
            "  setlist_id, tags, object_id, object_type, duration, waveform,"
            "  creator_id"
            ") VALUES ("
            "  :setlist_id, :tags, :object_id, :object_type, :duration, :waveform,"
            "  :creator_id"
            ") "
            "RETURNING id, setlist_id, tags, object_id, object_type, duration,"
            "  waveform, created_on, creator_id",
            request_body.model_dump()
            | {
                "setlist_id": setlist_id,
                "creator_id": session_user(bp.current_request).id,
            },
            output=SetlistRecording,
        )
        setlist_recording = curs.fetchone()
        assert setlist_recording is not None

    return setlist_recording


@bp.route("/setlists/{setlist_id}/recordings/{recording_id}", methods=["GET"])
def get_setlist_recording(
    setlist_id: str, recording_id: str
) -> Forbidden | NotFound | SetlistRecording:
    if not session_role(bp.current_request, "viewer"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "SELECT"
            "  id, setlist_id, tags, object_id, object_type, duration, waveform,"
            "  created_on, creator_id "
            "FROM setlist_recordings "
            "WHERE id = :recording_id AND setlist_id = :setlist_id",
            {"recording_id": recording_id, "setlist_id": setlist_id},
            output=SetlistRecording,
        )
        setlist_recording = curs.fetchone()
        return setlist_recording if setlist_recording is not None else NotFound()


@bp.route(
    "/setlists/{setlist_id}/recordings/{recording_id}/audio", methods=["HEAD", "GET"]
)
def get_setlist_recording_audio(
    setlist_id: str, recording_id: str
) -> Forbidden | NotFound | Download | PartialDownload | Found:
    """Retrieve the audio attached to the setlist recording

    This method supports range requests.

    For large responses, this method returns a 302 Found temporary redirect.
    """
    if not session_role(bp.current_request, "viewer"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "SELECT object_type, object_id "
            "FROM setlist_recordings "
            "WHERE id = :recording_id AND setlist_id = :setlist_id",
            {"recording_id": recording_id, "setlist_id": setlist_id},
            output=_Object,
        )
        media_obj = curs.fetchone()
        if media_obj is None:
            return NotFound()

    return storage.get_download(
        media_obj.object_id,
        media_obj.object_type,
        bp.current_request.method == "HEAD",
        bp.current_request.headers.get("Range"),
    )


@bp.route("/setlists/{setlist_id}/recordings/{recording_id}", methods=["PUT"])
def update_setlist_recording(
    setlist_id: str, recording_id: str, request_body: UpdateSetlistRecording
) -> Forbidden | NotFound | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    if not request_body.any_replacements:
        return NoContent()

    with db.connect() as conn:
        result = conn.execute(
            f"UPDATE setlist_recordings SET {request_body.replacement_sql} "
            f"WHERE id = :recording_id AND setlist_id = :setlist_id",
            {"recording_id": recording_id, "setlist_id": setlist_id}
            | request_body.replacement_params,
        )
        return NoContent() if result else NotFound()


@bp.route("/setlists/{setlist_id}/recordings/{recording_id}", methods=["DELETE"])
def delete_setlist_recording(
    setlist_id: str, recording_id: str
) -> Forbidden | NotFound | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        result = conn.execute(
            "DELETE FROM setlist_recordings "
            "WHERE id = :recording_id AND setlist_id = :setlist_id",
            {"recording_id": recording_id, "setlist_id": setlist_id},
        )
        return NoContent() if result else NotFound()


@bp.route("/setlists/{setlist_id}/recordings/{recording_id}/marks", methods=["GET"])
def list_setlist_recording_marks(
    setlist_id: str, recording_id: str
) -> Forbidden | SetlistRecordingMarkList:
    if not session_role(bp.current_request, "viewer"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "SELECT"
            "  setlist_recording_marks.id, recording_id, offset_sec,"
            "  setlist_position_id, song_version_id, cue_title, songs.id AS song_id,"
            "  :setlist_id AS setlist_id "
            "FROM setlist_recording_marks "
            "LEFT JOIN song_versions"
            "  ON setlist_recording_marks.song_version_id = song_versions.id "
            "LEFT JOIN songs ON song_versions.song_id = songs.id "
            "WHERE recording_id = :recording_id "
            "ORDER BY offset_sec",
            {"setlist_id": setlist_id, "recording_id": recording_id},
            output=SetlistRecordingMark,
        )
        return SetlistRecordingMarkList(marks=curs.fetchall())


@bp.route("/setlists/{setlist_id}/recordings/{recording_id}/marks", methods=["POST"])
def new_setlist_recording_mark(
    setlist_id: str, recording_id: str, request_body: NewSetlistRecordingMark
) -> Forbidden | SetlistRecordingMark:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "INSERT INTO setlist_recording_marks ("
            "    recording_id, offset_sec, setlist_position_id, song_version_id,"
            "    cue_title"
            ") VALUES ("
            "    :recording_id, :offset_sec, :setlist_position_id, :song_version_id,"
            "    :cue_title"
            ") "
            "RETURNING id, recording_id, offset_sec, setlist_position_id,"
            "    song_version_id, NULL AS song_id, cue_title,"
            "    :setlist_id AS setlist_id",
            request_body.model_dump()
            | {"recording_id": recording_id, "setlist_id": setlist_id},
            output=SetlistRecordingMark,
        )
        setlist_recording_mark = curs.fetchone()
        assert setlist_recording_mark is not None

    return setlist_recording_mark


@bp.route(
    "/setlists/{setlist_id}/recordings/{recording_id}/marks/{mark_id}", methods=["GET"]
)
def get_setlist_recording_mark(
    setlist_id: str, recording_id: str, mark_id: str
) -> Forbidden | NotFound | SetlistRecordingMark:
    if not session_role(bp.current_request, "viewer"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "SELECT"
            "  setlist_recording_marks.id, recording_id, offset_sec,"
            "  setlist_position_id, song_version_id, cue_title, songs.id AS song_id,"
            "  :setlist_id AS setlist_id "
            "FROM setlist_recording_marks "
            "LEFT JOIN song_versions"
            "  ON setlist_recording_marks.song_version_id = song_versions.id "
            "LEFT JOIN songs ON song_versions.song_id = songs.id "
            "WHERE id = :mark_id AND recording_id = :recording_id",
            {
                "mark_id": mark_id,
                "recording_id": recording_id,
                "setlist_id": setlist_id,
            },
            output=SetlistRecordingMark,
        )
        setlist_recording_mark = curs.fetchone()
        return (
            setlist_recording_mark if setlist_recording_mark is not None else NotFound()
        )


@bp.route(
    "/setlists/{setlist_id}/recordings/{recording_id}/marks/{mark_id}", methods=["PUT"]
)
def update_setlist_recording_mark(
    setlist_id: str,
    recording_id: str,
    mark_id: str,
    request_body: UpdateSetlistRecordingMark,
) -> Forbidden | NotFound | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    if not request_body.any_replacements:
        return NoContent()

    with db.connect() as conn:
        result = conn.execute(
            f"UPDATE setlist_recording_marks SET {request_body.replacement_sql} "
            f"WHERE id = :mark_id AND recording_id = :recording_id",
            {"mark_id": mark_id, "recording_id": recording_id}
            | request_body.replacement_params,
        )
        return NoContent() if result else NotFound()


@bp.route(
    "/setlists/{setlist_id}/recordings/{recording_id}/marks/{mark_id}",
    methods=["DELETE"],
)
def delete_setlist_recording_mark(
    setlist_id: str, recording_id: str, mark_id: str
) -> Forbidden | NotFound | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        result = conn.execute(
            "DELETE FROM setlist_recording_marks "
            "WHERE id = :mark_id AND recording_id = :recording_id",
            {"mark_id": mark_id, "recording_id": recording_id},
        )
        return NoContent() if result else NotFound()


@bp.route("/setlistTemplates", methods=["GET"])
def list_setlist_templates() -> Forbidden | SetlistTemplateList:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "SELECT id, title, tags, created_on, creator_id FROM setlist_templates "
            "ORDER BY title",
            output=SetlistTemplate,
        )
        return SetlistTemplateList(templates=curs.fetchall())


@bp.route("/setlistTemplates", methods=["POST"])
def new_setlist_template(
    request_body: NewSetlistTemplate,
) -> Forbidden | SetlistTemplate:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "INSERT INTO setlist_templates (title, tags, creator_id) "
            "VALUES (:title, :tags, :creator_id) "
            "RETURNING id, title, tags, created_on, creator_id",
            request_body.model_dump()
            | {"creator_id": session_user(bp.current_request).id},
            output=SetlistTemplate,
        )
        template = curs.fetchone()
        assert template is not None

    return template


@bp.route("/setlistTemplates/{template_id}", methods=["GET"])
def get_setlist_template(template_id: str) -> Forbidden | NotFound | SetlistTemplate:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "SELECT id, title, tags, created_on, creator_id "
            "FROM setlist_templates WHERE id = :template_id",
            {"template_id": template_id},
            output=SetlistTemplate,
        )
        template = curs.fetchone()
        return template if template is not None else NotFound()


@bp.route("/setlistTemplates/{template_id}", methods=["PUT"])
def update_setlist_template(
    template_id: str, request_body: UpdateSetlistTemplate
) -> Forbidden | NotFound | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    if not request_body.any_replacements:
        return NoContent()

    with db.connect() as conn:
        result = conn.execute(
            f"UPDATE setlist_templates SET {request_body.replacement_sql} "
            f"WHERE id = :id",
            {"id": template_id} | request_body.replacement_params,
        )
        return NoContent() if result else NotFound()


@bp.route("/setlistTemplates/{template_id}", methods=["DELETE"])
def delete_setlist_template(template_id: str) -> Forbidden | NotFound | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        result = conn.execute(
            "DELETE FROM setlist_templates WHERE id = :id", {"id": template_id}
        )
        return NoContent() if result else NotFound()


@bp.route("/setlistTemplates/{template_id}/pos", methods=["GET"])
def list_setlist_template_positions(
    template_id: str,
) -> Forbidden | SetlistTemplatePositionList:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "SELECT id, template_id, index, label, is_music, presenter "
            "FROM setlist_template_positions WHERE template_id = :template_id "
            "ORDER BY index",
            {"template_id": template_id},
            output=SetlistTemplatePosition,
        )
        return SetlistTemplatePositionList(positions=curs.fetchall())


@bp.route("/setlistTemplates/{template_id}/pos", methods=["POST"])
def new_setlist_template_position(
    template_id: str, request_body: NewSetlistTemplatePosition
) -> Forbidden | SetlistTemplatePosition:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "INSERT INTO setlist_template_positions ("
            "  template_id, index, label, is_music, presenter"
            ") VALUES ("
            "  :template_id, :index, :label, :is_music, :presenter"
            ") "
            "RETURNING id, template_id, index, label, is_music, presenter",
            request_body.model_dump() | {"template_id": template_id},
            output=SetlistTemplatePosition,
        )
        template_position = curs.fetchone()
        assert template_position is not None

    return template_position


@bp.route("/setlistTemplates/{template_id}/pos/{position_id}", methods=["GET"])
def get_setlist_template_position(
    template_id: str, position_id: str
) -> Forbidden | NotFound | SetlistTemplatePosition:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        curs = conn.execute(
            "SELECT id, template_id, index, label, is_music, presenter "
            "FROM setlist_template_positions "
            "WHERE id = :position_id AND template_id = :template_id",
            {"position_id": position_id, "template_id": template_id},
            output=SetlistTemplatePosition,
        )
        template_position = curs.fetchone()
        return template_position if template_position is not None else NotFound()


@bp.route("/setlistTemplates/{template_id}/pos/{position_id}", methods=["PUT"])
def update_setlist_template_position(
    template_id: str, position_id: str, request_body: UpdateSetlistTemplatePosition
) -> Forbidden | NotFound | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    if not request_body.any_replacements:
        return NoContent()

    with db.connect() as conn:
        result = conn.execute(
            f"UPDATE setlist_template_positions SET {request_body.replacement_sql} "
            f"WHERE id = :position_id AND template_id = :template_id",
            {"position_id": position_id, "template_id": template_id}
            | request_body.replacement_params,
        )
        return NoContent() if result else NotFound()


@bp.route("/setlistTemplates/{template_id}/pos/{position_id}", methods=["DELETE"])
def delete_setlist_template_position(
    template_id: str, position_id: str
) -> Forbidden | NotFound | NoContent:
    if not session_role(bp.current_request, "leader"):
        return Forbidden()

    with db.connect() as conn:
        result = conn.execute(
            "DELETE FROM setlist_template_positions "
            "WHERE id = :position_id AND template_id = :template_id",
            {"position_id": position_id, "template_id": template_id},
        )
        return NoContent() if result else NotFound()
