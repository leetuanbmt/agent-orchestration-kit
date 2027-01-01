# Desktop local pre-PR evidence

## Verified

- **16/16 launcher tests PASS**. Tests use actual AOK HTTP server, fixture
  project state and a renderer stand-in (not a native display result).
- Normal product CLI with no DISPLAY/WAYLAND_DISPLAY refuses launch, exit 1.
- Optional release **pywebview 6.2.1**, PySide6 6.12.1 was installed into a separate Python
  environment; AOK dependencies installed from its locked requirements with
  hashes. No dependency change to core AOK.
- Real native **QtWebEngine offscreen** renderer executed actual `aok desktop --read-only`
  entrypoint (test-only override of the display availability check, not a
  production override), with an actual isolated Git project initialized using
  `aok init` and one task created using `aok create fixture-spec.json`.
- Actual rendered Home shows Live, real fixture task T0001, read-only mode;
  authenticated `/api/overview` returned 200, actions=false, one task. Opening a
  task through the actual Home UI revealed its task detail and verification
  state. Attempting human approval via the authenticated read-only HTTP action
  returned 405. The launch query was removed, session cookie not exposed to
  JS. Closing the Qt native window returned from the GUI loop; connection
  refused afterwards and the exact server port was reusable.
- Actual native Qt QWidget-grab screenshots (1280x820) of Home and task drawer.
  Both were visually inspected; the drawer screenshot was retained only after
  the offscreen renderer produced a distinct frame.

| File | Meaning |
| --- | --- |
| [desktop-offscreen-result.json](desktop-offscreen-result.json) | Actual final smoke assertions and exit-0 evidence |
| [desktop-offscreen-overview.png](desktop-offscreen-overview.png) | Actual native Qt client-area render (offscreen) |
| [desktop-offscreen-task-detail.png](desktop-offscreen-task-detail.png) | Actual opened task drawer, read-only guidance |
| [native-offscreen.log](native-offscreen.log) | Actual runtime output, including software-renderer/system-service warnings |
| [native-offscreen-smoke.py](native-offscreen-smoke.py) | Reproducible optional native-renderer harness, test-only headless adaptation |
| [launcher-tests.log](launcher-tests.log) | Local targeted test result |
| [headless-cli.log](headless-cli.log) | Actual normal CLI rejection without graphical session |
| [fixture-spec.json](fixture-spec.json) | Real fixture task input, no provider invocation |

## Blocked / not claimed

The Linux host has no graphical display; AF_UNIX bind returned EPERM for both
filesystem and abstract socket addresses. Trying an isolated Xorg dummy server
with TCP listening disabled failed to establish X listeners, including one
authorized native-sandbox attempt. No workaround weakened the renderer
sandbox. Native macOS, Windows, GTK, WSLg, physical desktop keyboard/window
manager and OS packaging remain unverified. These images are real Qt
offscreen renderings of the same UI, **not** screenshots from a physical
desktop or native macOS/Windows. No speech, native provider authentication,
live model inference, deployment or production-readiness claim.

## Before final pass

The initial native renderer probe loaded DOM and exited cleanly, without
`--no-sandbox`. The AOK-app probe first used pywebview's `evaluate_js`, which
wraps JS evaluation with `eval`; AOK's existing CSP correctly blocked this
test instrumentation. The trusted test harness used native Qt
`runJavaScript` for read-only observation and a real UI click instead.
A later observer assertion assumed the status was exactly "Live"; the real
UI showed "Live · every 3 s" with the fixture task present. The harness now
asserts the actual live status prefix and the real fixture objective rather
than changing the product. The first drawer capture was stale due to
offscreen compositor lag; final capture awaited a distinct frame and was
visually inspected. No CSP or product assertion was weakened.

## Reproduce locally

From this repository checkout:

```sh
uv sync --locked
# Normal core tests, no desktop dependency needed.
uv run --no-sync pytest -q tests/integration/test_desktop.py --basetemp=/tmp/aok-desktop-tests-local

# Headless refusal must be nonzero. Real graphical user should not unset DISPLAY.
env -u DISPLAY -u WAYLAND_DISPLAY aok desktop
```

For a **native offscreen renderer test only**, use a disposable Python
environment with pywebview[pyside6]==6.2.1 and AOK dependencies installed
from the locked requirements; do not install into a running shared AOK
deployment. Set an isolated HOME and XDG directories, initialize an empty
disposable Git repo using `aok init`, copy fixture-spec.json into it, and
run `aok create fixture-spec.json`. Let AOK resolve the fixture through the
actual project registry. Then:

```sh
# Run from the disposable repo; PYTHONPATH points to the audited AOK checkout.
QT_QPA_PLATFORM=offscreen AOK_DESKTOP_EVIDENCE=/tmp/aok-qt-evidence-new \
  python /path/to/aok/docs/artifacts/operator-ui/desktop/native-offscreen-smoke.py
```

The harness uses the actual shell/renderer and intentionally overrides only
the graphical-display availability precheck for its offscreen experiment.
Do not use this adaptation as a production desktop entrypoint. For a real
graphical session use `aok desktop --read-only` as documented.
