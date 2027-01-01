"""Build an architecture-specific, relocatable AOK desktop distribution.

Use a real portable CPython rather than a frozen entrypoint: AOK launches
its own interpreter (-m bridge and sandbox -c). No provider is bundled.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "distribution"
PYTHON_VERSION = "3.12.16"
UV_VERSION = "0.13.15"
MAC_CLI_EXECUTABLE = "aok"
MAC_DESKTOP_EXECUTABLE = "aok-desktop"


def run(*args: str | Path, env=None, capture=False, cwd=ROOT) -> str:
    result = subprocess.run(
        list(map(str, args)), cwd=cwd, env=env, text=True, encoding="utf-8",
        check=True, stdout=subprocess.PIPE if capture else None,
    )
    return result.stdout.strip() if capture else ""


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def package_receipt(directory: Path) -> dict:
    """Hash bytes, link targets and executable modes; do not follow symlinks."""
    if not directory.is_dir() or directory.is_symlink() or directory.is_junction():
        raise RuntimeError("payload root is missing or not a real directory")
    items = {}
    for entry in sorted(directory.rglob("*")):
        relative = entry.relative_to(directory).as_posix()
        if entry.is_junction():
            raise RuntimeError(f"unsupported payload junction: {relative}")
        if entry.is_symlink():
            if not entry.resolve(strict=True).is_relative_to(directory.resolve()):
                raise RuntimeError(f"package link escapes payload: {relative}")
            items[relative] = {"link": os.readlink(entry)}
        elif entry.is_file():
            items[relative] = {"sha256": sha256(entry),
                               "executable": bool(entry.stat().st_mode & 0o111)}
        elif not entry.is_dir():
            raise RuntimeError(f"unsupported payload entry: {relative}")
    return items


def native_label() -> tuple[str, str]:
    system = platform.system()
    machine = platform.machine().lower()
    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(machine)
    if system not in {"Darwin", "Windows", "Linux"} or not arch or (system == "Windows" and arch != "x64"):
        raise RuntimeError(f"unsupported or not yet verified build target {system}/{machine}")
    return system, arch


def clean_env(work: Path) -> dict:
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(("UV_", "PYTHON")) and key.upper() != "VIRTUAL_ENV"}
    env.update(UV_CACHE_DIR=str(work / "cache"), UV_PYTHON_INSTALL_DIR=str(work / "managed"),
               UV_PYTHON_BIN_DIR=str(work / "bin"), UV_PYTHON_NO_REGISTRY="1",
               UV_LINK_MODE="copy",
               # Hosted Intel macOS timed out connecting to PyPI at the
               # default 10s/3 retries. Keep hash/TLS verification intact;
               # allow only a bounded additional network margin.
               UV_HTTP_CONNECT_TIMEOUT="20", UV_HTTP_RETRIES="4",
               PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    return env


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new artifact output directory")
    parser.add_argument("--work", type=Path, required=True, help="private build/cache directory")
    args = parser.parse_args()
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=False)
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    system, arch = native_label()
    env = clean_env(work)
    uv = shutil.which("uv")
    if not uv or run(uv, "--version", capture=True).split()[1] != UV_VERSION:
        raise RuntimeError(f"install the pinned uv {UV_VERSION} on the build machine")
    source = run("git", "rev-parse", "HEAD", capture=True)
    if run("git", "status", "--porcelain", "--untracked-files=all", capture=True):
        raise RuntimeError("desktop distribution must use a committed source tree")
    version = __import__("tomllib").loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    run(uv, "python", "install", "--no-bin", PYTHON_VERSION, env=env)
    interpreter = Path(run(uv, "python", "find", "--managed-python", PYTHON_VERSION,
                           env=env, capture=True)).resolve()
    managed = (work / "managed").resolve()
    if not interpreter.is_relative_to(managed):
        raise RuntimeError("managed interpreter unexpectedly resolved outside build cache")
    original_prefix = Path(run(interpreter, "-I", "-c", "import sys; print(sys.prefix)",
                               capture=True, env=env))
    # Keep the source interpreter untouched. The portable runtime is copied to the payload
    # before installing AOK, and tested again after a move to a path containing spaces.
    staging = output / "payload"
    bundle = staging / "AOK.app" if system == "Darwin" else staging / "AOK"
    base = bundle / "Contents" / "Resources" if system == "Darwin" else bundle
    portable = base / "python"
    shutil.copytree(original_prefix, portable, symlinks=True)
    executable = portable / ("python.exe" if system == "Windows" else "bin/python3.12")
    actual_prefix = Path(run(executable, "-I", "-c", "import sys; print(sys.prefix)",
                             capture=True, env=env))
    if actual_prefix.resolve() != portable.resolve():
        raise RuntimeError("copied CPython did not relocate")
    requirements = work / "aok-core-requirements.txt"
    run(uv, "export", "--locked", "--no-dev", "--no-emit-project",
        "--format", "requirements.txt", "--output-file", requirements, env=env, capture=True)
    # Install runtime + renderer pins together from hash-checked source/wheel artifacts.
    # The wheel itself is built locally from the committed AOK source.
    wheel_dir = work / f"wheel-{source[:12]}"
    wheel_dir.mkdir(exist_ok=False)
    run(uv, "build", "--wheel", "--out-dir", wheel_dir, env=env)
    wheel, = wheel_dir.glob("*.whl")
    site = Path(run(executable, "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))",
                    env=env, capture=True))
    if not site.resolve().is_relative_to(portable.resolve()):
        raise RuntimeError("portable site-packages path is outside payload")
    run(uv, "pip", "install", "--python", executable, "--target", site, "--require-hashes",
        "-r", requirements, "-r", DIST / "renderer.lock", env=env)
    run(uv, "pip", "install", "--python", executable, "--target", site,
        "--no-deps", wheel, env=env)
    # uv-generated script shebangs refer to the staging interpreter. Expose only
    # our relative launcher; the normal Python -m bridge interface stays intact.
    for name in ("bin", "Scripts"):
        generated = site / name
        if generated.is_dir():
            shutil.rmtree(generated)
    shutil.copy2(ROOT / "LICENSE", base / "AOK-LICENSE.txt")
    shutil.copy2(DIST / "USER-GUIDE.md", base / "AOK-USER-GUIDE.md")
    if system == "Windows":
        framework = Path(os.environ["WINDIR"]) / "Microsoft.NET" / "Framework64" / "v4.0.30319/csc.exe"
        if not framework.is_file():
            raise RuntimeError(".NET Framework C# compiler is required on the Windows build host")
        source_cs = DIST / "win-launcher.cs"
        run(framework, "/nologo", "/target:exe", f"/out:{bundle / 'aok.exe'}", source_cs)
        run(framework, "/nologo", "/target:winexe", "/define:DESKTOP",
            "/reference:System.Windows.Forms.dll", f"/out:{bundle / 'AOK Desktop.exe'}", source_cs)
    elif system == "Darwin":
        bin_dir = bundle / "Contents" / "MacOS"
        bin_dir.mkdir()
        # Apple treats every executable in Contents/MacOS as code. Make
        # both entrypoints actual Mach-O binaries, preserving execv semantics
        # rather than relying on shell scripts and extended-attribute signing.
        if MAC_CLI_EXECUTABLE.casefold() == MAC_DESKTOP_EXECUTABLE.casefold():
            raise RuntimeError("macOS launcher names collide on case-insensitive APFS")
        for name, flags in ((MAC_CLI_EXECUTABLE, []), (MAC_DESKTOP_EXECUTABLE, ["-DAOK_DESKTOP=1"])):
            if (bin_dir / name).exists():
                raise RuntimeError("macOS launcher already exists")
            run("clang", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                *flags, DIST / "mac-launcher.c", "-o", bin_dir / name)
            run("codesign", "--force", "--sign", "-", bin_dir / name)
            run("codesign", "--verify", "--strict", bin_dir / name)
        (bundle / "Contents" / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleIdentifier": "io.github.leetuanbmt.aok",
            "CFBundleName": "AOK", "CFBundleDisplayName": "AOK",
            "CFBundleExecutable": MAC_DESKTOP_EXECUTABLE, "CFBundlePackageType": "APPL",
            "CFBundleShortVersionString": version, "CFBundleVersion": version,
            "NSHighResolutionCapable": True,
        }))
        # No claim of Developer ID signing. Ad-hoc sign the complete bundle
        # for an internally verifiable local QC package; not notarized.
        run("codesign", "--force", "--deep", "--sign", "-", bundle)
        run("codesign", "--verify", "--deep", "--strict", bundle)
    else:
        shutil.copy2(DIST / "aok-linux", bundle / "aok")
        (bundle / "aok").chmod(0o755)
    receipt = {
        "source": source, "source_tree": run("git", "rev-parse", "HEAD^{tree}", capture=True),
        "version": version, "system": system, "arch": arch, "python": PYTHON_VERSION,
        "uv": UV_VERSION, "wheel_sha256": sha256(wheel),
        "platform_signing": "AD_HOC_ONLY" if system == "Darwin" else "UNSIGNED",
        "files": package_receipt(bundle),
    }
    # Keep provenance outside the signed bundle so its signature is not invalidated.
    (output / "distribution-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    if system == "Darwin":
        (staging / "Applications").symlink_to("/Applications")
        artifact = output / f"AOK-{version}-{source[:8]}-macos-{arch}-QC.dmg"
        run("hdiutil", "create", "-ov", "-format", "UDZO", "-volname", "AOK QC",
            "-srcfolder", staging, artifact)
        run("hdiutil", "verify", artifact)
    elif system == "Windows":
        artifact = output / f"AOK-{version}-{source[:8]}-windows-{arch}-QC.exe"
        nsis = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "NSIS/makensis.exe"
        run(nsis, f"/DPAYLOAD={bundle}", f"/DOUT={artifact}", f"/DVERSION={version}",
            f"/DSOURCE={source[:8]}", DIST / "installer.nsi")
    else:
        # A portable Linux QC tarball, not a desktop installer or public release.
        artifact = output / f"AOK-{version}-{source[:8]}-linux-{arch}-QC.tar.gz"
        run("tar", "-czf", artifact, "-C", staging, "AOK")
    (output / "SHA256SUMS").write_text(
        f"{sha256(artifact)}  {artifact.name}\n{sha256(output / 'distribution-receipt.json')}  distribution-receipt.json\n",
        encoding="utf-8")
    print(f"Artifact: {artifact.name} ({artifact.stat().st_size} bytes); source {source}")


if __name__ == "__main__":
    main()
