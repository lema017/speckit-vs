"""reconcile: the documentation keeps to what the product does.

The story of every test: main has login (rules R-lockout and R-session-expiry, built by
specs/001-login). A change makes the app public and deletes the login code. What still describes
login is found, retired, archived and dropped, and the catalog check stays clean.
"""

from __future__ import annotations

import json

import pytest

from .conftest import (
    CAT,
    EXPIRY_30,
    HISTORY,
    INDEX,
    LOCKOUT_5,
    MARK,
    SPEC,
    added,
    block,
    delta_block,
    hard_with,
    removed,
    retirement_block,
)

PUBLIC = "specs/002-public"
LOGIN = "specs/001-login"
ARCHIVED_LOGIN = "specs/_archive/001-login"
BANNER = "specs/003-banner"
MAP = "specs/_slices/login.md"
PAGES = "Todas las páginas se ven sin cuenta."
TEST_PAGES = "tests/test_public.py::test_pages"
TEST_NO_LOGIN = "tests/test_public.py::test_no_login"
PUBLIC_TESTS = """from pathlib import Path

from public import pages


def test_pages():
    assert pages() == "public"


def test_no_login():
    assert not (Path(__file__).resolve().parents[1] / "src" / "auth" / "session.py").exists()
"""
NO_RULES = "Capabilities: none — no cambia ninguna regla\n"
MAP_MARK = "<!-- slice-map:v1 -->"


def slice_block(slice_id, title, depends="none", rules="none"):
    return "### %s %s\n- Intent: Una persona usa la app.\n- Verify: Lo hago y lo veo.\n- Depends-On: %s\n- Rules: %s\n" % (slice_id, title, depends, rules)


def write_map(repo):
    """Three slices: one that would build more login, one whose spec is about to go, one that waits for the first."""
    repo.write(MAP, "# Slices: login\n\n%s\n\nRequest: Login completo.\n\n%s" % (MAP_MARK, "\n".join([
        slice_block("D-login-reset", "Recuperar la clave", rules="R-lockout"),
        slice_block("D-login-banner", "Aviso de sesión"),
        slice_block("D-profile", "Ver mi perfil", depends="D-login-reset"),
    ])))


def banner_spec():
    return "# Feature\n\n## Slice *(mandatory)*\n\n- Slice: D-login-banner\n- Out: none\n\n### User Story 1 - Aviso\n\n**Acceptance Scenarios**:\n\n1. **Given** a, **Then** b.\n\n## Requirements\n\n- **FR-001**: System MUST x.\n\n%s" % delta_block(NO_RULES)


@pytest.fixture
def mapped(repo):
    """main with the login map and a spec that claims one of its slices."""
    write_map(repo)
    repo.write(BANNER + "/spec.md", banner_spec())
    repo.review(BANNER)
    repo.commit("map")
    rc, out = repo.cap("slices", "check")
    assert rc == 0 and not out["hard"], out
    return repo


def go_public(repo, declare=False):
    """On branch public: the app turns public, the login code is deleted. ``declare`` adds REMOVED for both rules."""
    repo.checkout("-b", "public")
    entries = "### NEW-CAPABILITY public\n- Covers: Páginas públicas\n\n" + added("R-public-pages", PAGES, capability="public")
    if declare:
        entries += "\n" + removed("R-lockout", LOCKOUT_5) + "\n" + removed("R-session-expiry", EXPIRY_30)
    change = repo.feature("002-public", entries, fr="System MUST show every page without an account.", tasks="- [x] T001 Delete src/auth/session.py\n")
    (repo.path / "src/auth/session.py").unlink()
    (repo.path / "tests/auth/test_session.py").unlink()
    repo.write("src/public.py", "def pages():\n    return \"public\"\n")
    repo.write("tests/test_public.py", PUBLIC_TESTS)
    repo.review(change)
    drafts = {"public": "# public: implementation\n\n## Rule Status\n\n" + block("R-public-pages", "Se ven sin cuenta.", tests=TEST_PAGES, code="`src/public.py::pages`")}
    if declare:
        retired = "".join(retirement_block(rule, change, tests=TEST_NO_LOGIN) + "\n" for rule in ("R-lockout", "R-session-expiry"))
        drafts["login"] = "# login: implementation\n\n## Rule Status\n\n## Retirement Evidence\n\n" + retired
    repo.folded(change, drafts)
    return change


def scan(repo, change=PUBLIC):
    rc, out = repo.cap("reconcile", "scan", *(["--change", change] if change else []))
    assert rc == 0, out
    return out


def plan_file(repo, items, name="plan.json"):
    path = repo.path.parent / name
    path.write_text(json.dumps(items), encoding="utf-8")
    return str(path)


