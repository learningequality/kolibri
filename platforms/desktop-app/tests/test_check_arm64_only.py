import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_arm64_only.sh"
EXECUTABLE = "Kolibri-0.0.0"


class TestCheckArm64Only(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = Path(tmp.name, "Kolibri.app")
        self.executable = self.app / "Contents" / "MacOS" / EXECUTABLE
        self.so = self.app / "Contents" / "Frameworks" / "_cffi_backend.so"
        self.dylib = self.app / "Contents" / "Frameworks" / "libwx.dylib"
        for path in (self.executable, self.so, self.dylib):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

        bin_dir = Path(tmp.name, "bin")
        bin_dir.mkdir()
        self.archs = Path(tmp.name, "archs")
        self.archs.mkdir()
        lipo = bin_dir / "lipo"
        lipo.write_text(
            "#!/bin/sh\n"
            'if [ ! -e "$2" ]; then\n'
            '  echo "fatal error: lipo: can\'t open input file: $2" >&2\n'
            "  exit 1\n"
            "fi\n"
            f'override="{self.archs}/$(basename "$2")"\n'
            'if [ -f "$override.fail" ]; then\n'
            '  echo "fatal error: lipo: can\'t figure out the architecture type of: $2" >&2\n'
            "  exit 1\n"
            "fi\n"
            'if [ -f "$override" ]; then cat "$override"; else echo arm64; fi\n'
        )
        lipo.chmod(0o755)
        path = patch.dict(
            os.environ, {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
        )
        path.start()
        self.addCleanup(path.stop)

    def run_check(self, executable=EXECUTABLE):
        return subprocess.run(
            ["bash", str(SCRIPT), str(self.app), executable],
            capture_output=True,
            text=True,
        )

    def test_all_arm64_passes(self):
        result = self.run_check()

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_universal_dylib_fails_and_names_it(self):
        Path(self.archs, self.dylib.name).write_text("x86_64 arm64\n")

        result = self.run_check()

        self.assertEqual(result.returncode, 1)
        self.assertIn(str(self.dylib), result.stdout + result.stderr)
        self.assertNotIn(str(self.so), result.stdout + result.stderr)

    def test_non_mach_o_so_fails_and_names_it(self):
        Path(self.archs, f"{self.so.name}.fail").touch()

        result = self.run_check()

        self.assertEqual(result.returncode, 1)
        self.assertIn(str(self.so), result.stdout + result.stderr)

    def test_no_extension_modules_fails(self):
        self.so.unlink()
        self.dylib.unlink()

        result = self.run_check()

        self.assertEqual(result.returncode, 1)

    def test_missing_executable_fails_and_names_it(self):
        result = self.run_check("Kolibri-missing")

        self.assertEqual(result.returncode, 1)
        self.assertIn("Kolibri-missing", result.stdout + result.stderr)
