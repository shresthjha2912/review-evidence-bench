import copy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import bench

BASE = "1" * 40
HEAD = "2" * 40
URL = "https://github.com/example/isolated/pull/1"
ACTOR = "reviewer[bot]"
STAMP = "2026-12-01T10:00:00Z"


def scenario(expected):
    return {
        "base": BASE,
        "head": HEAD,
        "title": "A change",
        "body": "Check this change",
        "expected": expected,
    }


def packet():
    def item(i, body, at):
        return {
            "id": i,
            "body": body,
            "submitted_at": at,
            "user": {"login": ACTOR},
            "commit_id": HEAD,
            "state": "COMMENTED",
            "html_url": URL + "#review-" + str(i),
        }

    return {
        "pr": {
            "created_at": STAMP,
            "base": {"sha": BASE},
            "head": {"sha": HEAD},
            "html_url": URL,
            "title": "A change",
            "body": "Check this change",
        },
        "reviews": [
            item(2, "later", "2026-12-01T10:20:00Z"),
            item(1, "first", "2026-12-01T10:10:00Z"),
        ],
        "inline": [],
        "retrieved_at": STAMP,
    }


def claim(kind):
    return {
        "comment": 0,
        "kind": kind,
        "issue": "queue",
        "reason": "fixture reason",
        "evidence": "fixture assertion",
    }


