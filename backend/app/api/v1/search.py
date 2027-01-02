"""The same search in many recordings. The browser asks for one recording after the other."""

from fastapi import APIRouter, HTTPException, Response
from pydantic_core import to_json
from sqlalchemy import func, select

from app.api.deps import CurrentUser, Db, Storage, ready_measurement
from app.api.schemas import (
    DisplayIn,
    HitQuery,
    MatchQuery,
    SavedSearchFull,
    SavedSearchOut,
    SignalLinkIn,
    SignalLinkOut,
)
from app.api.v1.signals import _conditions, _json, _not_ready, _signals
from app.domain.models import SavedSearch, SignalLink, User, utcnow
from app.query import hits
from app.services import conversion, databases, event_search, learned, matching
from app.services.workspaces import Access

router = APIRouter(tags=["search"])

MOST_LINKS = 2000  # per user
MOST_SEARCHES = 100
MOST_BYTES = 10_000_000  # of one saved search with its results


@router.post("/measurements/{measurement_id}/match")
def match_signals(
    measurement_id: str, body: MatchQuery, s: Db, user: CurrentUser, storage: Storage
) -> Response:
    """The signals of another recording in this one: found, a question for the user, or none."""
    m = ready_measurement(s, measurement_id, user)
    if Access(s, user).can_edit(m.workspace_id):
        databases.attach_known(s, m, storage)  # as when it is opened
        s.commit()
    if m.frame_count is not None and not m.groups:
        raise HTTPException(409, "No DBC file is attached to this recording.")
    names = {x.name for x in body.signals}
    shared = learned.links(s, Access(s, user).memory(m), names)
    found = matching.match(s, m.id, user.id, body.signals, shared)
    if found is None:
        return _json({"status": "pending"}, 202)
    return _json({"status": "ready", "signals": found})


@router.post("/measurements/{measurement_id}/hits")
def find_hits(
    measurement_id: str, body: HitQuery, s: Db, user: CurrentUser, storage: Storage
) -> Response:
    """The first events of a recording, and what the signals do in them."""
    m = ready_measurement(s, measurement_id, user)
    conditions = _conditions(s, measurement_id, body)
    signals = {x.id: x for x in _signals(s, measurement_id, body.values)}
    conversion.request(s, list(signals.values()))
    found = event_search.search(
        s,
        measurement_id,
        storage,
        conditions,
        body.match == "all",
        body.min_duration_ns,
    )
    # A signal that is only shown can be missing. The search goes on without it.
    problems = {i: event_search.problem_of(signals[i]) for i in body.values}
    waiting = [i for i in body.values if not problems[i] and _not_ready(signals[i])]
    if found is None or waiting:
        return _json({"status": "pending"}, 202)

    folder = storage.processed_dir(measurement_id)
    lengths = found.ends - found.starts
    listed = slice(body.most)
    values = []
    for i in dict.fromkeys(body.values):
        x = signals[i]
        if problems[i]:
            values.append({"id": i, "problem": problems[i]})
            continue
        v = hits.measure(folder / x.file, x.column, found.starts[listed], found.stops[listed])
        values.append(
            {
                "id": i, "value_table": x.value_table,
                "min": v.low, "max": v.high, "mean": v.mean,
                "at": v.at, "lows": v.lows, "highs": v.highs,
            }
        )  # fmt: skip
    return _json(
        {
            "status": "ready",
            "duration_ns": m.duration_ns,
            "longest_ns": int(lengths.max()) if len(lengths) else 0,
            **found.listed(body.most),
            "values": values,
        }
    )


def _link(x: SignalLink) -> SignalLinkOut:
    return SignalLinkOut(
        id=x.id, name=x.name, group=x.group_name, states=x.states,
        other_name=x.other_name, other_group=x.other_group,
        source=x.source, other_source=x.other_source,
    )  # fmt: skip


