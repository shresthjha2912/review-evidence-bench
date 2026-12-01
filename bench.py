"""Resumable paired-context benchmark for GitHub pull-request reviews (Python 3.10+)."""

import argparse
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS experiment (lock TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
 id TEXT PRIMARY KEY, provider TEXT, scenario TEXT, repeat INTEGER, repo TEXT UNIQUE,
 status TEXT DEFAULT 'planned', pr INTEGER, raw TEXT, grade TEXT, note TEXT DEFAULT '',
 updated TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS events (at TEXT DEFAULT CURRENT_TIMESTAMP, run TEXT, action TEXT, detail TEXT);
"""
STOPS = ("quota", "error", "timeout")
KINDS = ("hit", "false", "duplicate", "preexisting", "irrelevant", "new-valid")


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def gh(*args):
    return json.loads(subprocess.check_output(["gh", *args], text=True))


def git(*args, cwd=None):
    return subprocess.check_output(["git", *args], cwd=cwd, text=True).strip()


def pages(path):
    return [row for page in gh("api", "--paginate", "--slurp", path) for row in page]


def connect(path):
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def initialize(db, plan):
    require(plan["providers"] and plan["scenarios"], "Empty experiment")
    require(
        isinstance(plan["window_minutes"], int) and plan["window_minutes"] > 0,
        "Invalid window",
    )
    require(len(plan["providers"]) == len(set(plan["providers"])), "Duplicate provider")
    for name, scenario in plan["scenarios"].items():
        require(re.fullmatch(r"[\w-]+", name), "Invalid scenario name")
        for field in ("base", "head"):
            require(
                re.fullmatch("[0-9a-f]{40}", scenario[field]),
                "Expected full commit SHA",
            )
        require(scenario["base"] != scenario["head"], "Empty diff")
        require(
            len(scenario["expected"]) == len(set(scenario["expected"])),
            "Duplicate expected issue",
        )
    for provider, config in plan["providers"].items():
        require(
            re.fullmatch(r"[\w-]+", provider) and config["actor"], "Invalid provider"
        )
    with db:
        db.execute("BEGIN IMMEDIATE")
        old = db.execute("SELECT lock FROM experiment").fetchone()
        if old:
            require(old[0] == canonical(plan), "Protocol differs from the frozen plan")
            return
        db.execute("INSERT INTO experiment VALUES (?)", (canonical(plan),))
        for provider in plan["providers"]:
            for scenario in plan["scenarios"]:
                schedule(db, provider, scenario, 1)


def schedule(db, provider, scenario, repeat):
    name = f"{provider}/{scenario}/{repeat}"
    db.execute(
        "INSERT INTO runs(id,provider,scenario,repeat) VALUES(?,?,?,?)",
        (name, provider, scenario, repeat),
    )
    return name


def getplan(db):
    row = db.execute("SELECT lock FROM experiment").fetchone()
    require(row, "Initialize the experiment first")
    return json.loads(row[0])


def getrun(db, name):
    row = db.execute("SELECT * FROM runs WHERE id=?", (name,)).fetchone()
    require(row, f"Unknown run {name}")
    return row


def event(db, name, action, detail):
    db.execute(
        "INSERT INTO events(run,action,detail) VALUES(?,?,?)", (name, action, detail)
    )


def prepare(db, name, repo, checkout):
    row = getrun(db, name)
    s = getplan(db)["scenarios"][row["scenario"]]
    require(
        re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo), "Expected owner/repo"
    )
    require(
        gh("api", f"repos/{repo}")["private"],
        "Review inputs require an isolated private repository",
    )
    require(row["repo"] in (None, repo), "Run already bound to another repo")
    if row["pr"]:
        return row["pr"]
    require(row["status"] in ("planned", "preparing"), "Resume stopped attempt first")
    url = f"https://github.com/{repo}.git"
    with db:
        db.execute("UPDATE runs SET repo=?,status='preparing' WHERE id=?", (repo, name))
        event(db, name, "prepare", repo)
    desired = {"refs/heads/main": s["base"], "refs/heads/proposal": s["head"]}
    for line in git("ls-remote", "--refs", url).splitlines():
        sha, ref = line.split()
        require(desired.get(ref) == sha, "Destination contains unrelated refs")
    git(
        "push",
        "--atomic",
        url,
        *(f"{sha}:{ref}" for ref, sha in desired.items()),
        cwd=checkout,
    )
    endpoint = f"repos/{repo}/pulls"
    prior = gh(
        "api",
        endpoint + "?state=all&base=main&head=" + repo.split("/")[0] + ":proposal",
    )
    if prior:
        pr = prior[0]
    else:
        pr = gh(
            "api",
            endpoint,
            "-f",
            "head=proposal",
            "-f",
            "base=main",
            "-f",
            "title=" + s["title"],
            "-f",
            "body=" + s["body"],
        )
    verify_pr(pr, s)
    with db:
        db.execute(
            "UPDATE runs SET pr=?,status='open' WHERE id=?", (pr["number"], name)
        )
    return pr["number"]


def verify_pr(pr, scenario):
    for field in ("base", "head"):
        require(pr[field]["sha"] == scenario[field], f"PR {field} drift")
    require(
        pr["title"] == scenario["title"]
        and (pr["body"] or "").replace("\r\n", "\n")
        == scenario["body"].replace("\r\n", "\n"),
        "PR description drift",
    )


def dt(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def first_review(payload, actor, head, minutes):
    opened = dt(payload["pr"]["created_at"])

    def eligible(item, stamp):
        return (
            item["user"]["login"].lower() == actor.lower()
            and stamp
            and (0 <= (dt(stamp) - opened).total_seconds() <= minutes * 60)
        )

    candidates = [
        r
        for r in payload["reviews"]
        if eligible(r, r.get("submitted_at"))
        and r.get("commit_id") == head
        and r["state"] in ("COMMENTED", "APPROVED", "CHANGES_REQUESTED")
    ]
    if not candidates:
        return None
    first = min(candidates, key=lambda r: (r["submitted_at"], r["id"]))
    comments = [
        c
        for c in payload["inline"]
        if c.get("pull_request_review_id") == first["id"]
        and c["user"]["login"].lower() == actor.lower()
    ]
    return {"review": first, "inline": comments}


def capture(db, name, packet):
    row = getrun(db, name)
    require(row["repo"] and row["pr"], "Open the review PR before capture")
    plan = getplan(db)
    s = plan["scenarios"][row["scenario"]]
    require(
        packet["pr"]["html_url"]
        == f"https://github.com/{row['repo']}/pull/{row['pr']}",
        "Wrong PR",
    )
    verify_pr(packet["pr"], s)
    actor = plan["providers"][row["provider"]]["actor"]
    chosen = first_review(packet, actor, s["head"], plan["window_minutes"])
    if chosen is None:
        return False
    raw = canonical(
        {
            "source": packet["pr"]["html_url"],
            "retrieved_at": packet["retrieved_at"],
            "first_submission": chosen,
            "pr": packet["pr"],
        }
    )
    with db:
        changed = db.execute(
            "UPDATE runs SET raw=?,status='captured' WHERE id=? AND raw IS NULL",
            (raw, name),
        ).rowcount
        if changed:
            event(db, name, "capture", digest(raw))
    return True


def collect(db, name):
    row = getrun(db, name)
    if row["raw"]:
        return True
    require(row["status"] == "open", "Open or resume the attempt first")
    path = f"repos/{row['repo']}/pulls/{row['pr']}"
    packet = {
        "pr": gh("api", path),
        "reviews": pages(path + "/reviews?per_page=100"),
        "inline": pages(path + "/comments?per_page=100"),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }
    return capture(db, name, packet)


def manual(db, name, data):
    """Capture a completed top-level bot response by immutable GitHub comment ID."""
    row = getrun(db, name)
    if row["raw"]:
        return
    require(row["status"] == "open", "Attempt must be open")
    plan = getplan(db)
    s = plan["scenarios"][row["scenario"]]
    provider = plan["providers"][row["provider"]]
    endpoint = f"repos/{row['repo']}"
    pr = gh("api", endpoint + f"/pulls/{row['pr']}")
    verify_pr(pr, s)
    comments = pages(endpoint + f"/issues/{row['pr']}/comments?per_page=100")
    eligible = [
        c
        for c in comments
        if c["user"]["login"].lower() == provider["actor"].lower()
        and 0 <= (dt(c["created_at"]) - dt(pr["created_at"])).total_seconds()
        and (dt(c["updated_at"]) - dt(pr["created_at"])).total_seconds()
        <= plan["window_minutes"] * 60
    ]
    selected = next((c for c in eligible if c["id"] == data["comment_id"]), None)
    require(
        selected and data["completion_evidence"].strip(),
        "Missing verified bot comment or completion evidence",
    )
    raw = canonical(
        {
            "source": pr["html_url"],
            "pr": pr,
            "manual_first_response": selected,
            "completion_evidence": data["completion_evidence"],
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
        }
    )
    with db:
        if db.execute(
            "UPDATE runs SET raw=?,status='captured' WHERE id=? AND raw IS NULL",
            (raw, name),
        ).rowcount:
            event(db, name, "capture-manual", digest(raw))


def comments(raw):
    packet = json.loads(raw)
    if "manual_first_response" in packet:
        inputs = [packet["manual_first_response"]]
    else:
        submission = packet["first_submission"]
        inputs = [submission["review"], *submission["inline"]]
    return [{"body": item["body"] or "", "url": item["html_url"]} for item in inputs]


def grade(db, name, claims):
    if "/" not in name:
        matches = [
            r["id"]
            for r in db.execute("SELECT id,raw FROM runs WHERE raw IS NOT NULL")
            if digest(r["id"] + r["raw"])[:16] == name
        ]
        require(len(matches) == 1, "Unknown or ambiguous blind grading key")
        name = matches[0]
    row = getrun(db, name)
    require(row["raw"], "Missing review")
    scenario = getplan(db)["scenarios"][row["scenario"]]
    docs = comments(row["raw"])
    require(isinstance(claims, list), "Claims must be a list")
    seen = set()
    covered = set()
    for claim in claims:
        idx = claim["comment"]
        require(type(idx) is int and 0 <= idx < len(docs), "Invalid comment index")
        covered.add(idx)
        require(
            claim["kind"] in KINDS
            and claim["reason"].strip()
            and claim["evidence"].strip(),
            "Incomplete verdict",
        )
        if claim["kind"] in ("false", "new-valid", "duplicate"):
            require(str(claim.get("issue", "")).strip(), "Name the underlying issue")
        if claim["kind"] == "hit":
            require(
                claim["issue"] in scenario["expected"] and claim["issue"] not in seen,
                "Invalid or repeated hit",
            )
            seen.add(claim["issue"])
    require(
        all(i in covered or not d["body"].strip() for i, d in enumerate(docs)),
        "Unclassified comment",
    )
    with db:
        event(db, name, "grade", canonical(claims))
        db.execute(
            "UPDATE runs SET grade=?,status='graded' WHERE id=?",
            (canonical(claims), name),
        )


def metrics(rows, scenarios):
    hits = expected = false = extra = 0
    for r in rows:
        claims = json.loads(r["grade"])
        hits += sum(c["kind"] == "hit" for c in claims)
        extra += sum(c["kind"] == "new-valid" for c in claims)
        false += sum(c["kind"] == "false" for c in claims)
        expected += len(scenarios[r["scenario"]]["expected"])
    return {
        "graded": len(rows),
        "hits": hits,
        "expected": expected,
        "false": false,
        "additional_valid": extra,
        "precision": (hits + extra) / (hits + extra + false)
        if hits + extra + false
        else None,
        "recall": hits / expected if expected else None,
        "false_per_review": false / len(rows) if rows else None,
    }


def report(db):
    plan = getplan(db)
    rows = list(db.execute("SELECT * FROM runs ORDER BY provider,scenario,repeat"))
    base = [r for r in rows if r["repeat"] == 1]
    groups = {
        p: {r["scenario"]: r for r in base if r["provider"] == p}
        for p in plan["providers"]
    }
    shared = set.intersection(
        *[{s for s, r in g.items() if r["status"] == "graded"} for g in groups.values()]
    )
    output = {
        "shared_graded": sorted(shared),
        "coverage": {},
        "shared_metrics": {},
        "paired": {},
        "scheduled_repeats": len(rows) - len(base),
        "evidence": [],
    }
    for p, g in groups.items():
        output["coverage"][p] = {s: r["status"] for s, r in g.items()}
        output["shared_metrics"][p] = metrics(
            [g[s] for s in sorted(shared)], plan["scenarios"]
        )
        output.setdefault("evaluation_only", {})[p] = metrics(
            [
                g[s]
                for s in sorted(shared)
                if plan["scenarios"][s].get("phase") != "pilot"
            ],
            plan["scenarios"],
        )
        for pair in plan.get("pairs", []):
            bad, good, issue = pair
            left, right = g[bad], g[good]
            passed = None
            if left["grade"] and right["grade"]:
                caught = any(
                    c["kind"] == "hit" and c["issue"] == issue
                    for c in json.loads(left["grade"])
                )
                alarm = any(
                    c["kind"] == "false" and c.get("issue") == issue
                    for c in json.loads(right["grade"])
                )
                passed = caught and not alarm
            output["paired"].setdefault(p, {})[f"{bad}/{good}"] = passed
    for r in rows:
        if r["raw"]:
            raw = json.loads(r["raw"])
            output["evidence"].append(
                {
                    "run": r["id"],
                    "source": raw["source"],
                    "sha256": digest(r["raw"]),
                    "claims": json.loads(r["grade"]) if r["grade"] else None,
                    "comments": comments(r["raw"]),
                }
            )
    output["run_log"] = [
        {k: r[k] for k in ("id", "status", "note", "repo", "pr")} for r in rows
    ]
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="benchmark.sqlite")
    sub = parser.add_subparsers(dest="op", required=True)
    for op, fields in {
        "init": ["plan"],
        "repeat": ["run"],
        "prepare": ["run", "repo", "checkout"],
        "collect": ["run"],
        "manual": ["run", "file"],
        "grade": ["run", "file"],
        "stop": ["run", "status", "reason"],
        "resume": ["run"],
        "blind": [],
        "report": [],
    }.items():
        cmd = sub.add_parser(op)
        for field in fields:
            cmd.add_argument(field)
    a = parser.parse_args()
    db = connect(a.db)
    if a.op == "init":
        initialize(db, json.loads(Path(a.plan).read_text()))
    elif a.op == "prepare":
        print(prepare(db, a.run, a.repo, a.checkout))
    elif a.op == "collect":
        print("captured" if collect(db, a.run) else "awaiting completed review")
    elif a.op == "manual":
        manual(db, a.run, json.loads(Path(a.file).read_text()))
    elif a.op == "grade":
        grade(db, a.run, json.loads(Path(a.file).read_text()))
    elif a.op == "report":
        print(json.dumps(report(db), indent=2))
    elif a.op == "blind":
        for r in db.execute(
            "SELECT * FROM runs WHERE raw IS NOT NULL ORDER BY hex(randomblob(8))"
        ):
            print(
                json.dumps(
                    {
                        "key": digest(r["id"] + r["raw"])[:16],
                        "scenario": r["scenario"],
                        "comments": [c["body"] for c in comments(r["raw"])],
                    }
                )
            )
    else:
        with db:
            db.execute("BEGIN IMMEDIATE")
            r = getrun(db, a.run)
            if a.op == "repeat":
                number = db.execute(
                    "SELECT max(repeat)+1 FROM runs WHERE provider=? AND scenario=?",
                    (r["provider"], r["scenario"]),
                ).fetchone()[0]
                print(schedule(db, r["provider"], r["scenario"], number))
            elif a.op == "stop":
                require(
                    a.status in STOPS and not r["raw"] and a.reason.strip(),
                    "Invalid stop",
                )
                db.execute(
                    "UPDATE runs SET status=?, note=? WHERE id=?",
                    (a.status, a.reason, a.run),
                )
                event(db, a.run, a.status, a.reason)
            else:
                require(r["status"] in STOPS, "Attempt isn't stopped")
                db.execute(
                    "UPDATE runs SET status=? WHERE id=?",
                    ("open" if r["pr"] else "planned", a.run),
                )
                event(db, a.run, "resume", r["note"])


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        sqlite3.Error,
        subprocess.CalledProcessError,
        KeyError,
        OSError,
    ) as error:
        sys.exit(str(error))
