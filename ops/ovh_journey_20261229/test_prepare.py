"""Run against the four source directories described in README.md."""
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from prepare import MANIFEST, prepare

roots = list(map(Path, sys.argv[1:5]))


class Preparation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "out.tar"
        self.inputs = [self.root / str(i) for i in range(4)]
        self.files = json.loads(MANIFEST.read_text())
        for name, hashes in self.files.items():
            area, rel = name.split("/", 1)
            for i, digest in enumerate(hashes):
                index = 2 * i + int(area == "web")
                if digest:
                    dest = self.inputs[index] / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes((roots[index] / rel).read_bytes())
        self.existing = Path("apps/trips/consumers.py")

    def reject(self):
        with self.assertRaises(ValueError):
            prepare(*self.inputs, self.out)
        self.assertFalse(self.out.exists())

    def test_archive(self):
        (self.inputs[3] / "package.json").write_text("excluded")
        prepare(*self.inputs, self.out)
        with tarfile.open(self.out) as archive:
            self.assertEqual(archive.getnames(), sorted(self.files))
            for name in archive.getnames():
                area, rel = name.split("/", 1)
                self.assertEqual(archive.extractfile(name).read(),
                                 (self.inputs[2 + int(area == "web")] / rel).read_bytes())
        second = self.root / "second.tar"
        prepare(*self.inputs, second)
        self.assertEqual(second.read_bytes(), self.out.read_bytes())

    def test_baseline_drift(self):
        (self.inputs[0] / self.existing).write_text("edited")
        self.reject()

    def test_web_change(self):
        (self.inputs[3] / "src/hooks/use-trip-tracking.ts").write_text("edited")
        self.reject()

    def test_collision(self):
        (self.inputs[0] / "apps/accounts/driver_session.py").touch()
        self.reject()

    def test_link(self):
        path = self.inputs[2] / self.existing
        copy = path.rename(self.root / "copy")
        path.symlink_to(copy)
        self.reject()

    def test_no_overwrite(self):
        self.out.write_text("keep")
        with self.assertRaises(FileExistsError):
            prepare(*self.inputs, self.out)
        self.assertEqual(self.out.read_text(), "keep")

    def test_output_inside_base(self):
        self.out = self.inputs[0] / "archive"
        self.reject()


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
