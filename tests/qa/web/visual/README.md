Checks 15 dashboard screenshots: six main views (Home, Tasks, Board, Workflows, Accounts, Settings) and review drawer in both themes, plus phone Home.

Update baselines only on the intended host with the pinned CI browser: `QA_E2E=1 QA_VISUAL_UPDATE=1 uv run --frozen pytest -q tests/qa/test_e2e_web.py::test_web_visual`.

Baselines are per platform (`process.platform`) because fonts differ. Linux baselines were regenerated from the actual updated UI on Linux with Playwright 1.63.0 / Chromium 153.0.8010.12. The pre-overhaul macOS images remain historical and must be re-captured on macOS; the new UI has **not** passed macOS visual regression and these tests will fail closed (including the two missing Workflow images) until native macOS baselines are explicitly refreshed. Do not copy Linux images into the macOS directory.