LOGIN_PLAN = [
    {"rule": "R-lockout", "observed": "src/auth/session.py was deleted by specs/002-public; nothing limits attempts.", "tests": TEST_NO_LOGIN},
    {"rule": "R-session-expiry", "observed": "src/auth/session.py was deleted by specs/002-public; there are no sessions.", "tests": TEST_NO_LOGIN},
]


def record(repo, items=None, change=PUBLIC):
    return repo.cap("reconcile", "record", "--change", change, "--plan", plan_file(repo, items or LOGIN_PLAN))


def retired_login(repo):
    rc, out = record(repo)
    assert rc == 0 and out["status"] == "published", out
    return out


# ---------------------------------------------------------------- scan


def test_scan_finds_rules_whose_code_was_deleted(mapped):
    go_public(mapped)
    out = scan(mapped)
    assert out["status"] == "found"
    assert [item["rule"] for item in out["code_gone"]] == ["R-lockout", "R-session-expiry"]
    assert out["removed"] == []
    assert out["specs"] == [] and out["capabilities"] == []


def test_scan_reports_rules_the_spec_declared_removed(mapped):
    go_public(mapped, declare=True)
    out = scan(mapped)
    assert [(item["rule"], item["retired"]) for item in out["removed"]] == [("R-lockout", True), ("R-session-expiry", True)]
    assert out["code_gone"] == []
    assert [item["spec"] for item in out["specs"]] == [LOGIN]
    assert out["capabilities"] == ["login"]
    assert [item["slice"] for item in out["slices"]] == ["D-login-reset"]


def test_scan_is_clean_when_a_change_takes_nothing_away(mapped):
    mapped.checkout("-b", "more")
    change = mapped.feature("002-more", NO_RULES, tasks="- [x] T001 Nothing\n")
    mapped.review(change)
    before = mapped.tree()
    out = scan(mapped, change)
    assert out["status"] == "clean"
    rc, tidied = mapped.cap("reconcile", "tidy", "--change", change)
    assert rc == 0 and tidied["status"] == "clean", tidied
    assert mapped.tree() == before


def test_scan_lists_the_docs_of_the_project(mapped):
    mapped.write("README.md", "# App\n\n## Iniciar sesión\n")
    mapped.write("README.es.md", "# App\n")
    mapped.write("docs/guide.md", "# Guía\n")
    mapped.write("docs/.hidden/x.md", "x\n")
    mapped.write("NOTES.md", "x\n")
    assert scan(mapped, None)["docs"] == ["README.es.md", "README.md", "docs/guide.md"]


def test_scan_changes_nothing(mapped):
    go_public(mapped)
    before = mapped.tree()
    scan(mapped)
    assert mapped.tree() == before


# ---------------------------------------------------------------- record


def test_record_retires_the_rules_through_a_record(mapped):
    go_public(mapped)
    out = retired_login(mapped)
    rec = out["record"]
    assert rec.startswith(CAT + "/_changes/") and rec.endswith("-reconcile-002-public")
    assert out["retired"] == ["R-lockout", "R-session-expiry"]
    delta = mapped.read(rec + "/capability-delta.md")
    assert MARK in delta and "### REMOVED R-lockout" in delta and "- From: %s" % LOCKOUT_5 in delta
    assert "R-lockout" not in mapped.read(SPEC).split("## Retired")[0]
    history = mapped.read(HISTORY)
    assert "R-lockout" in history and rec in history
    implementation = mapped.read(CAT + "/login/implementation.md")
    evidence = implementation[implementation.index("## Retirement Evidence"):]
    assert "### R-lockout\n- Change: %s\n" % rec in evidence and "- Code: none" in evidence and "`%s`" % TEST_NO_LOGIN in evidence
    after = scan(mapped)
    assert after["code_gone"] == []
    assert [item["spec"] for item in after["specs"]] == [LOGIN]
    assert after["capabilities"] == ["login"]


def test_record_with_a_replacement_needs_no_retirement_evidence(mapped):
    go_public(mapped)
    rc, out = record(mapped, [dict(LOGIN_PLAN[0], replaced_by="R-public-pages"), LOGIN_PLAN[1]])
    assert rc == 0 and out["status"] == "published", out
    implementation = mapped.read(CAT + "/login/implementation.md")
    assert "### R-lockout\n- Change" not in implementation
    assert "- Replaced-By: R-public-pages" in mapped.read(out["record"] + "/capability-delta.md")


