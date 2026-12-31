"""How the knowledge of a workspace and the answers of its assistant belong together.

Entries and answers do not point to each other. They are connected when they are about the same
thing: a cause, a signal, a trouble code, a requirement or a repair. These are the points of the
graph, and each line between two of them says which entries and answers are behind it, and whether
people have confirmed it. See extraction.py for how the facts are found.

What somebody may see is checked at each question, and never taken from the facts: entries and
answers of the workspace that are still there, and what other teams have published. Of those only
what their texts say, because their recordings stay in their workspace.
"""

import math
from collections import defaultdict
from collections.abc import Collection, Iterable

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, aliased, defer, joinedload

from app.domain.models import (
    Analysis,
    AnalysisState,
    Extraction,
    Fact,
    KeptAnalysis,
    Knowledge,
    KnowledgeState,
    Measurement,
    Status,
    User,
)
from app.knowledge import attempts, conflicts, entries, hub
from app.knowledge.contract import PREFIX
from app.knowledge.extraction import Thing, Trust, key_of
from app.processing import passages
from app.services import kept_analyses

MOST_THINGS = 60  # in the list to choose from
MOST_SOURCES = 400  # of one thing. What people have confirmed comes first
MOST_LINKS = 8  # of each kind
MOST_SHOWN = 30  # sources
MOST_RELATED = 6
WEAK = 0.3  # compared with the best of them, less than this is left out
MOST_PUBLISHED = 5000
MOST_TOLD = 4  # lines for the assistant
ALIKE = 0.5  # how much two causes with other words have in common, from 0 to 1
ORDER = [Trust.RULED_OUT, Trust.PROPOSED, Trust.WRITTEN, Trust.CONFIRMED]
WORTH = {Trust.RULED_OUT: 0.5, Trust.PROPOSED: 1, Trust.WRITTEN: 2, Trust.CONFIRMED: 3}
# What a line says, read from the first one to the second one. How certain that is, says its trust.
CAUSE = Thing.CAUSE
RELATIONS = {
    (CAUSE, Thing.SYMPTOM): "causes", (Thing.SYMPTOM, CAUSE): "is caused by",
    (CAUSE, Thing.SIGNAL): "is seen in", (Thing.SIGNAL, CAUSE): "shows",
    (CAUSE, Thing.CODE): "is seen in", (Thing.CODE, CAUSE): "shows",
    (CAUSE, Thing.FIX): "is solved by", (Thing.FIX, CAUSE): "solves",
    (CAUSE, Thing.METHOD): "is shown by", (Thing.METHOD, CAUSE): "shows",
    (CAUSE, Thing.VERSION): "was in", (Thing.VERSION, CAUSE): "has had",
    (CAUSE, Thing.TICKET): "is reported in", (Thing.TICKET, CAUSE): "reports",
    (CAUSE, Thing.REQUIREMENT): "is about", (Thing.REQUIREMENT, CAUSE): "is about",
    (CAUSE, Thing.DOMAIN): "belongs to", (CAUSE, Thing.TAG): "belongs to",
}  # fmt: skip
TOGETHER = "is together with"
# What says that two problems are alike. Many entries have the same tag or domain.
TELLING = (Thing.CAUSE, Thing.SIGNAL, Thing.CODE, Thing.REQUIREMENT, Thing.TICKET, Thing.NAME)
_BEST = case({x: n for n, x in enumerate(ORDER)}, value=Fact.trust, else_=0)


