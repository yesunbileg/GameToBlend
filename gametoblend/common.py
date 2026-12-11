import hashlib
import json
import re
from pathlib import Path

_MODEL_CATEGORIES = ("Characters", "Animals", "Objects", "Buildings", "Environments", "Nature", "VFX")
SORTABLE_3D_CATEGORIES = (*_MODEL_CATEGORIES, "Unsorted")
CATEGORIES = (*_MODEL_CATEGORIES, "Textures", "Audio", "UI", "Fonts", "Unsorted")

CATEGORY_TERMS = {
    "Characters": {"character", "characters", "npc", "npcs", "humanoid", "humanoids", "дүр", "дүрүүд"},
    "Animals": {
        "animal", "animals", "creature", "creatures", "wildlife", "pets", "амьтан", "амьтад",
        "bird", "birds", "chicken", "chickens", "rooster", "hen", "duck", "ducks", "goose", "geese",
        "sparrow", "eagle", "owl", "pigeon", "crow", "parrot", "penguin",
        "fish", "fishes", "salmon", "trout", "tuna", "carp", "shark", "goldfish", "clownfish", "seahorse",
        "cat", "cats", "kitten", "dog", "dogs", "puppy", "horse", "horses", "pony",
        "cow", "cows", "bull", "sheep", "goat", "goats", "pig", "pigs", "rabbit", "rabbits",
        "deer", "wolf", "wolves", "fox", "bear", "lion", "tiger", "elephant", "frog", "snake", "turtle",
    },
    "Objects": {
        "object", "objects", "prop", "props", "furniture", "door", "doors", "chair", "chairs",
        "table", "tables", "bench", "benches", "desk", "desks", "lamp", "lamps", "crate", "crates",
        "barrel", "barrels", "bottle", "bottles", "bucket", "buckets", "shelf", "shelves",
        "cabinet", "cabinets", "book", "books", "clock", "clocks", "container", "containers",
    },
    "Buildings": {"building", "buildings", "house", "houses", "architecture", "барилга", "байшин"},
    "Environments": {"scene", "scenes", "environment", "environments", "level", "levels", "орчин"},
    "Nature": {"nature", "plant", "plants", "vegetation", "tree", "trees", "ургамал", "мод"},
    "VFX": {"vfx", "effect", "effects", "particle", "particles", "эффект"},
}
# Directory names are structural evidence, not arbitrary words in a path.
_DIRECTORY_CATEGORIES = {
    term: group
    for group, terms in {
        "Characters": {"character", "characters", "npc", "npcs", "humanoids", "дүр", "дүрүүд"},
        "Animals": {"animal", "animals", "bird", "birds", "fish", "fishes", "pets", "wildlife",
                    "creatures", "амьтан", "амьтад"},
        "Objects": {"object", "objects", "prop", "props", "furniture"},
        "Buildings": {"building", "buildings", "architecture", "houses", "барилга", "байшин"},
        "Environments": {"environment", "environments", "scene", "scenes", "levels", "орчин"},
        "Nature": {"nature", "plant", "plants", "vegetation", "trees", "ургамал", "мод"},
        "VFX": {"vfx", "effects", "particles", "visualeffects", "visual effects", "эффект"},
    }.items()
    for term in terms
}
_NAME_BOUNDARY = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_NAME_WORD = re.compile(r"[^\W\d_]+")


class Hold(ValueError):
    """Required source information is missing or outside the supported formats."""


def classify_asset(name, paths=(), *, override=None):
    """Classify a 3D asset, recording which authored evidence determined it."""
    if override is not None:
        if override not in SORTABLE_3D_CATEGORIES:
            raise ValueError(f"Invalid 3D asset category override: {override!r}")
        return override, "override"

    if isinstance(paths, (str, Path)):
        paths = (paths,)
    path_categories = set()
    for path in paths:
        parts = [part.casefold() for part in str(path).replace("\\", "/").split("/") if part and part != "."]
        if ".." in parts:
            continue
        # Ignore the filename. Only the nearest recognizable directory in
        # each alias speaks for that alias, and aliases must agree.
        match = next((_DIRECTORY_CATEGORIES[part] for part in reversed(parts[:-1])
                      if part in _DIRECTORY_CATEGORIES), None)
        if match:
            path_categories.add(match)
    if path_categories:
        if len(path_categories) == 1:
            return next(iter(path_categories)), "source_path"
        return "Unsorted", "unsorted"

    words = set(_NAME_WORD.findall(_NAME_BOUNDARY.sub(" ", name).casefold()))
    name_categories = {group for group, terms in CATEGORY_TERMS.items() if words & terms}
    if len(name_categories) == 1:
        return next(iter(name_categories)), "name"
    return "Unsorted", "unsorted"


def category(name):
    return classify_asset(name)[0]


def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def dump(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def data_hash(data):
    return hashlib.sha256(encode(data).encode()).hexdigest()


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def safe_name(value):
    # Keep space for both the stable ID and filesystem component byte limits.
    cleaned = re.sub(r"[\\/:*?\"<>|\x00-\x1f]", "_", value).strip(" .")
    return cleaned.encode("utf-8", errors="replace")[:110].decode("utf-8", errors="ignore") or "Asset"


def artifact(staging, relative):
    candidate = staging / relative
    if candidate.is_symlink() or not candidate.is_file() or not candidate.resolve().is_relative_to(staging.resolve()):
        raise Hold(f"Invalid staged artifact: {relative}")
    return candidate


def error_text(error):
    return f"{type(error).__name__}: {error}"[:900]


def contained_path(root, path):
    root = Path(root).resolve()
    path = Path(path).resolve()
    return path == root or path.is_relative_to(root)
