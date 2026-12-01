import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LCOM = Path(__file__).with_name("lcom.py")


def run(*args):
    return subprocess.run(  # noqa: S603 -- test invokes its own script with argv, no shell.
        [sys.executable, str(LCOM), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def write_mod(tmp, name, funcs):
    target = Path(tmp, name)
    target.write_text("".join(f"def {f}():\n    return {i}\n" for i, f in enumerate(funcs)))
    return target


class TestEmptyScan(unittest.TestCase):
    def test_missing_path_text(self):
        proc = run("/nope")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout, "")
        self.assertIn("no such path", proc.stderr)

    def test_missing_path_json(self):
        proc = run("/nope", "--json")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout, "")
        self.assertIn("no such path", proc.stderr)

    def test_dir_without_source_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "notes.txt").write_text("hello\n")
            proc = run(tmp)
        self.assertEqual(proc.returncode, 3)
        self.assertEqual(proc.stdout, "")
        self.assertIn("No analyzable source files found.", proc.stderr)

    def test_healthy_file_still_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp, "mod.py")
            target.write_text(
                "SHARED = 1\n"
                "def alpha():\n"
                "    return SHARED + 1\n"
                "def beta():\n"
                "    return SHARED + 2\n"
            )
            proc = run(str(target))
        self.assertEqual(proc.returncode, 0)
        self.assertIn("groups=1 [LCOM=", proc.stdout)
        self.assertNotIn("clusters=", proc.stdout)


class TestBoundedOutput(unittest.TestCase):
    def test_summary_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = write_mod(tmp, "mod.py", ["alpha", "beta"])
            proc = run(str(target))
        self.assertEqual(proc.returncode, 0)
        self.assertIn("1 modules, 1 with 2+ groups", proc.stdout)

    def test_top_caps_text_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(3):
                write_mod(tmp, f"mod{i}.py", [f"alpha{i}", f"beta{i}"])
            proc = run(tmp, "--top", "1")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.count("# "), 1)
        self.assertIn("2 more (raise --top)", proc.stdout)
        self.assertIn("3 modules, 3 with 2+ groups", proc.stdout)

    def test_top_caps_json_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            for i in range(3):
                write_mod(tmp, f"mod{i}.py", [f"alpha{i}", f"beta{i}"])
            proc = run(tmp, "--top", "2", "--json")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(len(json.loads(proc.stdout)), 2)

    def test_output_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = write_mod(tmp, "mod.py", ["alpha", "beta"])
            out = Path(tmp, "report.txt")
            proc = run(str(target), "--output", str(out))
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(proc.stdout, "")
            body = out.read_text()
        self.assertIn("1 modules, 1 with 2+ groups", body)


class TestGroupsFirstText(unittest.TestCase):
    def test_split_candidate_leads_with_groups(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = write_mod(tmp, "mod.py", ["alpha", "beta"])
            proc = run(str(target))
        self.assertEqual(proc.returncode, 0)
        self.assertIn("groups=2 [LCOM=", proc.stdout)
        self.assertIn("-> 2 disjoint groups --", proc.stdout)


class TestGroupMembers(unittest.TestCase):
    def test_text_names_members_of_each_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp, "mod.py")
            target.write_text(
                "A = 1\n"
                "B = 2\n"
                "def read_a():\n    return A\n"
                "def write_a():\n    return A\n"
                "def read_b():\n    return B\n"
            )
            proc = run(str(target))
        self.assertEqual(proc.returncode, 0)
        self.assertIn("group 1: read_a, write_a", proc.stdout)
        self.assertIn("group 2: read_b", proc.stdout)

    def test_cohesive_module_lists_no_members(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp, "mod.py")
            target.write_text("S = 1\ndef a():\n    return S\ndef b():\n    return S\n")
            proc = run(str(target))
        self.assertNotIn("group 1:", proc.stdout)

    def test_json_carries_group_members(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = write_mod(tmp, "mod.py", ["alpha", "beta"])
            proc = run(str(target), "--json")
        entry = json.loads(proc.stdout)[0]
        self.assertEqual(entry["groups"], [["alpha"], ["beta"]])


class TestModuleClassLinks(unittest.TestCase):
    def test_functions_sharing_a_module_class_form_one_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp, "mod.py")
            target.write_text(
                "class Entry:\n"
                "    name: str\n"
                "def load():\n    return Entry()\n"
                "def select(entries: list[Entry]):\n    return entries\n"
            )
            proc = run(str(target), "--json")
        entry = next(r for r in json.loads(proc.stdout) if r["kind"] == "file")
        self.assertEqual(entry["clusters"], 1)


class TestLcomFloorQuirk(unittest.TestCase):
    def test_zero_lcom_still_hints_split_on_clusters(self):
        # Three methods share x and one stands alone: P = 3 disjoint pairs,
        # Q = 3 sharing pairs, so the score floors at 0 despite two groups.
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp, "mod.py")
            target.write_text(
                "class Report:\n"
                "    def a(self):\n        return self.x\n"
                "    def b(self):\n        return self.x\n"
                "    def c(self):\n        return self.x\n"
                "    def d(self):\n        return self.y\n"
            )
            proc = run(str(target), "--json")
        self.assertEqual(proc.returncode, 0)
        entry = next(r for r in json.loads(proc.stdout) if r["module"] == "Report")
        self.assertEqual(entry["lcom"], 0)
        self.assertEqual(entry["clusters"], 2)
        self.assertIn("could split", entry["interpretation"])


class TestHelp(unittest.TestCase):
    def test_help_is_short_and_narrow(self):
        proc = run("--help")
        self.assertEqual(proc.returncode, 0)
        lines = proc.stdout.splitlines()
        self.assertLessEqual(len(lines), 25)
        self.assertLessEqual(max(len(line) for line in lines), 100)


if __name__ == "__main__":
    unittest.main()