@router.get("/signal-links")
def list_links(s: Db, user: CurrentUser) -> list[SignalLinkOut]:
    rows = s.scalars(
        select(SignalLink)
        .where(SignalLink.owner == user.id)
        .order_by(func.lower(SignalLink.name), SignalLink.updated_at.desc())
    )
    return [_link(x) for x in rows]


@router.put("/signal-links")
def save_link(body: SignalLinkIn, s: Db, user: CurrentUser) -> SignalLinkOut:
    """Remember two names of a signal. Texts that were not asked for this time are kept."""
    mine = SignalLink.owner == user.id
    row = s.scalar(
        select(SignalLink).where(
            mine,
            SignalLink.name == body.name,
            SignalLink.group_name == body.group,
            SignalLink.other_name == body.other_name,
            SignalLink.other_group == body.other_group,
        )
    )
    if row is None:
        if s.scalar(select(func.count()).select_from(SignalLink).where(mine)) >= MOST_LINKS:
            raise HTTPException(409, f"You can save {MOST_LINKS} names. Delete some first.")
        row = SignalLink(
            owner=user.id, name=body.name, group_name=body.group, states={},
            other_name=body.other_name, other_group=body.other_group,
        )  # fmt: skip
        s.add(row)
    row.states, row.updated_at = {**row.states, **body.states}, utcnow()
    row.source, row.other_source = body.source, body.other_source
    if body.measurement_id:
        m = ready_measurement(s, body.measurement_id, user)
        if Access(s, user).can_edit(m.workspace_id):
            learned.learn_link(s, m.workspace_id, user.id, m.id, body)
    s.commit()
    return _link(row)


@router.delete("/signal-links/{link_id}", status_code=204)
def delete_link(link_id: str, s: Db, user: CurrentUser) -> None:
    row = s.get(SignalLink, link_id)
    if row is None or row.owner != user.id:
        raise HTTPException(404, "This name does not exist.")
    s.delete(row)
    s.commit()


def _own_search(s: Db, search_id: str, user: User) -> SavedSearch:
    row = s.get(SavedSearch, search_id)
    if row is None or row.owner_id != user.id:
        raise HTTPException(404, "This search does not exist.")
    return row


@router.get("/searches")
def list_searches(s: Db, user: CurrentUser) -> list[SavedSearchOut]:
    """Without the content, which can be large."""
    rows = s.execute(
        select(SavedSearch.id, SavedSearch.name, SavedSearch.updated_at)
        .where(SavedSearch.owner_id == user.id)
        .order_by(func.lower(SavedSearch.name))
    )
    return [SavedSearchOut(id=i, name=name, updated_at=at) for i, name, at in rows]


@router.get("/searches/{search_id}")
def get_search(search_id: str, s: Db, user: CurrentUser) -> SavedSearchFull:
    return SavedSearchFull.model_validate(_own_search(s, search_id, user), from_attributes=True)


@router.put("/searches")
def save_search(body: DisplayIn, s: Db, user: CurrentUser) -> SavedSearchOut:
    """Create a search, or replace the one with this name."""
    if len(to_json(body.content)) > MOST_BYTES:
        raise HTTPException(
            413, "There are too many results to save them. List fewer hits of each recording."
        )
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Enter a name.")
    mine = SavedSearch.owner_id == user.id
    row = s.scalar(select(SavedSearch).where(mine, SavedSearch.name == name))
    if row is None:
        if s.scalar(select(func.count()).select_from(SavedSearch).where(mine)) >= MOST_SEARCHES:
            raise HTTPException(409, f"You can save {MOST_SEARCHES} searches. Delete one first.")
        row = SavedSearch(owner_id=user.id, name=name)
        s.add(row)
    row.content, row.updated_at = body.content, utcnow()
    s.commit()
    return SavedSearchOut.model_validate(row, from_attributes=True)


@router.delete("/searches/{search_id}", status_code=204)
def delete_search(search_id: str, s: Db, user: CurrentUser) -> None:
    s.delete(_own_search(s, search_id, user))
    s.commit()
