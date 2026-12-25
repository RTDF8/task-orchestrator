"""Offline installer smoke tests. Uses only synthetic, isolated profiles."""
import os
import runpy
from pathlib import Path
import tempfile
import sys
import subprocess
import unittest

KIT=Path(__file__).resolve().parents[1]
RULE=b'<!-- task-orchestrator:begin -->'


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home=Path(self.temp.name)/"test profile"
        self.home.mkdir()
        self.primary=self.home/"AGENTS.md"
        self.override=self.home/"AGENTS.override.md"
        self.helper=self.home/"skills/task-orchestrator/scripts/activate.py"

    def run_installer(self,*args,ok=True,helper=False):
        script=self.helper if helper else KIT/"install.py"
        flags=[] if helper else ["--core-only"]
        env=dict(os.environ,CODEX_HOME=str(self.home))
        result=subprocess.run([sys.executable,"-I","-B",str(script),*flags,*args],
                              env=env,capture_output=True,timeout=30)
        self.assertEqual(result.returncode==0,ok,result.stderr[-300:])

    def test_install_again(self):
        self.run_installer()
        self.run_installer()
        self.assertTrue(self.helper.is_file())
        self.assertEqual(self.primary.read_bytes().count(RULE),1)
        self.assertIn(b"$task-orchestrator",self.primary.read_bytes())
        self.assertFalse((self.home/"skill-backups").exists())

    def test_preserve_restore(self):
        for original in (b"Team rules",b"Line 1\r\nLine 2\r\n",b"\xef\xbb\xbf# Team\n",b""):
            self.primary.write_bytes(original)
            self.run_installer()
            edited=self.primary.read_bytes()
            self.assertTrue(edited.startswith(original))
            self.assertEqual(edited.count(RULE),1)
            self.assertTrue(any(f.read_bytes()==original for f in (self.home/"skill-backups").rglob("*.bak")))
            self.run_installer("--remove-rule")
            self.assertEqual(self.primary.read_bytes(),original)

    def test_original_global_rule(self):
        activation = runpy.run_path(str(KIT / "task-orchestrator/scripts/activate.py"))
        original = b"# Personal instructions\r\n"
        data = original + b"\r\n" + activation["LEGACY_BLOCK"].replace(b"\n", b"\r\n")
        self.primary.write_bytes(data)
        self.run_installer()
        migrated = original + b"\r\n" + activation["RU_BLOCK"].replace(b"\n", b"\r\n")
        self.assertEqual(self.primary.read_bytes(), migrated)
        self.run_installer("--remove-rule")
        self.assertEqual(self.primary.read_bytes(), original)

    def test_upgrade_v30_rule_preserves_surrounding_bytes_and_is_idempotent(self):
        activation = runpy.run_path(str(KIT / "task-orchestrator/scripts/activate.py"))
        for nl in (b"\n", b"\r\n"):
            def wrapped(key):
                return b"\xef\xbb\xbf# before\n\n" + activation[key].replace(b"\n", nl) + b"\n# after"
            self.primary.write_bytes(wrapped("V30_BLOCK"))
            self.run_installer()
            self.assertEqual(self.primary.read_bytes(), wrapped("BLOCK"))
            self.assertEqual(activation["prepare"](self.home.resolve()), [])

    def test_update_preserves_previous_skill(self):
        self.run_installer()
        path = self.helper.parents[1] / "SKILL.md"
        path.write_bytes(b"custom skill")
        self.run_installer(ok=False)
        self.assertEqual(path.read_bytes(), b"custom skill")
        self.run_installer("--update")
        self.assertEqual(path.read_bytes(), (KIT/"task-orchestrator/SKILL.md").read_bytes())
        self.assertTrue(any(f.read_bytes() == b"custom skill"
                            for f in (self.home/"skill-backups").rglob("SKILL.md")))

    def test_override(self):
        self.primary.write_bytes(b"global")
        self.override.write_bytes(b"override\n")
        self.run_installer()
        self.assertEqual(self.primary.read_bytes(),b"global")
        self.assertEqual(self.override.read_bytes().count(RULE),1)
        self.run_installer("--remove",helper=True)
        self.assertEqual(self.override.read_bytes(),b"override\n")

    def test_explicit_opt_out_and_github(self):
        self.run_installer("--no-global-rule")
        self.assertFalse(self.primary.exists())
        self.run_installer(helper=True)
        self.run_installer(helper=True)
        self.assertEqual(self.primary.read_bytes().count(RULE),1)
        self.run_installer("--remove-rule")
        self.assertEqual(self.primary.read_bytes(),b"")

    def test_edited_or_unreadable_is_preserved(self):
        for bad in (b'# Rule\n'+RULE,b'\xff\x00',RULE+b'\ncustom\n<!-- task-orchestrator:end -->\n'):
            self.primary.write_bytes(bad)
            self.run_installer(ok=False)
            self.assertEqual(self.primary.read_bytes(),bad)

    def test_update_old_version(self):
        self.run_installer("--no-global-rule")
        self.helper.unlink()
        self.run_installer()
        self.assertTrue(self.helper.is_file())
        self.assertEqual(self.primary.read_bytes().count(RULE),1)

    def test_unrelated_edits(self):
        self.primary.write_bytes(b"# Original\n")
        self.run_installer()
        self.primary.write_bytes(self.primary.read_bytes()+b"\n## New team rule\n")
        self.run_installer("--remove-rule")
        self.assertEqual(self.primary.read_bytes(),b"# Original\n\n## New team rule\n")


if __name__=="__main__":
    unittest.main()
