import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

from recompdeck import manifest
from recompdeck.errors import Cancelled, SetupError
from recompdeck.setup import run_prepare


SCRIPT = """#!/usr/bin/env python3
import os, sys, time
args = sys.argv[1:]
with open(os.environ['RECOMPLAUNCHER_DATA'] + '/env.txt', 'w') as f:
    f.write(os.environ.get('RECOMPLAUNCHER', '') + '|' + os.environ.get('TEST_VALUE', '') + '|' + os.environ.get('DECKY_SECRET', ''))
    f.write('|' + os.environ.get('TMPDIR', ''))
for a in args:
    if a.startswith('--game='):
        game = a.split('=', 1)[1]
with open(os.path.join(os.path.dirname(__file__), 'built.txt'), 'w') as f:
    f.write(game)
print('progress 0.5 Working')
with open(os.path.join(os.path.dirname(__file__), 'done.ok'), 'w') as f:
    f.write('ok')
print('done')
"""


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        self.install = self.root / "install"
        self.install.mkdir()
        self.game = self.root / "My Game (USA).sfc"
        self.game.write_bytes(b"romdata")

    def tearDown(self):
        self.td.cleanup()

    def profile(self, script="build.py", extra_args=None, done=None, env=None):
        raw = {
            "format": 1,
            "inputs": [
                {"id": "game", "label": "Game", "role": "game", "formats": [{"type": "file", "extensions": ["sfc"]}]}
            ],
            "prepare": {
                "program": [script],
                "args": extra_args if extra_args is not None else ["--game={input:game}"],
                "env": env if env is not None else {"TEST_VALUE": "{data}/x"},
                "done": done if done is not None else ["{install}/done.ok"],
                "label": "Build",
            },
        }
        return manifest.parse_profile(raw)

    def write_script(self, text=None, name="build.py"):
        p = self.install / name
        p.write_text(text if text is not None else SCRIPT)
        os.chmod(p, 0o755)
        return p

    def test_prepare_runs_with_placeholders_progress_env_and_log(self):
        self.write_script()
        os.environ["DECKY_SECRET"] = "must-not-leak"
        try:
            events = []
            logs = []
            log_file = self.root / "setup.log"
            result = run_prepare(
                self.profile(),
                self.install,
                game_path=self.game,
                input_paths={"game": self.game},
                log_file=log_file,
                on_progress=lambda frac, text: events.append((frac, text)),
                on_log=logs.append,
            )
        finally:
            os.environ.pop("DECKY_SECRET", None)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual((self.install / "built.txt").read_text(), str(self.game))
        env_text = (self.install / "recompdata" / "env.txt").read_text()
        parts = env_text.split("|")
        self.assertEqual(parts[0], "1")
        self.assertEqual(parts[1], str(self.install / "recompdata" / "x"))
        self.assertEqual(parts[2], "")
        self.assertTrue(parts[3])
        self.assertIn((0.5, "Working"), events)
        self.assertTrue(any("progress 0.5" in l for l in logs))
        self.assertIn("progress 0.5 Working", log_file.read_text())
        self.assertTrue((self.install / "done.ok").exists())

    def test_prepare_nonzero_exit_reports_last_output_and_wrong_input(self):
        self.write_script(
            "#!/usr/bin/env python3\n"
            "import sys\n"
            "print('wrong-input game This is a different game')\n"
            "print('something went wrong')\n"
            "sys.exit(3)\n"
        )
        with self.assertRaises(SetupError) as ctx:
            run_prepare(self.profile(), self.install, game_path=self.game, input_paths={"game": self.game})
        msg = str(ctx.exception)
        self.assertIn("exit code 3", msg)
        self.assertIn("different game", msg)
        self.assertIn("something went wrong", msg)

    def test_prepare_exit_zero_but_done_missing_fails(self):
        self.write_script("#!/usr/bin/env python3\nprint('done')\n")
        with self.assertRaises(SetupError) as ctx:
            run_prepare(self.profile(), self.install, game_path=self.game, input_paths={"game": self.game})
        self.assertIn("missing", str(ctx.exception))

    def test_prepare_done_file_not_rewritten_fails(self):
        self.write_script("#!/usr/bin/env python3\nprint('done')\n")
        done = self.install / "done.ok"
        done.write_text("old")
        time.sleep(0.01)
        with self.assertRaises(SetupError) as ctx:
            run_prepare(self.profile(), self.install, game_path=self.game, input_paths={"game": self.game})
        self.assertIn("did not rewrite", str(ctx.exception))

    def test_prepare_missing_program_fails(self):
        with self.assertRaises(SetupError) as ctx:
            run_prepare(self.profile(script="missing.bin"), self.install, game_path=self.game)
        self.assertIn("missing", str(ctx.exception))

    def test_prepare_cancellation_kills_process_group(self):
        self.write_script(
            "#!/usr/bin/env python3\n"
            "import time, subprocess, sys\n"
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(3)'])\n"
            "print('progress 0.1 Start', flush=True)\n"
            "time.sleep(10)\n"
        )
        cancel = threading.Event()
        caught = []

        def target():
            try:
                run_prepare(
                    self.profile(),
                    self.install,
                    game_path=self.game,
                    cancel_event=cancel,
                    on_progress=lambda f, t: (time.sleep(0.15), cancel.set()),
                )
            except BaseException as exc:  # noqa: BLE001
                caught.append(exc)

        thread = threading.Thread(target=target, daemon=True)
        start = time.monotonic()
        thread.start()
        thread.join(timeout=6)
        elapsed = time.monotonic() - start
        self.assertFalse(thread.is_alive(), "setup thread did not stop after cancel")
        self.assertTrue(any(isinstance(e, Cancelled) for e in caught), caught)
        self.assertLess(elapsed, 5)

    def test_prepare_no_prepare_skips(self):
        raw = {"format": 1, "inputs": [], "start": {"program": ["game"]}}
        p = manifest.parse_profile(raw)
        res = run_prepare(p, self.install)
        self.assertTrue(res.skipped)


if __name__ == "__main__":
    unittest.main()
