# Test-only Linux visual font inventory

Playwright's Chromium may be pinned but its native font lookup still depends on what the operating system or user installed. For the Linux screenshot comparison only, the driver supplies this isolated Fontconfig file, a test-local cache and five exact, unmodified font files. It validates their filenames and SHA-256 values before launching. No product CSS, screenshots, existing masks, or pixel tolerance are weakened. Ordinary browser E2E and shipped Web/Desktop still use the normal system font stack; font assets are not in the application wheel.

The fonts are unmodified copies of the available Debian-distributed Noto files (upstream [Noto fonts](https://github.com/notofonts/noto-fonts)); the complete distribution copyright/license notice is in NOTICE-LICENSE.txt. The exact binary font metadata, independently read from each sfnt name table, identifies all five as SIL Open Font License 1.1 and confirms the following versions and copyright holders:

| File | Version | Embedded copyright |
|---|---|---|
| NotoMono-Regular.ttf | 1.00 | 2007 Google Inc. |
| NotoSans-Bold.ttf | 2.004 | 2015 Google LLC |
| NotoSans-Regular.ttf | 2.004 | 2015 Google LLC |
| NotoSansMath-Regular.ttf | 2.001 | 2018 Google LLC |
| NotoSansSymbols2-Regular.ttf | 2.003 | 2017 Google Inc. |

The set includes real Unicode symbol fallback (status glyphs, refresh arrow) and EN/VI text, rather than masking those glyphs. SHA256SUMS pins the exact source bytes. Do not silently replace the assets or regenerate visuals from arbitrary host fonts.
