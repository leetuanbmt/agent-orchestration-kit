/*
 * Native macOS launcher; keep a real CPython executable for AOK's own
 * sys.executable -m / -c subprocesses. Contents/MacOS contains Mach-O
 * code, not unsigned scripts or scripts signed via fragile xattrs.
 */
#define _DARWIN_C_SOURCE
#include <errno.h>
#include <mach-o/dyld.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int fail(const char *message)
{
    fprintf(stderr, "AOK launcher: %s\n", message);
    return 1;
}

int main(int argc, char **argv)
{
    uint32_t capacity = 0;
    _NSGetExecutablePath(NULL, &capacity);
    if (!capacity) return fail("cannot resolve launcher path");
    char *raw = malloc(capacity);
    if (!raw || _NSGetExecutablePath(raw, &capacity) != 0)
        return fail("cannot resolve launcher path");
    char *bundle = realpath(raw, NULL);
    free(raw);
    if (!bundle) return fail("cannot resolve launcher path");
    /* <bundle>/Contents/MacOS/{aok-desktop,aok} -> <bundle>/Contents */
    char *separator = strrchr(bundle, '/');
    if (!separator) return fail("invalid launcher location");
    *separator = '\0';
    separator = strrchr(bundle, '/');
    if (!separator || strcmp(separator + 1, "MacOS") != 0)
        return fail("invalid launcher directory");
    *separator = '\0';
    const char *suffix = "/Resources/python/bin/python3.12";
    char *python = malloc(strlen(bundle) + strlen(suffix) + 1);
    if (!python) return fail("out of memory");
    strcpy(python, bundle);
    strcat(python, suffix);
    free(bundle);

    if (unsetenv("PYTHONHOME") || unsetenv("PYTHONPATH") || unsetenv("PYTHONUSERBASE") ||
        setenv("PYTHONNOUSERSITE", "1", 1) || setenv("PYTHONDONTWRITEBYTECODE", "1", 1) ||
        setenv("PYTHONUTF8", "1", 1))
        return fail("cannot isolate bundled Python");
#ifdef AOK_DESKTOP
    /* Finder does not inherit an interactive shell PATH. The runtime's
     * existing trusted-provider resolver still validates selected binaries. */
    const char *basic = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin";
    const char *home = getenv("HOME");
    const char *inherited = getenv("PATH");
    char *path = NULL;
    if (home && *home) {
        if (asprintf(&path, "%s:%s/.local/bin%s%s", basic, home,
                     inherited && *inherited ? ":" : "", inherited ? inherited : "") < 0)
            return fail("out of memory");
    } else if (asprintf(&path, "%s%s%s", basic, inherited && *inherited ? ":" : "",
                        inherited ? inherited : "") < 0) {
        return fail("out of memory");
    }
    if (setenv("PATH", path, 1)) return fail("cannot configure Desktop PATH");
    free(path);
#endif

    /* argv[0] + interpreter flags + optional Desktop command + arguments + NULL. */
    char **arguments = calloc((size_t)argc + 7, sizeof(*arguments));
    if (!arguments) return fail("out of memory");
    size_t next = 0;
    arguments[next++] = python;
    arguments[next++] = "-I";
    arguments[next++] = "-B";
    arguments[next++] = "-m";
    arguments[next++] = "bridge";
#ifdef AOK_DESKTOP
    arguments[next++] = "desktop";
#endif
    for (int i = 1; i < argc; ++i)
        arguments[next++] = argv[i];
    execv(python, arguments);
    return fail("cannot execute bundled interpreter");
}