class View:
    """What one person can see in one workspace"""

    def __init__(
        self, s: Session, user: User | None, space: str, shared: dict[str, hub.Item] | None = None
    ):
        """`shared`: what other teams have published, if it is already known"""
        self.s, self.space = s, space
        if shared is None:
            shared = hub.external(s, user, space)
        self.shared = dict(list(shared.items())[:MOST_PUBLISHED])

    def seen(self, fact: type[Fact] = Fact, sessions: bool = True):
        """The filter for facts. `sessions`: also of answers, which nobody has to have checked"""
        here = [
            select(Knowledge.id).where(
                Knowledge.workspace_id == self.space,
                Knowledge.state == KnowledgeState.READY,
                Knowledge.outdated.is_(False),
            )
        ]
        if sessions:
            here += [
                select(Analysis.id)
                .join(Measurement, Measurement.id == Analysis.measurement_id)
                .where(
                    Measurement.workspace_id == self.space,
                    Measurement.status == Status.READY,
                    Analysis.state == AnalysisState.DONE,
                    Analysis.test_id.is_(None),
                ),
                select(KeptAnalysis.id).where(
                    KeptAnalysis.workspace_id == self.space, KeptAnalysis.outdated.is_(False)
                ),
            ]
        given = [fact.source.in_(x) for x in here]
        if self.shared:
            given.append(and_(fact.source.in_(list(self.shared)), fact.in_text))
        return or_(*given)

    # ------------------------------------------------------------ to choose from

    def things(self, text: str = "", kind: str | None = None) -> list[dict]:
        """Those with these words, which are in the most entries and answers"""
        where = [self.seen(), Fact.kind != Thing.NAME]
        if kind:
            where.append(Fact.kind == kind)
        for word in text.casefold().split()[:10]:
            also = passages.words_of(word)
            where.append(
                or_(
                    func.lower(Fact.name).contains(word, autoescape=True),
                    *(Fact.key.contains(x, autoescape=True) for x in (word, *also)),
                )
            )
        count = func.count(func.distinct(Fact.source))
        rows = self.s.execute(
            select(Fact.kind, Fact.key, func.min(Fact.name), count, func.max(_BEST))
            .where(*where)
            .group_by(Fact.kind, Fact.key)
            .order_by(func.max(_BEST).desc(), count.desc(), Fact.key)
            .limit(MOST_THINGS)
        )
        return [
            {"kind": k, "key": key, "name": name, "count": n, "trust": ORDER[best]}
            for k, key, name, n, best in rows
        ]

    def counts(self) -> dict[str, int]:
        """How many entries and answers were read"""
        n = func.count()
        read = dict(
            self.s.execute(
                select(Extraction.origin, n)
                .where(Extraction.workspace_id == self.space)
                .group_by(Extraction.origin)
            ).all()
        )
        return {"entries": read.get("entry", 0), "sessions": read.get("session", 0)}

    # ------------------------------------------------------------ one of them

    def _of(self, kind: str, key: str, sessions: bool = True) -> list[Fact]:
        kinds = [kind]
        if kind in (Thing.SIGNAL, Thing.REQUIREMENT):
            kinds.append(Thing.NAME)
        return list(
            self.s.scalars(
                select(Fact)
                .where(Fact.kind.in_(kinds), Fact.key == key, self.seen(sessions=sessions))
                .order_by(_BEST.desc(), Fact.source, Fact.number)
                .limit(MOST_SOURCES)
            )
        )

    def thing(self, kind: str, key: str) -> dict | None:
        """With what it is connected, and which entries and answers say so"""
        mine = self._of(kind, key)
        if not mine:
            return None
        of: dict[str, list[Fact]] = defaultdict(list)
        for x in mine:
            of[x.source].append(x)
        others = self.s.scalars(select(Fact).where(Fact.source.in_(of), self.seen()))
        found: dict[tuple[str, str], dict[str, Trust]] = defaultdict(dict)
        names: dict[tuple[str, str], str] = {}
        for y in others:
            for x in of[y.source]:
                if (y.kind, y.key) == (x.kind, x.key) or not _together(x, y):
                    continue
                trust, thing = _trust(x, y), (y.kind, y.key)
                names.setdefault(thing, y.name)
                before = found[thing].get(y.source)
                if before is None or ORDER.index(trust) > ORDER.index(before):
                    found[thing][y.source] = trust
        self._name_them(found, names, (kind, key))
        everywhere = self._spread(found)
        total = max(sum(self.counts().values()), 1)
        links: dict[str, list[dict]] = defaultdict(list)
        for (k, other), sources in found.items():
            rare = math.log(1 + total / everywhere.get((k, other), 1))
            links[k].append(
                {
                    "kind": k, "key": other, "name": names[k, other], "count": len(sources),
                    "trust": (best_trust := max(sources.values(), key=ORDER.index)),
                    "relation": relation(kind, k, best_trust),
                    "weight": round(rare * sum(WORTH[t] for t in sources.values()), 3),
                }
            )  # fmt: skip
        best = {k: sorted(x, key=lambda y: (-y["weight"], y["key"])) for k, x in links.items()}
        trusts = {i: max((x.trust for x in xs), key=ORDER.index) for i, xs in of.items()}
        sources = self.sources(trusts)
        doubts = conflicts.listed(self.s, self.space, self.shared, list(trusts))
        against = {y["id"] for x in doubts if x["note"] is None for y in x["sides"]}
        for x in sources:
            x["contradicted"] = x["id"] in against
        return {
            "kind": kind, "key": key,
            "name": next((x.name for x in mine if x.kind == kind), mine[0].name),
            "links": [x for k in Thing for x in best.get(k, ())[:MOST_LINKS]],
            "sources": sources[:MOST_SHOWN], "total": len(sources),
            "similar": self._similar(key) if kind == Thing.CAUSE else [],
        }  # fmt: skip

    def _name_them(self, found: dict, names: dict, centre: tuple[str, str]) -> None:
        """A word of a text is a signal or a requirement when another source says so."""
        words = [key for kind, key in found if kind == Thing.NAME]
        real = {}
        if words:
            rows = self.s.execute(
                select(Fact.key, func.min(Fact.kind), func.min(Fact.name))
                .where(
                    Fact.kind.in_((Thing.SIGNAL, Thing.REQUIREMENT)),
                    Fact.key.in_(words),
                    self.seen(),
                )
                .group_by(Fact.key)
            )
            real = {key: (kind, name) for key, kind, name in rows}
        for key in words:
            sources, _ = found.pop((Thing.NAME, key)), names.pop((Thing.NAME, key), None)
            if key in real and (thing := (real[key][0], key)) != centre:
                names.setdefault(thing, real[key][1])
                for i, trust in sources.items():
                    found[thing].setdefault(i, trust)

    def _spread(self, things: Collection[tuple[str, str]]) -> dict[tuple[str, str], int]:
        """In how many sources each of them is. One that is everywhere says little."""
        keys = {key for _, key in things}
        if not keys:
            return {}
        rows = self.s.execute(
            select(Fact.kind, Fact.key, func.count(func.distinct(Fact.source)))
            .where(Fact.key.in_(keys), self.seen())
            .group_by(Fact.kind, Fact.key)
        )
        return {(kind, key): n for kind, key, n in rows}

    def _similar(self, key: str) -> list[dict]:
        """Causes that say nearly the same in other words. They stay apart, because only a person
        knows whether it is the same one."""
        words = set(key.split())
        if not words:
            return []
        rows = self.s.execute(
            select(Fact.key, func.min(Fact.name), func.count(func.distinct(Fact.source)))
            .where(
                Fact.kind == Thing.CAUSE,
                Fact.key != key,
                or_(*(Fact.key.contains(x, autoescape=True) for x in sorted(words)[:20])),
                self.seen(),
            )
            .group_by(Fact.key)
        )
        found = []
        for other, name, n in rows:
            theirs = set(other.split())
            same = len(words & theirs) / math.sqrt(len(words) * len(theirs))
            if same >= ALIKE:
                found.append((same, {"kind": Thing.CAUSE, "key": other, "name": name, "count": n}))
        return [x for _, x in sorted(found, key=lambda x: (-x[0], x[1]["key"]))[:MOST_RELATED]]

    # ------------------------------------------------------------ entries and answers

    def sources(self, trusts: dict[str, str]) -> list[dict]:
        """What people read about them, those that they have confirmed first and then the newest"""
        s, ids, found = self.s, list(trusts), []
        for x in s.scalars(select(Knowledge).where(Knowledge.id.in_(ids))):
            local = x.workspace_id == self.space
            if local or x.id in self.shared:
                found.append(
                    {"id": x.id, "origin": "entry", "kind": x.kind, "title": x.title,
                     "local": local, "at": x.updated_at, "measurement_id": None}
                )  # fmt: skip
        live = select(Analysis).where(Analysis.id.in_(ids)).options(*_light(Analysis))
        for x in s.scalars(live):
            found.append({"id": x.id, "origin": "session", "kind": None,
                          "title": kept_analyses.asked(x), "local": True, "at": x.created_at,
                          "measurement_id": x.measurement_id})  # fmt: skip
        kept = select(KeptAnalysis).where(KeptAnalysis.id.in_(ids)).options(*_light(KeptAnalysis))
        for x in s.scalars(kept):
            found.append({"id": x.id, "origin": "archive", "kind": None,
                          "title": kept_analyses.asked(x), "local": True, "at": x.created_at,
                          "measurement_id": None})  # fmt: skip
        found = [x | {"trust": trusts[x["id"]]} for x in found]
        return sorted(found, key=lambda x: (-ORDER.index(x["trust"]), -x["at"].timestamp()))

    def related(self, source: str) -> list[dict]:
        """Entries and answers about the same things. Rare ones count more: a trouble code that only
        two have says more than the speed, which is in all of them."""
        seen = self.s.scalars(
            select(Fact).where(Fact.source == source, Fact.kind.in_(TELLING), self.seen())
        )
        mine = {(_same(x.kind), x.key): x.name for x in seen}
        if not mine:
            return []
        keys = {key for _, key in mine}
        rows = self.s.scalars(
            select(Fact).where(
                Fact.key.in_(keys), Fact.kind.in_(TELLING), Fact.source != source, self.seen()
            )
        )
        via: dict[str, dict[tuple[str, str], Fact]] = defaultdict(dict)
        spread: dict[tuple[str, str], set[str]] = defaultdict(set)
        real: set[str] = set()
        for y in rows:
            if (thing := (_same(y.kind), y.key)) in mine:
                via[y.source][thing] = y
                spread[thing].add(y.source)
                if y.kind != Thing.NAME:
                    real.add(y.key)
        kinds = dict(
            self.s.execute(
                select(Fact.key, func.min(Fact.kind))
                .where(Fact.key.in_(keys), Fact.kind != Thing.NAME, self.seen())
                .group_by(Fact.key)
            ).all()
        )
        total = max(sum(self.counts().values()), 2)
        points = {
            i: sum(
                math.log(1 + total / (1 + len(spread[t]))) * (2 if t[0] == Thing.CAUSE else 1)
                for t in things
                if t[1] in kinds
            )
            for i, things in via.items()
        }
        # One signal in common says little beside another one with the same cause.
        least = WEAK * max(points.values(), default=0)
        best = sorted((i for i, n in points.items() if n > least), key=lambda i: (-points[i], i))
        found = {x["id"]: x for x in self.sources(dict.fromkeys(best[:MOST_RELATED], "written"))}
        return [
            {
                **{k: y for k, y in found[i].items() if k != "trust"},
                "via": [
                    {"kind": kinds[key], "key": key, "name": mine[kind, key]}
                    for kind, key in sorted(via[i], key=lambda t: (len(spread[t]), t))
                    if key in kinds
                ][:4],
            }
            for i in best[:MOST_RELATED]
            if i in found
        ]

    # ------------------------------------------------------------ for the assistant

    def told(self, text: str, tags: Collection[str], without: str | None) -> list[str]:
        """What solved cases say about the signals, trouble codes and requirements in this text.
        Only what people have confirmed, never what the assistant has once proposed. `without`: the
        recording whose cases it may not know, in a test."""
        words = {key_of(Thing.NAME, x.strip(".,;:!?()[]“”\"'")) for x in text.split()}
        words = {x for x in words if len(x) > 2}
        if not words:
            return []
        kinds = (Thing.SIGNAL, Thing.CODE, Thing.REQUIREMENT)
        sign, cause = aliased(Fact), aliased(Fact)
        rows = self.s.execute(
            select(sign.name, cause.name, Knowledge)
            .join(cause, cause.source == sign.source)
            .join(Knowledge, Knowledge.id == sign.source)
            .where(
                sign.kind.in_(kinds),
                sign.key.in_(words),
                or_(sign.cause.is_(None), sign.cause == cause.key),
                cause.kind == Thing.CAUSE,
                cause.trust == Trust.CONFIRMED,
                self.seen(sign, sessions=False),
                self.seen(cause, sessions=False),
            )
            .order_by(sign.key, Knowledge.updated_at.desc())
        )
        found: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
        for name, why, x in rows:
            own = without and (x.details.get("recording") or {}).get("id") == without
            if own or not (entries.fits(x.tags, tags) or not x.tags):
                continue
            of = "" if x.workspace_id == self.space else f" ({PREFIX}{x.id})"
            found[name, why].append((x.id, f"“{x.title}”{of}"))
        best = sorted(found.items(), key=lambda x: -len({i for i, _ in x[1]}))[:MOST_TOLD]
        named = {i for _, cases in best for i, _ in cases}
        more = self._further({(i, why) for (_, why), cases in best for i, _ in cases})
        back = attempts.came_back(self.s, named)
        lines = []
        for (name, why), cases in best:
            line = f"- {name} shows “{why}”"
            if any(i in back for i, _ in cases):
                line += ", the problem came back after its fix"
            for kind, word in ((Thing.FIX, "solved by"), (Thing.VERSION, "it was in")):
                if said := list(
                    dict.fromkeys(
                        y
                        for i, _ in cases
                        for y in more[i, why, kind]
                        if kind != Thing.FIX or i not in back
                    )
                ):
                    line += f", {word} {', '.join(f'“{y}”' for y in said[:2])}"
            titles = list(dict.fromkeys(title for _, title in cases))[:3]
            lines.append(f"{line}, in {', '.join(titles)}")
        return lines

    def _further(self, causes: Collection[tuple[str, str]]) -> dict[tuple, list[str]]:
        """One step further: what has solved these causes of these cases, and in which software
        they were"""
        found: dict[tuple, list[str]] = defaultdict(list)
        if not causes:
            return found
        rows = self.s.scalars(
            select(Fact)
            .where(
                Fact.source.in_({i for i, _ in causes}),
                Fact.kind.in_((Thing.FIX, Thing.VERSION)),
                Fact.trust.in_((Trust.CONFIRMED, Trust.WRITTEN)),
                self.seen(sessions=False),
            )
            .order_by(Fact.source, Fact.number)
        )
        for x in rows:
            for i, why in causes:
                if i == x.source and x.cause in (None, key_of(Thing.CAUSE, why)):
                    found[i, why, x.kind].append(x.name)
        return found


