# AOK Desktop QC installation

These are internal QC builds (unsigned Windows installers, ad-hoc-signed
macOS images, not notarized). Do not distribute as production releases or
disable OS security policy. Verify the SHA-256 receipt from the trusted build.
Git and the host's modern WebView runtime are still required. Provider account
authentication remains official and user-managed. Native Windows stays observer-only.

- macOS: mount the DMG and drag AOK.app to a **new** folder in ~/Applications.
  Open it normally. Terminal entrypoint:
  `"/path/to/AOK.app/Contents/MacOS/aok" --help`.
- Windows: run the per-user EXE installer; open the source-specific AOK shortcut
  from Start. Terminal entrypoint at
  `%LOCALAPPDATA%\Programs\AOK\<source8>\aok.exe`.
  Stable WebView2 and .NET Framework are required by the existing observer renderer.
- Linux: the QC tarball is a relocatable runtime; extract it into a new directory,
  then run `./AOK/aok desktop` in a graphical session (Qt). System graphics libraries
  are required. This is not an AppImage/DEB/RPM installer.

The CLI is the same `aok` entrypoint (no aliases). For CLI/MCP/host export using
bare `aok`, add the directory containing the installed launcher to the user's
PATH using OS settings, then relaunch the IDE/terminal. The packages do not
modify PATH silently or write host/global MCP config. Do not put a symlink to a
POSIX launcher on PATH; add its actual directory. The bundled Python can use the
existing AOK Python SDK; a regular pip/uv wheel remains the supported SDK
distribution for third-party code.

## Update and remove

Close AOK UI, stop/settle all running tasks and close CLI/MCP processes for the
old version first. Install the new source revision alongside the previous
version, not over its runtime; check the new version before redirecting PATH.
On macOS keep each bundle in its own version-named parent directory. Windows
provides source-specific shortcuts and per-user uninstall entries. This is a
side-by-side manual update, not an automatic updater. Do not overwrite a live
bundle. An old package's uninstall does not remove the newer version.
Windows extracts into a source-specific `.pending` directory before activation.
If installation was interrupted, inspect that exact directory, ensure no
process uses it, and remove it before retrying; older versions remain usable.
Do not install or remove the same source-specific package from concurrent
login sessions. An installation lock covers the current Windows session.
Uninstall refuses while this package has active launchers. An interrupted
runtime removal fences new launcher starts; retry the version-specific
uninstaller rather than manually deleting Python files. Close standalone SDK
processes using the bundled interpreter before uninstall as well.
Remove an old app from its version-specific directory after confirming it is
idle; on Windows use the version-specific Apps & features uninstall action,
not a directory wipe. Remove an obsolete PATH entry yourself if you added it.
Project setup, user-owned settings, task history and official provider accounts
are retained. To remove project-specific AOK files use `aok uninstall` inside
the project before removing the last runtime.