class BenchTests(unittest.TestCase):
    def setUp(self):
        self.db = bench.connect(":memory:")
        self.plan = {
            "providers": {"alpha": {"actor": ACTOR}, "beta": {"actor": ACTOR}},
            "scenarios": {"bad": scenario(["queue"]), "good": scenario([])},
            "pairs": [["bad", "good", "queue"]],
            "window_minutes": 60,
        }
        bench.initialize(self.db, self.plan)

    def tearDown(self):
        self.db.close()

    def opened(self, name):
        repo = "example/" + name.replace("/", "-")
        with self.db:
            self.db.execute(
                "UPDATE runs SET repo=?,pr=1,status='open' WHERE id=?", (repo, name)
            )
        p = packet()
        p["pr"]["html_url"] = "https://github.com/" + repo + "/pull/1"
        return p

    def record(self, name, kind):
        bench.capture(self.db, name, self.opened(name))
        bench.grade(self.db, name, [claim(kind)])

    def test_lock_and_resume(self):
        bench.initialize(self.db, self.plan)
        self.assertEqual(self.db.execute("SELECT count(*) FROM runs").fetchone()[0], 4)
        self.plan["window_minutes"] = 45
        with self.assertRaises(ValueError):
            bench.initialize(self.db, self.plan)

    def test_earliest_submission_and_idempotence(self):
        n = "alpha/bad/1"
        p = self.opened(n)
        bench.capture(self.db, n, p)
        first = bench.getrun(self.db, n)["raw"]
        p["reviews"][1]["body"] = "edited"
        bench.capture(self.db, n, p)
        self.assertEqual(first, bench.getrun(self.db, n)["raw"])
        self.assertEqual(bench.comments(first)[0]["body"], "first")

    def test_filter_wrong_actor_revision_and_window(self):
        p = packet()
        for field, value in (
            ("user", {"login": "human"}),
            ("commit_id", BASE),
            ("state", "PENDING"),
            ("submitted_at", "2026-12-01T11:01:00Z"),
        ):
            with self.subTest(field=field):
                trial = copy.deepcopy(p)
                for r in trial["reviews"]:
                    r[field] = value
                self.assertIsNone(bench.first_review(trial, ACTOR, HEAD, 60))

    def test_inline_belongs_to_first_review(self):
        p = packet()
        p["inline"] = [
            {"pull_request_review_id": i, "user": {"login": ACTOR}, "id": i}
            for i in (1, 2)
        ]
        self.assertEqual(
            [c["id"] for c in bench.first_review(p, ACTOR, HEAD, 60)["inline"]], [1]
        )

    def test_drift_rejected(self):
        n = "alpha/bad/1"
        for change in ("title", "body", "head", "html_url"):
            p = self.opened(n)
            p["pr"][change] = {"sha": BASE} if change == "head" else "changed"
            with self.assertRaises(ValueError):
                bench.capture(self.db, n, p)

    def test_quiet_completed_review(self):
        n = "alpha/bad/1"
        p = self.opened(n)
        p["reviews"][1]["body"] = ""
        bench.capture(self.db, n, p)
        bench.grade(self.db, n, [])
        m = bench.metrics([bench.getrun(self.db, n)], self.plan["scenarios"])
        self.assertEqual(m["recall"], 0)
        self.assertIsNone(m["precision"])

    def test_blind_grading_and_audit(self):
        n = "alpha/bad/1"
        bench.capture(self.db, n, self.opened(n))
        key = bench.digest(n + bench.getrun(self.db, n)["raw"])[:16]
        bench.grade(self.db, key, [claim("hit")])
        with self.assertRaises(ValueError):
            bench.grade(self.db, key, [claim("hit"), claim("hit")])
        with self.assertRaises(ValueError):
            bench.grade(self.db, key, [])
        self.assertEqual(
            self.db.execute(
                "SELECT count(*) FROM events WHERE action='grade'"
            ).fetchone()[0],
            1,
        )

    def test_paired_and_shared_denominators(self):
        self.record("alpha/bad/1", "hit")
        self.record("alpha/good/1", "false")
        self.record("beta/bad/1", "hit")
        r = bench.report(self.db)
        self.assertFalse(r["paired"]["alpha"]["bad/good"])
        self.assertIsNone(r["paired"]["beta"]["bad/good"])
        self.assertEqual(r["shared_graded"], ["bad"])
        self.record("beta/good/1", "irrelevant")
        r = bench.report(self.db)
        self.assertTrue(r["paired"]["beta"]["bad/good"])
        self.assertEqual(r["shared_metrics"]["alpha"]["precision"], 0.5)

    def test_public_review_repo_refused(self):
        with patch.object(bench, "gh", return_value={"private": False}):
            with self.assertRaisesRegex(ValueError, "private"):
                bench.prepare(self.db, "alpha/bad/1", "example/public", ".")

    def test_prepare_git_transport_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            bare = root / "remote.git"
            bench.git("init", "-q", str(src))
            bench.git("init", "--bare", "-q", str(bare))
            for i in range(2):
                (src / "sample").write_text(str(i))
                bench.git("add", "sample", cwd=src)
                bench.git(
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=test@example.invalid",
                    "commit",
                    "-qm",
                    "fixture",
                    cwd=src,
                )
            sc = self.plan["scenarios"]["bad"]
            sc["base"] = bench.git("rev-parse", "HEAD~", cwd=src)
            sc["head"] = bench.git("rev-parse", "HEAD", cwd=src)
            db = bench.connect(":memory:")
            bench.initialize(db, self.plan)
            pr = {
                "base": {"sha": sc["base"]},
                "head": {"sha": sc["head"]},
                "title": sc["title"],
                "body": sc["body"],
                "number": 1,
            }

            def github(*args):
                if len(args) == 2 and args[1] == "repos/example/demo":
                    return {"private": True}
                if "?state=all" in args[1]:
                    return []
                return pr

            env = {
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": f"url.{bare}.insteadOf",
                "GIT_CONFIG_VALUE_0": "https://github.com/example/demo.git",
            }
            with (
                patch.dict(os.environ, env),
                patch.object(bench, "gh", side_effect=github),
            ):
                self.assertEqual(
                    bench.prepare(db, "alpha/bad/1", "example/demo", src), 1
                )
                self.assertEqual(
                    bench.prepare(db, "alpha/bad/1", "example/demo", src), 1
                )
            self.assertEqual(bench.git("rev-parse", "proposal", cwd=bare), sc["head"])
            db.close()