def _light(table: type[Analysis] | type[KeptAnalysis]) -> Iterable:
    return defer(table.steps), defer(table.signals), defer(table.result), joinedload(table.user)


def relation(one: str, other: str, trust: Trust) -> str:
    if trust == Trust.RULED_OUT and CAUSE in (one, other):
        # Of two causes, the line does not say which one it was not.
        if one == other:
            return "in contrast to"
        return "was ruled out with" if one == CAUSE else "did not show"
    return RELATIONS.get((Thing(one), Thing(other)), TOGETHER)


def _same(kind: str) -> str:
    return Thing.NAME if kind in (Thing.SIGNAL, Thing.REQUIREMENT) else kind


def _together(x: Fact, y: Fact) -> bool:
    """In an answer with several causes, a signal only belongs to those that it shows."""
    if x.kind == Thing.CAUSE and y.cause:
        return y.cause == x.key
    if y.kind == Thing.CAUSE and x.cause:
        return x.cause == y.key
    return not (x.cause and y.cause) or x.cause == y.cause


def _trust(x: Fact, y: Fact) -> Trust:
    """That a signal is in an answer is certain. Whether it shows the cause is not."""
    causes = [z.trust for z in (x, y) if z.kind == Thing.CAUSE]
    return Trust(min(causes or (x.trust, y.trust), key=ORDER.index))
