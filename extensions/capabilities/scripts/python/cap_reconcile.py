"""What a change left obsolete in the documentation, and the cleanup: ``capabilities.py reconcile <subcommand>``.

A change can take a feature away: the app turns public and the login goes. Its rules, the spec that
built them, the slices that were to build more of it and the docs of the project still describe it.
This file finds that and cleans it:

- ``scan`` lists what is obsolete, with its evidence, and changes nothing.
- ``record`` retires rules the change left behind: a record under ``_changes/``, reviewed, prepared,
  drafted and applied like any other, so the catalog keeps the history and the evidence.
- ``tidy`` archives the specs whose every rule is retired, drops the slices nothing will build now,
  and takes retired capabilities out of the index.

Nothing here touches code or tests, deletes a spec, or commits. capabilities.py loads this file and
passes itself in, so the catalog is read with the same parsers.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ARCHIVE = "_archive"
ARCHIVED = "ARCHIVED.md"
RULE_ID = re.compile(r"R-[a-z0-9-]+")
SLICE_ID = re.compile(r"D-[a-z0-9]+(?:-[a-z0-9]+)*")
# The docs of the project that describe what it does. The specs and the catalog have their own rules.
DOC_ROOT_FILES = re.compile(r"^README(\.[A-Za-z-]+)?\.md$")
DOC_DIRS = ("docs",)
MAX_DOCS = 400


def today():
    return datetime.now().strftime("%Y%m%d")


def archive_of(change):
    """Where an archived spec lives: ``<feature root>/_archive/<its folder>``."""
    return change.parent / ARCHIVE / change.name


# ---------------------------------------------------------------- reading the project


class Catalog:
    """The rules that hold now, the ones that were retired, and where each built rule says its code is."""

    def __init__(self, cap, root):
        self.cap, self.root = cap, root
        self.live, self.retired, self.status, self.capabilities = {}, {}, {}, []
        catalog = root / cap.CATALOG
        names = sorted(p.name for p in catalog.iterdir() if p.is_dir() and not p.name.startswith(("_", "."))) if catalog.is_dir() else []
        for name in names:
            rules = cap.rules_of(cap.read(catalog / name / "spec.md") or "")
            retired = cap.retired_of(cap.read(catalog / name / "history.md"))
            self.capabilities.append({"name": name, "rules": len(rules), "retired": len(retired)})
            for rule_id, rule in rules.items():
                self.live[rule_id] = dict(rule, capability=name)
            for rule_id, row in retired.items():
                self.retired[rule_id] = dict(row, capability=name)
            self.status.update({rule_id: row for rule_id, row in cap.rule_status(cap.read(catalog / name / "implementation.md")).items() if rule_id in rules})

    def code_gone(self):
        """Built rules whose every code anchor is gone: what they describe has no code now."""
        out = []
        for rule_id, rule in sorted(self.live.items()):
            row = self.status.get(rule_id)
            if rule["designed"] or not row or not row["code"]:
                continue
            gone = [ref for ref in row["code"] if not self.cap.anchor_resolves(self.root, ref)]
            if len(gone) == len(row["code"]):
                out.append({"rule": rule_id, "capability": rule["capability"], "text": rule["text"], "code": row["code"]})
        return out

    def emptied(self):
        """Capabilities whose rules were all retired. Their folder keeps the history; the index stops listing them."""
        return [item["name"] for item in self.capabilities if not item["rules"] and item["retired"]]


def spec_folders(cap, root, config):
    """Every spec under the feature roots, archived ones and the catalog, maps and product left out."""
    folders = []
    for feature_root in config["feature_roots"]:
        base = root / feature_root
        if base.is_dir():
            folders += [base / name for name in sorted(os.listdir(str(base))) if not name.startswith(("_", ".")) and (base / name).is_dir()]
    return folders


def built_ids(cap, change):
    """The rules a spec added or changed, as its delta says. A REMOVED takes a rule away: it builds nothing."""
    text = cap.read(cap.change_doc(change))
    if not text or cap.MARK not in text:
        return []
    delta = cap.parse_delta(text)[0]
    if not delta or delta["none"]:
        return []
    return sorted({entry["id"] for entry in delta["entries"] if entry["op"] != "REMOVED"})


def obsolete_specs(cap, root, config, catalog, change):
    """Specs every rule of which is retired now. A spec that still builds one live rule stays."""
    out = []
    for folder in spec_folders(cap, root, config):
        if change is not None and folder.resolve() == change.resolve():
            continue
        ids = built_ids(cap, folder)
        if ids and all(rule_id in catalog.retired and rule_id not in catalog.live for rule_id in ids):
            by = sorted({catalog.retired[rule_id]["by"] for rule_id in ids})
            out.append({"spec": cap.source_of(root, folder), "rules": ids, "why": "every rule it built is retired: %s (by %s)" % (", ".join(ids), ", ".join(by))})
    return out


def obsolete_slices(cap, root, catalog, archived):
    """Slices nothing will build now: the spec that built one is archived, or every rule a pending one names is retired."""
    slices = cap.load_slices()
    project = slices.Project(cap, root)
    archived = set(archived)
    out = []
    for found in project.maps:
        for item in found["slices"]:
            if item["dropped"]:
                continue
            claims = [spec["spec"] for spec in project.claims.get(item["id"], [])]
            if claims and all(spec in archived for spec in claims):
                out.append({"slice": item["id"], "map": found["map"], "why": "its spec %s is archived: what it built is retired" % ", ".join(claims)})
            elif not claims and item["rules"] and all(rule_id in catalog.retired and rule_id not in catalog.live for rule_id in item["rules"]):
                out.append({"slice": item["id"], "map": found["map"], "why": "every rule it was to build is retired: %s" % ", ".join(item["rules"])})
    return out


def project_docs(root):
    """README files at the root and Markdown under docs/: where the project describes what it does."""
    found = sorted(name for name in os.listdir(str(root)) if DOC_ROOT_FILES.match(name) and (root / name).is_file())
    for name in DOC_DIRS:
        base = root / name
        if base.is_dir() and not base.is_symlink():
            for path in sorted(base.rglob("*.md")):
                if path.is_file() and not any(part.startswith(".") or part == "node_modules" for part in path.relative_to(root).parts):
                    found.append(path.relative_to(root).as_posix())
    return found[:MAX_DOCS]


# ---------------------------------------------------------------- scan


def cmd_scan(cap, root, change):
    config = cap.load_config(root)
    catalog = Catalog(cap, root)
    source = cap.source_of(root, change) if change is not None else None
    removed = []
    if change is not None:
        text = cap.read(cap.change_doc(change))
        delta = cap.parse_delta(text)[0] if text and cap.MARK in text else None
        for entry in (delta["entries"] if delta and not delta["none"] else []):
            if entry["op"] == "REMOVED":
                removed.append({"rule": entry["id"], "capability": entry.get("capability", ""), "replaced_by": entry.get("replaced-by", "none"),
                                "retired": entry["id"] in catalog.retired and entry["id"] not in catalog.live})
    gone = catalog.code_gone()
    specs = obsolete_specs(cap, root, config, catalog, change)
    slices = obsolete_slices(cap, root, catalog, [item["spec"] for item in specs])
    emptied = [name for name in catalog.emptied() if index_has(cap, root, name)]
    found = bool(removed or gone or specs or slices or emptied)
    return cap.emit({
        "status": "found" if found else "clean",
        "change": source,
        "removed": removed,
        "code_gone": gone,
        "specs": specs,
        "slices": slices,
        "capabilities": emptied,
        "docs": project_docs(root),
    })


def index_has(cap, root, name):
    return any(row == name for row, _ in cap.index_lines(cap.read(root / cap.INDEX) or ""))


# ---------------------------------------------------------------- record


def record_name(cap, root, change):
    slug = re.sub(r"[^a-z0-9]+", "-", (change.name if change is not None else "change").lower()).strip("-") or "change"
    base = "%s-reconcile-%s" % (today(), slug)
    name, number = base, 2
    while (root / cap.CHANGES / name).exists():
        name, number = "%s-%d" % (base, number), number + 1
    return name


def read_plan(given):
    """What to retire, as JSON: a list of {rule, observed, replaced_by?, tests?}."""
    raw = sys.stdin.read() if given == "-" else Path(given).read_text(encoding="utf-8")
    try:
        plan = json.loads(raw)
    except ValueError as error:
        raise ValueError("--plan is not JSON: %s" % error)
    if not isinstance(plan, list) or not plan:
        raise ValueError("--plan is a list of {rule, observed, replaced_by, tests}, with at least one rule")
    seen = set()
    for item in plan:
        if not isinstance(item, dict) or not RULE_ID.fullmatch(str(item.get("rule", ""))):
            raise ValueError("each item of --plan names a rule: {\"rule\": \"R-...\", \"observed\": \"...\"}")
        if item["rule"] in seen:
            raise ValueError("%s is named twice in --plan" % item["rule"])
        seen.add(item["rule"])
        if not str(item.get("observed", "")).strip():
            raise ValueError("%s: observed says how you know the behaviour is gone, such as the code that was deleted" % item["rule"])
        replaced = str(item.get("replaced_by") or "none")
        if replaced != "none" and not RULE_ID.fullmatch(replaced):
            raise ValueError("%s: replaced_by takes a rule id or none" % item["rule"])
        item["replaced_by"] = replaced
    return plan


def run_script(cap, root, *args):
    script = Path(cap.__file__).resolve()
    done = subprocess.run([sys.executable, "-I", "-S", str(script), *args, "--root", str(root)], capture_output=True, encoding="utf-8", errors="replace")
    try:
        return done.returncode, json.loads(done.stdout)
    except ValueError:
        return done.returncode, {"status": "invalid", "errors": [(done.stdout + done.stderr).strip()[-800:]]}


def evidence_block(item, record):
    tests = item.get("tests") or "none"
    shown = ", ".join("`%s`" % ref.strip("`") for ref in tests) if isinstance(tests, list) else ("`%s`" % tests.strip("`") if tests not in ("none",) and not tests.startswith("manual:") else tests)
    return "### %s\n- Change: %s\n- Observed: %s\n- State: conforming\n- Code: none\n- Tests: %s\n" % (item["rule"], record, " ".join(str(item["observed"]).split()), shown)


def drafted(cap, text, plan, record):
    """The implementation draft with the retired rules out of Rule Status, and their evidence under Retirement Evidence."""
    for item in plan:
        text = re.sub(r"^### %s\n(?:- .*\n?)*\n?" % re.escape(item["rule"]), "", text, flags=re.M)
    evidence = "".join(evidence_block(item, record) + "\n" for item in plan if item["replaced_by"] == "none")
    if not evidence:
        return text
    current = cap.section(text, "Retirement Evidence")
    if current is None:
        return text.rstrip("\n") + "\n\n## Retirement Evidence\n\n" + evidence
    return text.replace(current, current.rstrip("\n") + "\n\n" + evidence)


def cmd_record(cap, root, change, plan_arg):
    try:
        plan = read_plan(plan_arg)
    except (OSError, ValueError) as error:
        raise cap.CapError(str(error))
    catalog = Catalog(cap, root)
    missing = [item["rule"] for item in plan if item["rule"] not in catalog.live]
    if missing:
        raise cap.CapError("not in the catalog now, so there is nothing to retire: %s" % ", ".join(missing))
    designed = [item["rule"] for item in plan if catalog.live[item["rule"]]["designed"]]
    if designed:
        raise cap.CapError("[designed] rules are not built; retire them with a design record and publish-design: %s" % ", ".join(designed))
    source = cap.source_of(root, change) if change is not None else "the project"
    record = "%s/%s" % (cap.CHANGES, record_name(cap, root, change))
    lines = ["# Reconcile: %s" % source, "", "Rules that %s left without code or contradicts, retired after it." % source, "", "## Capability Delta", cap.MARK, ""]
    for item in plan:
        rule = catalog.live[item["rule"]]
        lines += ["### REMOVED %s" % item["rule"], "- Capability: %s" % rule["capability"], "- From: %s" % rule["text"], "- To: (none)",
                  "- Replaced-By: %s" % item["replaced_by"], "- Links: none", ""]
    cap.write_file(root / record / "capability-delta.md", "\n".join(lines))
    rc, out = run_script(cap, root, "review", "--change", record)
    if out.get("status") not in ("stamped", "unchanged"):
        return cap.emit({"status": "invalid", "record": record, "step": "review", "errors": out.get("errors") or [out]}, cap.INVALID)
    rc, out = run_script(cap, root, "prepare", "--change", record)
    if out.get("status") != "ready":
        return cap.emit({"status": "invalid", "record": record, "step": "prepare", "errors": out.get("errors") or [out]}, cap.INVALID)
    staging = out["staging"]
    for name in sorted({catalog.live[item["rule"]]["capability"] for item in plan}):
        draft = root / staging / name / "implementation.md"
        cap.write_file(draft, drafted(cap, cap.read(draft) or "", [item for item in plan if catalog.live[item["rule"]]["capability"] == name], record))
    rc, out = run_script(cap, root, "apply", "--change", record, "--staged", staging)
    if out.get("status") != "published":
        return cap.emit({"status": out.get("status", "invalid"), "record": record, "step": "apply", "errors": out.get("errors") or [out]}, rc or cap.INVALID)
    return cap.emit({"status": "published", "record": record, "retired": [item["rule"] for item in plan], "review_covers": out.get("review_covers", []), "written": out.get("written", [])})


# ---------------------------------------------------------------- tidy


def extra_pairs(values, flag, pattern=None):
    """``--archive specs/004-x="why"`` pairs. The reason is required: the report and the archive note say it."""
    out = []
    for value in values or []:
        name, sep, why = value.partition("=")
        name, why = name.strip(), " ".join(why.split())
        if not sep or not name or not why:
            raise ValueError("%s takes <what>=<why>: %s" % (flag, value))
        if pattern is not None and not pattern.fullmatch(name):
            raise ValueError("%s takes a slice id: %s" % (flag, name))
        out.append((name, why))
    return out


def drop_in_map(text, slice_id, why):
    """Add ``- Dropped: <why>`` as the last field of the slice."""
    lines = text.split("\n")
    start = next((i for i, line in enumerate(lines) if line.startswith("### ") and line[4:].split(" ", 1)[0] == slice_id), None)
    if start is None:
        return text
    end = start + 1
    while end < len(lines) and lines[end].startswith("- "):
        end += 1
    lines.insert(end, "- Dropped: %s" % why)
    return "\n".join(lines)


def without_dependency(text, slice_id, gone):
    """Take dropped slices out of the Depends-On of a slice that stays."""
    lines = text.split("\n")
    inside = False
    for i, line in enumerate(lines):
        if line.startswith("### "):
            inside = line[4:].split(" ", 1)[0] == slice_id
            continue
        if line.startswith("## "):
            inside = False
        if inside and line.lower().startswith("- depends-on:"):
            label, _, value = line.partition(":")
            kept = [part.strip() for part in value.split(",") if part.strip() and part.strip() not in gone and part.strip().lower() not in ("none", "-", "—")]
            lines[i] = "%s: %s" % (label, ", ".join(kept) if kept else "none")
    return "\n".join(lines)


def without_index_rows(cap, text, names):
    drop = {line for name, line in cap.index_lines(text) if name in set(names)}
    return "\n".join(line for line in text.split("\n") if line not in drop)


def cmd_tidy(cap, root, change, archive_args, drop_args, dry_run):
    try:
        extra_archive = extra_pairs(archive_args, "--archive")
        extra_drop = extra_pairs(drop_args, "--drop", SLICE_ID)
    except ValueError as error:
        raise cap.CapError(str(error))
    config = cap.load_config(root)
    catalog = Catalog(cap, root)
    specs = obsolete_specs(cap, root, config, catalog, change)
    known = {cap.source_of(root, folder) for folder in spec_folders(cap, root, config)}
    for name, why in extra_archive:
        name = name.rstrip("/")
        if name not in known:
            raise cap.CapError("--archive names a spec folder under a feature root: %s" % name)
        if change is not None and name == cap.source_of(root, change):
            raise cap.CapError("--archive cannot archive the change itself: %s" % name)
        live = [rule_id for rule_id in built_ids(cap, root / name) if rule_id in catalog.live]
        if live:
            raise cap.CapError("%s still builds rules of the catalog: %s; retire them first with reconcile record" % (name, ", ".join(live)))
        if name not in {item["spec"] for item in specs}:
            specs.append({"spec": name, "rules": [], "why": why})
    archived = [item["spec"] for item in specs]
    slices = obsolete_slices(cap, root, catalog, archived)
    project = cap.load_slices().Project(cap, root)
    for slice_id, why in extra_drop:
        if slice_id not in project.by_id:
            raise cap.CapError("--drop names a slice of a map: %s" % slice_id)
        if project.by_id[slice_id][1]["dropped"]:
            continue
        if slice_id not in {item["slice"] for item in slices}:
            slices.append({"slice": slice_id, "map": project.by_id[slice_id][0]["map"], "why": why})
    dropped = {item["slice"] for item in slices}
    loosened = []
    for found in project.maps:
        for item in found["slices"]:
            if item["dropped"] or item["id"] in dropped:
                continue
            gone = [dep for dep in item["depends_on"] if dep in dropped]
            if gone:
                loosened.append({"slice": item["id"], "map": found["map"], "no_longer_waits_for": gone})
    capabilities = [name for name in catalog.emptied() if index_has(cap, root, name)]
    result = {"status": "clean" if not (specs or slices or capabilities) else ("planned" if dry_run else "tidied"),
              "change": cap.source_of(root, change) if change is not None else None,
              "archived": specs, "dropped": slices, "loosened": loosened, "capabilities": capabilities}
    if dry_run or result["status"] == "clean":
        return cap.emit(result)
    by = result["change"] or "reconcile"
    with cap.publish_lock(root):
        for item in specs:
            folder = root / item["spec"]
            target = archive_of(folder)
            if target.exists():
                raise cap.CapError("%s already exists; move it away or rename it before archiving %s" % (cap.source_of(root, target), item["spec"]))
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(folder), str(target))
            cap.write_file(target / ARCHIVED, "# Archived\n\nThis spec describes a feature the product no longer has. It is kept as a record of what was built and why.\n\n- Date: %s\n- By: %s\n- Was: %s\n- Why: %s\n" % (
                datetime.now().strftime("%Y-%m-%d"), by, item["spec"], item["why"]))
        maps = {}
        for item in slices:
            maps.setdefault(item["map"], []).append(item)
        for item in loosened:
            maps.setdefault(item["map"], [])
        for rel in sorted(maps):
            path = root / rel
            text = cap.read(path) or ""
            for item in maps[rel]:
                text = drop_in_map(text, item["slice"], item["why"])
            for item in loosened:
                if item["map"] == rel:
                    text = without_dependency(text, item["slice"], set(item["no_longer_waits_for"]))
            cap.write_file(path, text)
        if capabilities:
            cap.write_file(root / cap.INDEX, without_index_rows(cap, cap.read(root / cap.INDEX) or "", capabilities))
    return cap.emit(result)


# ---------------------------------------------------------------- entry point


def build_parser():
    parser = argparse.ArgumentParser(prog="capabilities.py reconcile", description="Keep the documentation to what the product does")
    parser.add_argument("command", choices=["scan", "record", "tidy"])
    parser.add_argument("--root", default=".")
    parser.add_argument("--change", help="the spec or record that took something away; by default the feature of this run. Its own folder is never archived")
    parser.add_argument("--plan", help="record: a JSON file, or - for stdin, with the rules to retire")
    parser.add_argument("--archive", action="append", help="tidy: also archive this spec, <folder>=<why>; repeatable")
    parser.add_argument("--drop", action="append", help="tidy: also drop this slice, <D-id>=<why>; repeatable")
    parser.add_argument("--dry-run", action="store_true", help="tidy: say what would change and change nothing")
    return parser


def current_change(cap, root, given):
    """The folder named with --change, or the feature of this run. With neither, the scan covers the whole project."""
    if given:
        change = root / given
        if not change.is_dir():
            raise cap.CapError("--change is not a folder: %s" % given)
        return change
    try:
        change = cap.resolve_change(root, [])
    except (cap.CapError, OSError):
        return None
    change = change if change.is_absolute() else root / change
    return change if change.is_dir() and cap.MARK in (cap.read(cap.change_doc(change)) or "") else None


def main(cap, argv):
    parser = build_parser()
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    if not root.is_dir():
        parser.error("--root is not a directory")
    if args.plan is not None and args.command != "record":
        parser.error("--plan goes with record")
    if args.command == "record" and args.plan is None:
        parser.error("record takes --plan")
    if (args.archive or args.drop or args.dry_run) and args.command != "tidy":
        parser.error("--archive, --drop and --dry-run go with tidy")
    try:
        problem = cap.format_error(cap.read(root / cap.INDEX))
        if problem:
            raise cap.CapError(problem)
        change = current_change(cap, root, args.change)
        if args.command == "scan":
            return cmd_scan(cap, root, change)
        if args.command == "record":
            return cmd_record(cap, root, change, args.plan)
        return cmd_tidy(cap, root, change, args.archive, args.drop, args.dry_run)
    except cap.CapError as error:
        return cap.emit({"status": "invalid", "errors": [str(error)]}, cap.INVALID)
    except cap.Busy:
        return cap.emit({"status": "busy", "reason": "another process is publishing; try again when it finishes"}, cap.BUSY)
