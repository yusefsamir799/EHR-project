"""Loads every page and checks: valid-looking HTML, labels that point to nothing,
and that patient names are escaped.   Run:  python -m pytest tests/test_pages.py -v"""

import re
from html.parser import HTMLParser

import pytest

from test_crud import (
    app,
    make_doctor,
    logged_in_client,
    CSRF,
    VALID,
    rows,
    create_patient,
)  # noqa: F401

VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "track",
    "wbr",
}


class Checker(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.ids, self.fors, self.errors = [], [], [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get("id"):
            self.ids.append(a["id"])
        if tag == "label" and a.get("for"):
            self.fors.append(a["for"])
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unexpected </{tag}> (open: {self.stack[-3:]})")
            if tag in self.stack:
                while self.stack and self.stack.pop() != tag:
                    pass
        else:
            self.stack.pop()


def check(html, where):
    c = Checker()
    c.feed(html)
    problems = list(c.errors)
    if c.stack:
        problems.append(f"unclosed tags: {c.stack}")
    dup = {i for i in c.ids if c.ids.count(i) > 1}
    if dup:
        problems.append(f"duplicate ids: {dup}")
    missing = [f for f in c.fors if f not in c.ids]
    if missing:
        problems.append(f"labels pointing to nothing: {missing}")
    assert not problems, f"{where}: {problems}"


PUBLIC = [
    "/",
    "/ehr-info",
    "/about",
    "/register",
    "/login",
    "/forgot",
    "/sus",
    "/sus/results",
]


@pytest.mark.parametrize("url", PUBLIC)
def test_public_pages_are_clean(app, url):
    r = app.test_client().get(url)
    assert r.status_code == 200
    check(r.get_data(as_text=True), url)


def test_logged_in_pages_are_clean(app):
    did = make_doctor(app, "pagecheck")
    c = logged_in_client(app, did)
    create_patient(c)
    pid = rows(app, "SELECT id FROM patients")[0][0]
    for url in [
        "/patients",
        "/patients/new",
        f"/patients/{pid}",
        f"/patients/{pid}/edit",
    ]:
        r = c.get(url)
        assert r.status_code == 200, url
        check(r.get_data(as_text=True), url)


def test_patient_name_is_escaped(app):
    did = make_doctor(app, "xsscheck")
    c = logged_in_client(app, did)
    evil = "<script>alert(1)</script>"
    create_patient(c, first_name=evil)
    pid = rows(app, "SELECT id FROM patients")[0][0]
    for url in ["/patients", f"/patients/{pid}", f"/patients/{pid}/edit"]:
        html = c.get(url).get_data(as_text=True)
        assert evil not in html, f"unescaped patient name on {url}"
