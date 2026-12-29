"""Create a source-only review archive from trusted, stationary local trees."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import tarfile

MANIFEST = Path(__file__).with_name("files.json")


def read_file(root, relative, expected):
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError(f"Symlink at {path}")
    if expected is None:
        if path.exists():
            raise ValueError(f"New file already exists at {path}")
        return
    if not path.is_file():
        raise ValueError(f"Missing regular file {path}")
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != expected:
        raise ValueError(f"Unexpected content at {path}")
    if path.suffix == ".py":
        compile(content, str(relative), "exec")
    return content


def prepare(backend, web, candidate_backend, candidate_web, output):
    roots = {"backend": (backend, candidate_backend), "web": (web, candidate_web)}
    for pair in roots.values():
        for root in pair:
            if root.is_symlink() or not root.is_dir():
                raise ValueError(f"Invalid root {root}")
            if output.resolve().is_relative_to(root.resolve()):
                raise ValueError("Output must be outside all inputs")
    files = json.loads(MANIFEST.read_text())
    if len(files) != 14:
        raise ValueError("Incomplete manifest")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, (before, after) in sorted(files.items()):
            path = Path(name)
            if path.is_absolute() or ".." in path.parts or str(path) != name:
                raise ValueError("Unsafe path")
            base, candidate = roots[path.parts[0]]
            relative = Path(*path.parts[1:])
            read_file(base, relative, before)
            data = read_file(candidate, relative, after)
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    payload = buffer.getvalue()
    with output.open("xb") as stream:
        stream.write(payload)
    print(hashlib.sha256(payload).hexdigest(), output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("backend", "web", "candidate_backend", "candidate_web", "output"):
        parser.add_argument(key, type=Path)
    prepare(**vars(parser.parse_args()))
