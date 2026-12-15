"""Optional, offline, pinned fixture adapter. No game data is distributed.

Input: the eight original, ID-named CRN payloads in the Crunch/ directory
from convert-preview or the ignored census test. Output: raw BC blocks in
original mip order, named by compressed input digest. Unknown inputs/ABIs
do not enter the native codec.
The regular Rust converter never loads external code or invokes this helper.
"""

import argparse
import ctypes as c
import hashlib
import json
import sys
from importlib.util import find_spec
from pathlib import Path

# Only this locally exercised Linux x86_64 wheel exports the checked symbols
# here. On other builds provide independently decoded SHA-matching .blocks.
EXTENSION_SHA256 = "372833805f4053d28618fdd806e35dfa5236cc287217a25e33281cee8ccb835e"
FIXTURES = Path(__file__).resolve().parents[2] / "docs" / "texture-crunch-v1.json"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verified_input(root, name, sha):
    path = root / name
    require(
        path.is_file() and not path.is_symlink() and path.stat().st_size < 1 << 20,
        "invalid CRN path or size",
    )
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == sha, "unverified Unity Crunch payload")
    return data


class Oracle:
    """Bind the Unity Crunch public decoder API exported by the pinned wheel.

    The Python-level unpack_unity_crunch() exposes only level zero; we need
    all 22 levels across these eight textures. The caller owns each buffer.
    """

    def __init__(self):
        require(sys.flags.isolated, "run this optional tool with python -I")
        spec = find_spec("texture2ddecoder")
        require(
            spec is not None and spec.origin,
            "install the optional pinned wheel offline",
        )
        extensions = list(Path(spec.origin).parent.glob("_texture2ddecoder*.so"))
        require(
            len(extensions) == 1
            and not extensions[0].is_symlink()
            and hashlib.sha256(extensions[0].read_bytes()).hexdigest()
            == EXTENSION_SHA256,
            "unsupported decoder ABI",
        )
        import texture2ddecoder as codec
        from texture2ddecoder import _texture2ddecoder as native

        require(
            codec.__version__ == "1.0.6"
            and hashlib.sha256(Path(native.__file__).read_bytes()).hexdigest()
            == EXTENSION_SHA256,
            "unsupported decoder ABI",
        )
        self.base = codec.unpack_unity_crunch
        library = c.CDLL(native.__file__)

        def bind(name, result, *args):
            fn = getattr(library, "_ZN9unitycrnd" + name)
            fn.restype, fn.argtypes = result, args
            return fn

        ptr, uint = c.c_void_p, c.c_uint32
        self.validate = bind(
            "18crnd_validate_fileEPKvjPNS_13crn_file_infoE", c.c_bool, ptr, uint, ptr
        )
        self.begin = bind("17crnd_unpack_beginEPKvj", ptr, ptr, uint)
        self.unpack = bind(
            "17crnd_unpack_levelEPvPS0_jjj",
            c.c_bool,
            ptr,
            c.POINTER(ptr),
            uint,
            uint,
            uint,
        )
        self.end = bind("15crnd_unpack_endEPv", c.c_bool, ptr)

    def decode(self, data, fixture):
        require(self.validate(data, len(data), None), "CRN header or payload checksum")
        ctx = self.begin(data, len(data))
        require(ctx, "cannot initialize Crunch")
        levels = []
        try:
            for n in range(fixture["mip_count"]):
                w, h = max(1, fixture["width"] >> n), max(1, fixture["height"] >> n)
                pitch = ((w + 3) // 4) * (8 if fixture["format"] == 28 else 16)
                length = pitch * ((h + 3) // 4)
                buf = c.create_string_buffer(length)
                require(
                    self.unpack(
                        ctx, c.byref(c.cast(buf, c.c_void_p)), length, pitch, n
                    ),
                    f"cannot decode mip {n}",
                )
                if n == 0:
                    require(buf.raw == self.base(data), "public base decoder mismatch")
                levels.append(buf.raw)
        finally:
            require(self.end(ctx), "failed to release Crunch")
        blocks = b"".join(levels)
        require(
            hashlib.sha256(blocks).hexdigest() == fixture["blocks_sha256"],
            "decoded mip chain hash mismatch",
        )
        return blocks


def prepare(root, output):
    fixtures = json.loads(FIXTURES.read_text())
    require(len(fixtures) == 8, "expected original fixture ledger")
    require(root.is_dir() and not root.is_symlink(), "invalid input")
    inputs = [
        (sha, fixture, verified_input(root, fixture["filename"], sha))
        for sha, fixture in fixtures.items()
    ]
    oracle = Oracle()
    blocks = [(sha, oracle.decode(data, fixture)) for sha, fixture, data in inputs]
    output.mkdir(mode=0o700)
    for sha, data in blocks:
        with (output / (sha + ".blocks")).open("xb") as stream:
            stream.write(data)
    print(
        json.dumps(
            {
                "textures": len(blocks),
                "bytes": sum(len(b) for _, b in blocks),
                "mips": sum(f["mip_count"] for f in fixtures.values()),
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("crn", type=Path)
    parser.add_argument("output", type=Path)
    arguments = parser.parse_args()
    prepare(arguments.crn, arguments.output)
