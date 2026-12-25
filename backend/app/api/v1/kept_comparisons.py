"""HTTP side of the comparisons that people work on. The rules are in
app/services/kept_comparisons.py. The differences themselves are in comparisons.py."""

from fastapi import APIRouter, HTTPException

from app.api.deps import CurrentUser, Db, Listed, OpenWorkspace
from app.api.schemas import DatabasesCompared, KeptComparisonOut
from app.api.v1.reviews import both_files, files_of
from app.domain.models import KeptComparison, User
from app.services import kept_comparisons, live
from app.services.workspaces import Access, Role

router = APIRouter(prefix="/comparisons", tags=["databases"])


def _out(s: Db, access: Access, rows: list[KeptComparison]) -> list[KeptComparisonOut]:
    counts, together = kept_comparisons.counts(s, rows), live.names(s)
    return [
        KeptComparisonOut(
            id=x.id,
            before=x.before_id,
            after=x.after_id,
            before_cluster=x.before_cluster,
            after_cluster=x.after_cluster,
            before_name=x.before.filename,
            after_name=x.after.filename,
            joined=x.joined,
            apart=x.apart,
            reviewed=reviewed,
            comments=comments,
            updated_by=x.updated_by.display_name,
            updated_at=x.updated_at,
            live=together.get(x.id, []),
            can_delete=access.can_edit(x.before.workspace_id),
        )
        for x, (reviewed, comments) in zip(rows, counts, strict=True)
    ]


def find_kept(s: Db, comparison_id: str, user: User, needs: Role = Role.VIEW) -> KeptComparison:
    x = s.get(KeptComparison, comparison_id)
    if x is None:
        raise HTTPException(404, "This comparison does not exist any more.")
    both_files(kept_comparisons.files_of(x), s, user, needs)
    return x


@router.get("")
def list_kept(w: OpenWorkspace, s: Db, access: Listed) -> list[KeptComparisonOut]:
    """Those whose second file, which can be in another workspace, the user can open too"""
    rows = kept_comparisons.of(s, w.id)
    return _out(s, access, [x for x in rows if access.role(x.after.workspace_id)])


@router.post("")
def keep(body: DatabasesCompared, s: Db, user: CurrentUser) -> KeptComparisonOut:
    """So that others find it, and can work on it at the same time. Everyone who can see both files
    can do this, but only who can edit changes the pairs of one that is already there."""
    files = files_of(body)
    workspace = both_files(files, s, user)
    access = Access(s, user)
    pairs = {"joined": body.joined, "apart": body.apart}
    known = kept_comparisons.find(s, files)
    if known and not access.can_edit(workspace):
        x = known
    else:
        x = kept_comparisons.keep(s, user, files, **pairs)
    s.commit()
    return _out(s, access, [x])[0]


@router.get("/{comparison_id}")
def show_kept(comparison_id: str, s: Db, user: CurrentUser) -> KeptComparisonOut:
    return _out(s, Access(s, user), [find_kept(s, comparison_id, user)])[0]


@router.delete("/{comparison_id}", status_code=204)
def delete_kept(comparison_id: str, s: Db, user: CurrentUser) -> None:
    x = find_kept(s, comparison_id, user, Role.EDIT)
    kept_comparisons.remove(s, x, user, Access(s, user).role(x.before.workspace_id))
    s.commit()