@pytest.mark.parametrize("items, needle", [
    ([{"rule": "R-nothing", "observed": "x"}], "not in the catalog now"),
    ([{"rule": "R-lockout", "observed": " "}], "observed says how you know"),
    ([{"rule": "R-lockout", "observed": "x"}, {"rule": "R-lockout", "observed": "y"}], "named twice"),
    ([{"rule": "lockout", "observed": "x"}], "names a rule"),
    ([{"rule": "R-lockout", "observed": "x", "replaced_by": "public"}], "replaced_by takes a rule id"),
    ([], "at least one rule"),
])
def test_record_refuses_a_bad_plan(mapped, items, needle):
    go_public(mapped)
    before = mapped.tree()
    rc, out = mapped.cap("reconcile", "record", "--change", PUBLIC, "--plan", plan_file(mapped, items))
    assert rc == 2 and needle in str(out), out
    assert mapped.tree() == before


def test_record_refuses_a_plan_that_is_not_json(mapped):
    path = mapped.path.parent / "bad.json"
    path.write_text("{", encoding="utf-8")
    rc, out = mapped.cap("reconcile", "record", "--plan", str(path))
    assert rc == 2 and "not JSON" in str(out)


def test_record_needs_a_plan(mapped):
    rc, out = mapped.cap("reconcile", "record")
    assert rc == 2 and "record takes --plan" in str(out)


# ---------------------------------------------------------------- tidy


def test_tidy_archives_drops_loosens_and_takes_the_capability_out(mapped):
    go_public(mapped)
    retired_login(mapped)
    rc, out = mapped.cap("reconcile", "tidy", "--change", PUBLIC)
    assert rc == 0 and out["status"] == "tidied", out
    assert [item["spec"] for item in out["archived"]] == [LOGIN]
    assert not (mapped.path / LOGIN).exists()
    assert (mapped.path / ARCHIVED_LOGIN / "spec.md").is_file()
    note = mapped.read(ARCHIVED_LOGIN + "/ARCHIVED.md")
    assert "- By: %s" % PUBLIC in note and "- Was: %s" % LOGIN in note and "R-lockout" in note
    assert [item["slice"] for item in out["dropped"]] == ["D-login-reset"]
    assert out["loosened"] == [{"slice": "D-profile", "map": MAP, "no_longer_waits_for": ["D-login-reset"]}]
    text = mapped.read(MAP)
    reset = text[text.index("### D-login-reset"):text.index("### D-login-banner")]
    assert "- Dropped: every rule it was to build is retired: R-lockout" in reset
    profile = text[text.index("### D-profile"):]
    assert "- Depends-On: none" in profile
    assert out["capabilities"] == ["login"]
    index = mapped.read(INDEX)
    assert "| login |" not in index and "[login]" not in index
    assert (mapped.path / SPEC).is_file(), "the capability keeps its folder and its history"
    rc, check = mapped.cap("slices", "check")
    assert rc == 0 and not check["hard"], check


def test_tidy_dry_run_changes_nothing(mapped):
    go_public(mapped)
    retired_login(mapped)
    before = mapped.tree()
    rc, out = mapped.cap("reconcile", "tidy", "--change", PUBLIC, "--dry-run")
    assert rc == 0 and out["status"] == "planned", out
    assert [item["spec"] for item in out["archived"]] == [LOGIN]
    assert mapped.tree() == before


def test_tidy_archives_a_spec_by_hand_and_drops_its_slice(mapped):
    go_public(mapped)
    rc, out = mapped.cap("reconcile", "tidy", "--change", PUBLIC, "--archive", "%s=El aviso de sesión ya no existe" % BANNER)
    assert rc == 0, out
    assert [item["spec"] for item in out["archived"]] == [BANNER]
    assert "- Why: El aviso de sesión ya no existe" in mapped.read("specs/_archive/003-banner/ARCHIVED.md")
    assert [item["slice"] for item in out["dropped"]] == ["D-login-banner"]
    assert (mapped.path / LOGIN).is_dir(), "login still builds live rules: it stays"


def test_tidy_drops_a_slice_by_hand(mapped):
    go_public(mapped)
    rc, out = mapped.cap("reconcile", "tidy", "--change", PUBLIC, "--drop", "D-profile=El perfil lo da el proveedor")
    assert rc == 0, out
    assert [item["slice"] for item in out["dropped"]] == ["D-profile"]
    assert "- Dropped: El perfil lo da el proveedor" in mapped.read(MAP)


