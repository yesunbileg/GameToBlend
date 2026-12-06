"""Bounded evidence for failed serialized references, not an ownership proof."""

from heapq import nsmallest

from .common import encode

MAX_ISSUES = 32
MAX_CANDIDATES = 12
MAX_CHAIN = 6
MAX_LABEL = 240
MAX_EXTERNAL = 512


def _label(value, limit=MAX_LABEL):
    # Report unusual member names safely without passing raw surrogates to UTF-8 JSON.
    return value[:limit].encode("utf-8", errors="replace").decode("utf-8")


def _file(identity):
    file, *chain = identity[:MAX_CHAIN + 1]
    result = {"file": _label(file), "container_chain": [_label(name) for name in chain]}
    if len(identity) > MAX_CHAIN + 1 or any(len(name) > MAX_LABEL for name in (file, *chain)):
        result["identity_truncated"] = True
    return result


class ReferenceTrace:
    def __init__(self, sources):
        self.sources = sources
        self.records = {}
        self.truncated = False

    def add(self, code, pointer, expected, *, origin=None, relation=None,
            authored=None, candidates=(), actual=None):
        if self.truncated:
            return
        issue = {
            "code": code,
            "pointer": {
                "file_id": getattr(pointer, "m_FileID", None),
                "path_id": str(pointer.m_PathID) if pointer is not None else None,
            },
        }
        origin_record = self._origin(pointer, origin)
        if origin_record:
            issue["origin"] = origin_record
        if relation is not None:
            issue["relation"] = _label(relation)
        if expected is not None:
            issue["expected_class"] = expected
        if authored is not None:
            issue["authored_external"] = _label(authored, MAX_EXTERNAL)
            if len(authored) > MAX_EXTERNAL:
                issue["authored_external_truncated"] = True
        if candidates:
            issue["candidate_count"] = len(candidates)
            identities = nsmallest(MAX_CANDIDATES, (self.sources[item] for item in candidates))
            issue["candidates"] = [_file(identity) for identity in identities]
            if len(candidates) > MAX_CANDIDATES:
                issue["candidates_truncated"] = True
        if actual is not None:
            issue["actual_class"] = actual
        key = encode(issue)
        if key in self.records:
            return
        if len(self.records) == MAX_ISSUES:
            self.truncated = True
            return
        self.records[key] = issue

    def _origin(self, pointer, origin):
        if origin is not None and (identity := self.sources.get(origin.assets_file)):
            return _file(identity) | {"path_id": str(origin.path_id), "class": origin.type.name}
        if identity := self.sources.get(getattr(pointer, "assetsfile", None)):
            return _file(identity)
        return None

    def attach(self, entries, start):
        if not self.records:
            return
        for entry in entries[start:]:
            entry["reference_issues"] = list(self.records.values())
            if self.truncated:
                entry["reference_issues_truncated"] = True
