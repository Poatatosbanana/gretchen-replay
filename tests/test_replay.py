import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "examples" / "profile.json"
TARGETS = ROOT / "examples" / "targets.csv"


class ReplayTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def replay(self, target_csv=TARGETS, profile=PROFILE, *, max_slew=None):
        command = [
            sys.executable, "-m", "gretchen_replay", str(target_csv),
            "--profile", str(profile),
        ]
        if max_slew is not None:
            command.extend(("--max-slew-deg-s", str(max_slew)))
        return subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

    def replace_targets(self, text):
        path = self.directory / "targets.csv"
        path.write_text(text, encoding="utf-8")
        return path

    def replace_profile(self, **changes):
        data = json.loads(PROFILE.read_text(encoding="utf-8"))
        data.update(changes)
        path = self.directory / "profile.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def assert_rejected(self, result, message):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn(message, result.stderr)

    def test_example_projects_rays_and_reports_position_limits(self):
        result = self.replay()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        reader = csv.DictReader(io.StringIO(result.stdout))
        rows = list(reader)
        self.assertEqual(reader.fieldnames, [
            "time_s", "target_pan_deg", "target_tilt_deg", "pan_deg",
            "tilt_deg", "position_limited",
        ])
        self.assertEqual([float(row["time_s"]) for row in rows], [0, 0.5, 1, 1.5, 2])
        self.assertEqual([float(row["pan_deg"]) for row in rows], [0, 30, 0, 30, -30])
        self.assertEqual([float(row["tilt_deg"]) for row in rows], [0, 0, 20, 20, 0])
        self.assertEqual([row["position_limited"] for row in rows],
                         ["false", "true", "true", "true", "true"])
        self.assertAlmostEqual(float(rows[1]["target_pan_deg"]), 45)
        self.assertAlmostEqual(float(rows[2]["target_tilt_deg"]), 45)
        self.assertAlmostEqual(float(rows[3]["target_tilt_deg"]), 35.26438968)

    def test_downward_pixel_offsets_give_negative_tilt(self):
        targets = self.replace_targets("time_s,u_px,v_px\n0,320,340\n")
        result = self.replay(targets)
        self.assertEqual(result.returncode, 0, result.stderr)
        row = next(csv.DictReader(io.StringIO(result.stdout)))
        self.assertAlmostEqual(float(row["target_tilt_deg"]), -45)
        self.assertAlmostEqual(float(row["tilt_deg"]), -20)

    def test_duplicate_or_reordered_timestamps_reject_whole_trace(self):
        for timestamp in ("0.5", "0"):
            with self.subTest(timestamp=timestamp):
                targets = self.replace_targets(
                    f"time_s,u_px,v_px\n0.5,320,240\n{timestamp},420,240\n"
                )
                self.assert_rejected(self.replay(targets), "strictly increasing")

    def test_non_finite_or_short_sample_rejects_whole_trace(self):
        for row in ("1,nan,240", "1,320,inf", "1,320", "-1,320,240"):
            with self.subTest(row=row):
                targets = self.replace_targets(f"time_s,u_px,v_px\n{row}\n")
                self.assert_rejected(self.replay(targets), "line 2")

    def test_missing_columns_or_samples_rejected(self):
        targets = self.replace_targets("time_s,x,y\n0,320,240\n")
        self.assert_rejected(self.replay(targets), "time_s,u_px,v_px")
        targets = self.replace_targets("time_s,u_px,v_px\n")
        self.assert_rejected(self.replay(targets), "at least one target")

    def test_invalid_camera_profiles_rejected(self):
        for changes, message in (
            ({"fx_px": 0}, "fx_px"),
            ({"cy_px": True}, "cy_px"),
            ({"pan_min_deg": 5}, "pan"),
            ({"tilt_max_deg": 91}, "tilt"),
        ):
            with self.subTest(changes=changes):
                self.assert_rejected(self.replay(profile=self.replace_profile(**changes)), message)

    def test_slew_limit_applies_after_position_limits_on_both_axes(self):
        result = self.replay(max_slew=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = list(csv.DictReader(io.StringIO(result.stdout)))
        self.assertEqual([float(row["pan_deg"]) for row in rows], [0, 10, 0, 10, 0])
        self.assertEqual([float(row["tilt_deg"]) for row in rows], [0, 0, 10, 20, 10])
        self.assertEqual([row["position_limited"] for row in rows],
                         ["false", "true", "true", "true", "true"])
        self.assertEqual([row["rate_limited"] for row in rows],
                         ["false", "true", "true", "true", "true"])
        self.assertAlmostEqual(float(rows[1]["target_pan_deg"]), 45)

    def test_slew_limit_starts_at_neutral_and_uses_each_elapsed_interval(self):
        targets = self.replace_targets(
            "time_s,u_px,v_px\n0,420,240\n0.25,420,240\n1.75,220,240\n3,220,240\n"
        )
        result = self.replay(targets, max_slew=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = list(csv.DictReader(io.StringIO(result.stdout)))
        self.assertEqual([float(row["pan_deg"]) for row in rows], [0, 5, -25, -30])
        self.assertEqual([row["rate_limited"] for row in rows],
                         ["true", "true", "true", "false"])

    def test_nonpositive_and_nonfinite_slew_limits_rejected(self):
        for rate in ("0", "-1", "inf", "nan"):
            with self.subTest(rate=rate):
                self.assert_rejected(self.replay(max_slew=rate), "positive and finite")


if __name__ == "__main__":
    unittest.main()
