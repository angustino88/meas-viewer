"""Stands in for Jira, with three invented tickets: python -m tests.fake_jira. It is for the tests
and for the pictures of the manual. The paths for changes are those of Jira Cloud and of Data
Center."""

import copy
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from app.core.config import get_settings

PORT = 8767
SITE = "1324a887-45db-1bf4-1e99-ef0ff456d421"
TOKEN = "made-up-token-of-jira-4711"
_CUSTOM = "com.atlassian.jira.plugin.system.customfieldtypes:"

ANN = {"accountId": "5b10-ann", "name": "ann", "displayName": "Ann Example"}
BOB = {"accountId": "5b10-bob", "name": "bob", "displayName": "Bob Example"}
CARLA = {"accountId": "5b10-carla", "name": "carla", "displayName": "Carla Example"}


def change(created, author, *items):
    return {
        "created": f"2026-03-{created}:00.000+0000",
        "author": author,
        "items": [
            {"field": f, "fieldId": f.lower(), "fromString": a, "toString": b} for f, a, b in items
        ],
    }


def comment(created, author, body, **more):
    return {"created": f"2026-03-{created}:00.000+0000", "author": author, "body": body, **more}


PROJECT = {"key": "BRAKE", "name": "Brakes of Model A", "projectCategory": {"name": "Chassis"}}
ABOUT = "The brakes of Model A, with front-wheel drive. ABS and ESP are in one control unit."
ISSUE = {
    "key": "BRAKE-147",
    "names": {"customfield_1": "Conditions", "customfield_2": "Tester", "customfield_3": "Rank"},
    "schema": {
        "customfield_1": {"type": "string", "custom": f"{_CUSTOM}textarea"},
        "customfield_2": {"type": "user", "custom": f"{_CUSTOM}userpicker"},
        "customfield_3": {"type": "any", "custom": "com.pyxis.greenhopper.jira:gh-lexo-rank"},
    },
    "fields": {
        "project": PROJECT,
        "summary": "Front left wheel locks in a hard stop",
        "issuetype": {"name": "Bug"},
        "status": {"name": "In Progress", "statusCategory": {"key": "indeterminate"}},
        "priority": {"name": "High"},
        "resolution": None,
        "created": "2026-03-02T08:15:00.000+0000",
        "updated": "2026-03-05T16:40:00.000+0000",
        "reporter": ANN,
        "assignee": BOB,
        "components": [{"name": "Brake control"}],
        "labels": ["ABS", "winter"],
        "versions": [{"name": "ESP 4.2"}],
        "fixVersions": [],
        "description": "In a hard stop from about 70 km/h, the front left wheel locks for a moment."
        " The driver feels it in the steering wheel.\r\n\r\nIt was seen on two drives of the same"
        " car. The other wheels keep turning.",
        "customfield_1": "Dry road, about 5 °C, full brake pressure",
        "customfield_2": CARLA,
        "customfield_3": "0|i0001:",
        "issuelinks": [
            {
                "type": {"inward": "is blocked by", "outward": "relates to"},
                "outwardIssue": {
                    "key": "BRAKE-98",
                    "fields": {
                        "summary": "Wheel speed sensor has gaps",
                        "status": {"name": "Done"},
                    },
                },
            }
        ],
        "attachment": [{"filename": "customer_drive.blf"}, {"filename": "photo.png"}],
    },
}
HISTORY = [
    change("02T09:30", ANN, ("status", "Open", "In Progress"), ("assignee", None, "Bob Example")),
    change("04T11:05", BOB, ("priority", "Medium", "High")),
]
COMMENTS = [
    comment("03T10:20", BOB, "The wheel speed sensor was replaced. The problem is still there."),
    comment(
        "04T11:10", CARLA,
        "[~bob] I have seen it too, always at the front left. The tires are from last winter, and "
        "the left one looks more worn. Ann Example (ann@example.com) has the car this week.",
    ),
    comment("05T16:40", ANN, "The brake pressure is the same at both front wheels."),
]  # fmt: skip


