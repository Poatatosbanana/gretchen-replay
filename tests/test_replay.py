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

    def replay(self, target_csv=TARGETS, profile=PROFILE):
        return subprocess.run(
            [sys.executable, "-m", "gretchen_replay", str(target_csv),
             "--profile", str(profile)],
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


if __name__ == "__main__":
    unittest.main()
