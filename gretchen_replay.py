import argparse
import csv
import json
import math
import sys


PROFILE_FIELDS = (
    "fx_px",
    "fy_px",
    "cx_px",
    "cy_px",
    "pan_min_deg",
    "pan_max_deg",
    "tilt_min_deg",
    "tilt_max_deg",
)
INPUT_HEADER = ("time_s", "u_px", "v_px")
OUTPUT_HEADER = (
    "time_s",
    "target_pan_deg",
    "target_tilt_deg",
    "pan_deg",
    "tilt_deg",
    "position_limited",
)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate field {key}")
        result[key] = value
    return result


def load_profile(path):
    try:
        with open(path, encoding="utf-8-sig") as source:
            profile = json.load(source, object_pairs_hook=_unique_object)
    except (OSError, ValueError) as error:
        raise ValueError(f"invalid profile: {error}") from error

    if not isinstance(profile, dict) or set(profile) != set(PROFILE_FIELDS):
        raise ValueError("profile must contain exactly the eight required fields")

    for field in PROFILE_FIELDS:
        value = profile[field]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{field} must be a finite number")
        try:
            value = float(value)
        except OverflowError:
            raise ValueError(f"{field} must be a finite number") from None
        if not math.isfinite(value):
            raise ValueError(f"{field} must be a finite number")
        profile[field] = value

    for field in ("fx_px", "fy_px"):
        if profile[field] <= 0:
            raise ValueError(f"{field} must be strictly positive")

    for axis in ("pan", "tilt"):
        minimum = profile[f"{axis}_min_deg"]
        maximum = profile[f"{axis}_max_deg"]
        if (
            minimum < -90
            or maximum > 90
            or minimum > maximum
            or minimum > 0
            or maximum < 0
        ):
            raise ValueError(
                f"{axis} limits must be ordered within -90 to 90 and include zero"
            )
    return profile


def load_targets(path):
    targets = []
    previous_time = None
    try:
        with open(path, encoding="utf-8-sig", newline="") as source:
            reader = csv.reader(source, strict=True)
            if next(reader, None) != list(INPUT_HEADER):
                raise ValueError("expected CSV header time_s,u_px,v_px")

            for row in reader:
                line = reader.line_num
                if len(row) != 3:
                    raise ValueError(f"invalid data at line {line}: expected three cells")
                try:
                    time_s, u_px, v_px = (float(cell) for cell in row)
                except ValueError:
                    raise ValueError(f"invalid numeric data at line {line}") from None
                if not all(math.isfinite(value) for value in (time_s, u_px, v_px)):
                    raise ValueError(f"non-finite data at line {line}")
                if time_s < 0:
                    raise ValueError(f"negative time at line {line}")
                if previous_time is not None and time_s <= previous_time:
                    raise ValueError(f"times must be strictly increasing (line {line})")
                targets.append((time_s, u_px, v_px))
                previous_time = time_s
    except csv.Error as error:
        raise ValueError(
            f"invalid CSV data at line {reader.line_num}: {error}"
        ) from error
    except (OSError, UnicodeError) as error:
        raise ValueError(f"cannot read targets: {error}") from error

    if not targets:
        raise ValueError("at least one target is required")
    return targets


def _positive_finite_rate(value):
    try:
        rate = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("RATE must be positive and finite") from None
    if not math.isfinite(rate) or rate <= 0:
        raise argparse.ArgumentTypeError("RATE must be positive and finite")
    return rate


def project(targets, profile, max_slew=None):
    output = []
    previous_time = 0.0
    previous_pan = 0.0
    previous_tilt = 0.0
    for time_s, u_px, v_px in targets:
        x = (u_px - profile["cx_px"]) / profile["fx_px"]
        y = (profile["cy_px"] - v_px) / profile["fy_px"]
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("pixel coordinates produce a non-finite normalized ray")

        target_pan = math.degrees(math.atan2(x, 1))
        target_tilt = math.degrees(math.atan2(y, math.hypot(1, x)))
        pan = min(profile["pan_max_deg"], max(profile["pan_min_deg"], target_pan))
        tilt = min(profile["tilt_max_deg"], max(profile["tilt_min_deg"], target_tilt))
        limited = "true" if pan != target_pan or tilt != target_tilt else "false"
        rate_column = ()
        if max_slew is not None:
            max_movement = max_slew * (time_s - previous_time)
            rate_limited_pan = min(
                previous_pan + max_movement,
                max(previous_pan - max_movement, pan),
            )
            rate_limited_tilt = min(
                previous_tilt + max_movement,
                max(previous_tilt - max_movement, tilt),
            )
            rate_limited = (
                "true"
                if rate_limited_pan != pan or rate_limited_tilt != tilt
                else "false"
            )
            rate_column = (rate_limited,)
            pan, tilt = rate_limited_pan, rate_limited_tilt
            previous_time, previous_pan, previous_tilt = time_s, pan, tilt
        output.append((time_s, target_pan, target_tilt, pan, tilt, limited, *rate_column))
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description="Replay image targets as camera angles.")
    parser.add_argument("targets", help="CSV file with time_s,u_px,v_px columns")
    parser.add_argument("--profile", required=True, help="camera profile JSON file")
    parser.add_argument(
        "--max-slew-deg-s",
        type=_positive_finite_rate,
        metavar="RATE",
        help="limit movement on each axis in degrees per second",
    )
    args = parser.parse_args(argv)

    try:
        profile = load_profile(args.profile)
        targets = load_targets(args.targets)
        rows = project(targets, profile, args.max_slew_deg_s)
    except ValueError as error:
        parser.error(str(error))

    writer = csv.writer(sys.stdout, lineterminator="\n")
    header = OUTPUT_HEADER
    if args.max_slew_deg_s is not None:
        header += ("rate_limited",)
    writer.writerow(header)
    writer.writerows(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
