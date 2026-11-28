# Gretchen Replay

Replay a camera's recorded target positions as a pan-and-tilt preview. The
tool shows where a head would need to point and which requests exceed its
configured travel. It runs offline with Python's standard library.

## Try it

From the repository root with Python 3.10 or later, run the included synthetic
trace.

```sh
python -m gretchen_replay examples/targets.csv --profile examples/profile.json
```

The five samples include a centered target, rightward and upward targets, a
diagonal, and a leftward target. At 0.5 s, the sample requests 45° of pan and
the profile limits the preview to 30°. The output marks that row
`position_limited=true`. Redirect standard output to `preview.csv` to inspect
the trace in a spreadsheet.

## Replay your own detections

1. Export one target per sample as a UTF-8 CSV with `time_s,u_px,v_px` as its
   header. Use nonnegative, strictly increasing elapsed seconds and
   undistorted pixel coordinates. The origin is the upper-left of the image.
2. Copy `examples/profile.json` and enter the measured focal lengths and
   principal point in pixels. Set the pan and tilt limits in degrees. Each
   range must include zero and fit within −90° to +90°.
3. Pass the two paths to the command above. The output includes both the
   requested angles and the angles after applying the profile limits. An
   invalid sample or profile produces an error on standard error and exit
   status 2.

The projection assumes a fixed pinhole reference camera at the virtual head's
origin, aligned with the head at neutral. Positive pan points right and
positive tilt points up. A moving camera or an offset between the camera and
the head needs a pose transformation. Actual motor setup requires measured
geometry and device-specific calibration. The tool produces a CSV preview.
[Pinhole camera model](https://docs.opencv.org/4.13.0/d9/d0c/group__calib3d.html)

## Preview a slew limit

Give the preview a maximum speed in degrees per second on each axis.

```sh
python -m gretchen_replay examples/targets.csv --profile examples/profile.json --max-slew-deg-s 20
```

The virtual head starts at neutral at 0 s. At each sample, each axis can
move by at most the speed limit times the elapsed time since the previous
sample. At 0.5 s, the 45° target hits the 30° travel limit, so the preview
moves 10° toward it. The extra `rate_limited` column marks samples where the
speed limit changes the preview after applying the travel limits.

## Tests

```sh
python -m unittest discover -s tests -v
```

The tests run the CLI against known directions and limits, including uneven
sample intervals, plus invalid timestamps, detections, and calibration
values. The Gretchen camera and pan-and-tilt exercises inspired this
standalone tool.