@pytest.mark.parametrize("args, needle", [
    (["--archive", LOGIN + "=gone"], "still builds rules of the catalog: R-lockout, R-session-expiry"),
    (["--archive", PUBLIC + "=gone"], "cannot archive the change itself"),
    (["--archive", "specs/009-nothing=gone"], "names a spec folder"),
    (["--archive", BANNER], "takes <what>=<why>"),
    (["--drop", "D-nothing=x"], "names a slice of a map"),
    (["--drop", "profile=x"], "takes a slice id"),
])
def test_tidy_refuses(mapped, args, needle):
    go_public(mapped)
    before = mapped.tree()
    rc, out = mapped.cap("reconcile", "tidy", "--change", PUBLIC, *args)
    assert rc == 2 and needle in str(out), out
    assert mapped.tree() == before


def test_tidy_does_not_overwrite_an_archive(mapped):
    go_public(mapped)
    retired_login(mapped)
    mapped.write(ARCHIVED_LOGIN + "/spec.md", "older\n")
    rc, out = mapped.cap("reconcile", "tidy", "--change", PUBLIC)
    assert rc == 2 and "already exists" in str(out)
    assert (mapped.path / LOGIN).is_dir()


# ---------------------------------------------------------------- the rest of the extension after tidy


def tidied(repo):
    go_public(repo)
    retired_login(repo)
    rc, out = repo.cap("reconcile", "tidy", "--change", PUBLIC)
    assert rc == 0, out
    repo.commit("public")
    return out


def test_check_accepts_an_archived_spec(mapped):
    tidied(mapped)
    rc, out = mapped.cap("check", "--mode", "dev")
    assert rc == 0 and out["hard"] == [], out
    rc, out = mapped.cap("check", "--mode", "ci", "--base", "main", "--report", mapped.junit())
    assert rc == 0 and out["hard"] == [], out
    assert out["states"][PUBLIC] == "ready" and set(out["states"].values()) == {"ready"} and len(out["states"]) == 2, out


def test_check_still_blocks_a_spec_deleted_without_archiving(mapped):
    mapped.checkout("-b", "gone")
    import shutil

    shutil.rmtree(str(mapped.path / LOGIN))
    mapped.commit("deleted")
    rc, out = mapped.cap("check", "--mode", "ci", "--base", "main", "--report", mapped.junit())
    assert rc == 1
    assert hard_with(out, LOGIN, "registered capability delta was removed")


def test_index_rebuild_keeps_a_retired_capability_out(mapped):
    tidied(mapped)
    rc, out = mapped.cap("index", "--rebuild")
    assert rc == 0, out
    assert "| login |" not in mapped.read(INDEX) and "[login]" not in mapped.read(INDEX)


def test_index_rebuild_still_lists_a_retired_capability_it_had(mapped):
    go_public(mapped)
    retired_login(mapped)
    rc, out = mapped.cap("index", "--rebuild")
    assert rc == 0, out
    assert "login" in mapped.read(INDEX)


def test_slices_do_not_count_an_archived_spec(mapped):
    go_public(mapped)
    mapped.cap("reconcile", "tidy", "--change", PUBLIC, "--archive", "%s=gone" % BANNER)
    rc, out = mapped.cap("slices", "status")
    states = {item["id"]: item for found in out["maps"] for item in found["slices"]}
    assert states["D-login-banner"]["state"] == "dropped", states["D-login-banner"]


def test_an_archived_spec_is_not_a_change(mapped):
    tidied(mapped)
    rc, out = mapped.cap("check", "--mode", "ci", "--base", "main", "--report", mapped.junit())
    assert ARCHIVED_LOGIN not in out.get("states", {}), out


def test_the_scan_after_tidy_is_clean(mapped):
    tidied(mapped)
    out = scan(mapped)
    assert out["status"] == "clean", out


def test_a_spec_that_still_builds_a_live_rule_is_not_archived(mapped):
    go_public(mapped)
    rc, out = record(mapped, LOGIN_PLAN[:1])
    assert rc == 0 and out["status"] == "published", out
    found = scan(mapped)
    assert found["specs"] == [] and found["capabilities"] == []
    assert [item["rule"] for item in found["code_gone"]] == ["R-session-expiry"]


def test_a_new_spec_can_take_the_slice_of_an_archived_one(mapped):
    import shutil

    (mapped.path / "specs/_archive").mkdir()
    shutil.move(str(mapped.path / BANNER), str(mapped.path / "specs/_archive/003-banner"))
    mapped.write("specs/004-banner/spec.md", banner_spec())
    rc, out = mapped.cap("slices", "check")
    assert rc == 0 and out["hard"] == [], out
    rc, out = mapped.cap("slices", "status")
    states = {item["id"]: item for found in out["maps"] for item in found["slices"]}
    assert states["D-login-banner"]["spec"] == "specs/004-banner", states["D-login-banner"]
