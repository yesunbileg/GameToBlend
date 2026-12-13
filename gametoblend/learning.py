import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from zlib import compress, decompress

from .common import data_hash, encode, read

METHODS = read(Path(__file__).with_name("skills.json"))


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Experience:
    """Records proven outcomes. Recipe ranking cannot add or execute new code."""
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS qualifications (
                    method TEXT NOT NULL,
                    revision TEXT NOT NULL,
                    toolchain TEXT NOT NULL,
                    tested_at TEXT NOT NULL,
                    evidence TEXT NOT NULL,
                    PRIMARY KEY (method, revision, toolchain)
                );
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    engine TEXT NOT NULL,
                    library TEXT NOT NULL,
                    profile TEXT NOT NULL,
                    finished_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS attempts (
                    run_id TEXT NOT NULL,
                    asset_id TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    method TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    PRIMARY KEY (run_id, asset_id, method)
                );
                CREATE TABLE IF NOT EXISTS publication (
                    run_id TEXT NOT NULL,
                    asset_id TEXT NOT NULL,
                    disposition TEXT NOT NULL,
                    evidence TEXT NOT NULL,
                    PRIMARY KEY (run_id, asset_id)
                );
                CREATE TABLE IF NOT EXISTS creator_reviews (
                    sequence INTEGER PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    asset_id TEXT NOT NULL,
                    artifact_sha256 TEXT NOT NULL,
                    decision TEXT NOT NULL CHECK (decision IN ('accept', 'reject')),
                    publication TEXT NOT NULL CHECK (publication IN ('READY', 'PREVIEW')),
                    reviewed_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reuse (
                    scope TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    value TEXT NOT NULL,
                    touched TEXT NOT NULL,
                    PRIMARY KEY (scope, fingerprint)
                );
                CREATE INDEX IF NOT EXISTS attempt_rank
                    ON attempts (fingerprint, method);
            """)

    def connect(self):
        return sqlite3.connect(self.path, timeout=15)

    def cached(self, scope, key):
        with closing(self.connect()) as db:
            row = db.execute("SELECT value FROM reuse WHERE scope = ? AND fingerprint = ?", (scope, key)).fetchone()
        if row is None:
            return None
        value, = row
        return json.loads(decompress(value) if isinstance(value, bytes) else value)

    def remember(self, scope, key, value):
        content = encode(value)
        if scope == "source-index":
            content = compress(content.encode("utf-8"), level=1)
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO reuse VALUES (?, ?, ?, ?)", (scope, key, content, now()))
            # Keep bounded history per cache type, independent of conversion evidence.
            db.execute("""DELETE FROM reuse WHERE scope = ? AND fingerprint IN (
                SELECT fingerprint FROM reuse WHERE scope = ? ORDER BY touched DESC, rowid DESC LIMIT -1 OFFSET ?
            )""", (scope, scope, 4 if scope == "source-index" else 128))

    def qualify(self, toolchain, revision, evidence):
        with closing(self.connect()) as db, db:
            db.executemany(
                "INSERT OR REPLACE INTO qualifications VALUES (?, ?, ?, ?, ?)",
                [(method, revision, toolchain, now(), encode(result)) for method, result in evidence.items()],
            )

    def compatible(self, fingerprint, toolchain, revision, *, qualified_only=True):
        with closing(self.connect()) as db, db:
            qualified = {method for (method,) in db.execute(
                "SELECT method FROM qualifications WHERE toolchain = ? AND revision = ?", (toolchain, revision)
            )}
            scores = {
                method: (passes, failures) for method, passes, failures in db.execute(
                    """SELECT method, SUM(outcome = 'PASS'), SUM(outcome = 'FAIL')
                       FROM attempts WHERE fingerprint = ? GROUP BY method""",
                    (fingerprint,),
                )
            }
        allowed = [method for method, settings in METHODS.items()
                   if settings["baseline"] or method in qualified or not qualified_only]
        return sorted(allowed, key=lambda m: (-(scores.get(m, (0, 0))[0] - scores.get(m, (0, 0))[1]),
                                              not METHODS[m]["baseline"], m))

    def record(self, run_id, index, path, attempts):
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO runs VALUES (?, ?, ?, ?, ?)",
                       (run_id, index["engine"], str(path), encode(index["profile"]), now()))
            db.executemany("INSERT INTO attempts VALUES (?, ?, ?, ?, ?, ?)", attempts)
            db.executemany("INSERT INTO publication VALUES (?, ?, ?, ?)", [
                (run_id, entry["id"], entry["status"], encode({
                    "checks": entry.get("qa", []), "timings": entry.get("timings", {}),
                    "artifact_sha256": entry.get("sha256") if entry["status"] in {"READY", "PREVIEW"} else None,
                    "reasons": entry.get("reasons", []),
                    "shader_approximations": entry.get("material_approximations", []),
                }))
                for entry in index.get("entries", []) if entry.get("variant")
            ])

    def record_creator_review(self, run_id, asset_id, artifact_sha256, decision):
        """Add an explicit review; never change publication status or recipe rankings."""
        if not isinstance(artifact_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", artifact_sha256):
            raise ValueError("Provide the exact lowercase Blender artifact SHA-256")
        if decision not in ("accept", "reject"):
            raise ValueError("Creator review decision must be accept or reject")
        with closing(self.connect()) as db, db:
            row = db.execute(
                "SELECT disposition, evidence FROM publication WHERE run_id = ? AND asset_id = ?",
                (run_id, asset_id),
            ).fetchone()
            recorded = json.loads(row[1]) if row and row[0] in {"READY", "PREVIEW"} else None
            if not isinstance(recorded, dict) or recorded.get("artifact_sha256") != artifact_sha256:
                raise ValueError("No matching recorded verified Blender publication; use the run's artifact SHA-256")
            result = {"run_id": run_id, "asset_id": asset_id, "artifact_sha256": artifact_sha256,
                      "decision": decision, "publication": row[0], "reviewed_at": now()}
            db.execute(
                """INSERT INTO creator_reviews
                   (run_id, asset_id, artifact_sha256, decision, publication, reviewed_at)
                   VALUES (:run_id, :asset_id, :artifact_sha256, :decision, :publication, :reviewed_at)""", result,
            )
        return result

    def inspect(self):
        with closing(self.connect()) as db, db:
            return {
                "runs": db.execute("SELECT COUNT(*) FROM runs").fetchone()[0],
                "qualifications": [
                    {"method": method, "revision": rev, "toolchain": toolchain, "tested_at": ts, "evidence": json.loads(evidence)}
                    for method, rev, toolchain, ts, evidence in db.execute(
                        "SELECT method, revision, toolchain, tested_at, evidence FROM qualifications ORDER BY method"
                    )
                ],
                "publication_outcomes": dict(db.execute(
                    "SELECT disposition, COUNT(*) FROM publication GROUP BY disposition ORDER BY disposition"
                )),
                "creator_reviews": [
                    {"run_id": run_id, "asset_id": asset_id, "artifact_sha256": digest,
                     "decision": decision, "publication": publication, "reviewed_at": timestamp}
                    for run_id, asset_id, digest, decision, publication, timestamp in db.execute(
                        """SELECT run_id, asset_id, artifact_sha256, decision, publication, reviewed_at
                           FROM creator_reviews ORDER BY sequence"""
                    )
                ],
                "outcomes": [
                    {"method": method, "outcome": outcome, "count": count} for method, outcome, count in db.execute(
                        "SELECT method, outcome, COUNT(*) FROM attempts GROUP BY method, outcome ORDER BY method, outcome"
                    )
                ],
            }


def fingerprint(features, toolchain, revision):
    return data_hash([features, toolchain, revision])