OTHER = {
    "key": "BRAKE-98",
    "names": {},
    "schema": {},
    "fields": {
        "project": PROJECT,
        "summary": "Wheel speed sensor has gaps",
        "issuetype": {"name": "Bug"},
        "status": {"name": "Done", "statusCategory": {"key": "done"}},
        "priority": {"name": "Medium"},
        "created": "2026-01-12T09:00:00.000+0000",
        "updated": "2026-01-20T14:10:00.000+0000",
        "reporter": CARLA,
        "assignee": BOB,
        "components": [{"name": "Brake control"}],
        "labels": ["ABS"],
        "description": "The speed of the front left wheel is 0 km/h for a moment, although the car"
        " drives. It happens on wet roads.",
        "issuelinks": [
            {
                "type": {"inward": "is blocked by", "outward": "relates to"},
                "inwardIssue": {
                    "key": "BRAKE-147",
                    "fields": {
                        "summary": "Front left wheel locks in a hard stop",
                        "status": {"name": "In Progress"},
                    },
                },
            }
        ],
    },
}
OTHER_COMMENTS = [
    comment("01T14:10", BOB, "The plug of the sensor had water in it. With a new one it is good.")
]

MANY = {
    "key": "BRAKE-152",
    "names": {},
    "schema": {},
    "fields": {
        "project": PROJECT,
        "summary": "Findings of the winter drive",
        "issuetype": {"name": "Bug"},
        "status": {"name": "Open", "statusCategory": {"key": "new"}},
        "priority": {"name": "High"},
        "created": "2026-03-06T09:00:00.000+0000",
        "updated": "2026-03-07T10:00:00.000+0000",
        "reporter": CARLA,
        "components": [{"name": "Brake control"}],
        "labels": ["winter"],
        "description": "1. The front left wheel locks in a hard stop from about 70 km/h.\n"
        "2. The brake pedal vibrates below 20 km/h.\n"
        "3. The brake lamp stays on for 2 s after the pedal is released.",
        "issuelinks": [],
    },
}
MANY_COMMENTS = [
    comment("06T15:30", BOB, "No. 3 was a wrong switch. With a new one, the lamp is good."),
    comment("07T10:00", CARLA, "New today: BrakePressure rises about 0.3 s after the pedal."),
]


class Jira:
    """`issue`, `history` and `comments` can be changed by a test. `status`: what it answers.
    `others`: more tickets, with their history and comments. `about`: the project"""

    def __init__(self):
        self.issue, self.history, self.comments = copy.deepcopy((ISSUE, HISTORY, COMMENTS))
        self.others = copy.deepcopy(
            {"BRAKE-98": (OTHER, [], OTHER_COMMENTS), "BRAKE-152": (MANY, [], MANY_COMMENTS)}
        )
        self.about = 200, ABOUT
        self.scoped = False  # the token has scopes, so it only works at the other address
        self.status, self.said = 200, None
        self.asked, self.headers = [], []

    def answer(self, address):
        path, query = urlsplit(address).path, parse_qs(urlsplit(address).query)
        self.asked.append(address)
        if self.status != 200:
            return self.status, {"errorMessages": ["Secret of the ticket"]}
        if path.endswith("/_edge/tenant_info"):
            return 200, {"cloudId": SITE}
        if self.scoped and f"/{SITE}/" not in path:
            return 401, {}
        if self.said is not None:
            return 200, self.said
        if path.endswith("/myself"):
            return 200, ANN
        if path.endswith("/project/search"):
            return 200, {"values": [PROJECT]}
        if path.endswith("/project/BRAKE"):
            return self.about[0], {"key": "BRAKE", "description": self.about[1], "lead": ANN}
        found = re.fullmatch(r".*/rest/api/2/issue/([^/]+)(/comment|/changelog)?", path)
        there = self.others | {self.issue["key"]: (self.issue, self.history, self.comments)}
        if not found or found[1] not in there:
            return 404, {"errorMessages": ["Issue Does Not Exist"]}
        issue, history, comments = there[found[1]]
        if not found[2]:
            more = {}
            if "changelog" in query["expand"][0]:
                more = {"changelog": {"total": len(history), "histories": history}}
            return 200, issue | more
        rows, name = (comments, "comments") if found[2] == "/comment" else (history, "values")
        start, most = int(query["startAt"][0]), int(query["maxResults"][0])
        return 200, {"startAt": start, "total": len(rows), name: rows[start : start + most]}


def serve(jira: Jira, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            jira.headers.append(dict(self.headers))
            code, body = jira.answer(self.path)
            self.send_response(code)
            self.send_header("Location", "/login.jsp")
            self.end_headers()
            self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

        def log_message(self, *_args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


@pytest.fixture
def jira(monkeypatch):
    it = Jira()
    server = serve(it, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "127.0.0.1")
    monkeypatch.setattr(get_settings(), "jira_url", f"http://127.0.0.1:{server.server_port}/jira/")
    yield it
    server.shutdown()
    server.server_close()


if __name__ == "__main__":
    serve(Jira(), PORT).serve_forever()
