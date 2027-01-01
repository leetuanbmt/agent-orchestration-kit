// Windows native launcher preserves a normal Python interpreter and real
// subprocess/stdio behavior. No shell parsing or PATH resolution of Python.
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
#if DESKTOP
using System.Windows.Forms;
#endif

internal static class Launcher
{
    // Native Windows currently has observer-only authority. Keep its Python
    // process in the launcher's lifetime job so killing a stdio client or
    // web observer does not leak a hidden server. Revisit this before enabling
    // Windows task execution; live worker lifetimes must not follow UI exit.
    [StructLayout(LayoutKind.Sequential)]
    struct BasicLimit
    {
        public long PerProcessUserTimeLimit, PerJobUserTimeLimit;
        public uint LimitFlags;
        public UIntPtr MinimumWorkingSetSize, MaximumWorkingSetSize;
        public uint ActiveProcessLimit;
        public UIntPtr Affinity;
        public uint PriorityClass, SchedulingClass;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct IoCounters
    {
        public ulong ReadOperationCount, WriteOperationCount, OtherOperationCount;
        public ulong ReadTransferCount, WriteTransferCount, OtherTransferCount;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct ExtendedLimit
    {
        public BasicLimit BasicLimitInformation;
        public IoCounters IoInfo;
        public UIntPtr ProcessMemoryLimit, JobMemoryLimit, PeakProcessMemoryUsed, PeakJobMemoryUsed;
    }

    [DllImport("kernel32.dll", SetLastError=true)]
    static extern IntPtr CreateJobObject(IntPtr attributes, string name);
    [DllImport("kernel32.dll", SetLastError=true)]
    static extern bool SetInformationJobObject(IntPtr job, int infoClass, ref ExtendedLimit info, uint size);
    [DllImport("kernel32.dll", SetLastError=true)]
    static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
    [DllImport("kernel32.dll")]
    static extern IntPtr GetCurrentProcess();

    static void OwnObserverChildren()
    {
        var limits = new ExtendedLimit();
        limits.BasicLimitInformation.LimitFlags = 0x2000; // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        var job = CreateJobObject(IntPtr.Zero, null);
        // Keep this non-inheritable handle open for the lifetime of the
        // launcher. Windows closes it on exit and reaps the owned children.
        if (job == IntPtr.Zero ||
            !SetInformationJobObject(job, 9, ref limits, (uint)Marshal.SizeOf(typeof(ExtendedLimit))) ||
            !AssignProcessToJobObject(job, GetCurrentProcess()))
            throw new InvalidOperationException("Could not contain observer subprocess lifetime");
    }

#if !DESKTOP
    static int CheckPackageIdle()
    {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        using (var current = Process.GetCurrentProcess())
        {
            foreach (var item in Process.GetProcesses())
            using (item)
            {
                try
                {
                    if (item.Id == current.Id ||
                        !new[] {"python", "pythonw", "aok", "AOK Desktop"}.Contains(item.ProcessName,
                            StringComparer.OrdinalIgnoreCase)) continue;
                    if (item.SessionId != current.SessionId) continue;
                    if (item.MainModule.FileName.StartsWith(root, StringComparison.OrdinalIgnoreCase))
                        return 1;
                }
                catch (InvalidOperationException) { /* Process exited during enumeration. */ }
                catch (System.ComponentModel.Win32Exception) { return 1; }
            }
        }
        return 0;
    }
#endif

    // Windows CRT command-line quoting: escapes backslashes preceding quotes
    // and the closing quote. Applies even to empty arguments.
    static string Quote(string arg)
    {
        var output = new StringBuilder("\"");
        int slashes = 0;
        foreach (var ch in arg)
        {
            if (ch == '\\') { slashes++; continue; }
            output.Append('\\', ch == '"' ? 2 * slashes + 1 : slashes);
            output.Append(ch);
            slashes = 0;
        }
        output.Append('\\', 2 * slashes);
        output.Append('"');
        return output.ToString();
    }

    static int Main(string[] args)
    {
        try
        {
            #if !DESKTOP
            if (args.Length == 1 && args[0] == "--internal-package-idle")
                return CheckPackageIdle();
#endif
            string root = AppDomain.CurrentDomain.BaseDirectory;
            if (File.Exists(Path.Combine(root, "aok-uninstalling.txt")))
            {
                Fail("This AOK package is being removed. Finish its uninstall before launching.");
                return 1;
            }
            OwnObserverChildren();
            var start = new ProcessStartInfo
            {
                FileName = Path.Combine(root, "python", "python.exe"),
#if DESKTOP
                Arguments = "-I -B -m bridge desktop " + String.Join(" ", args.Select(Quote)),
                CreateNoWindow = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
#else
                Arguments = "-I -B -m bridge " + String.Join(" ", args.Select(Quote)),
#endif
                UseShellExecute = false
            };
            foreach (var key in new[] {"PYTHONHOME", "PYTHONPATH", "PYTHONUSERBASE"})
                start.EnvironmentVariables.Remove(key);
            start.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
            start.EnvironmentVariables["PYTHONDONTWRITEBYTECODE"] = "1";
            start.EnvironmentVariables["PYTHONUTF8"] = "1";
            using (var child = Process.Start(start))
            {
#if DESKTOP
                // Drain both output streams rather than letting a child block
                // on an invisible console; diagnostics remain available via CLI.
                child.OutputDataReceived += (_, e) => {};
                child.ErrorDataReceived += (_, e) => {};
                child.BeginOutputReadLine();
                child.BeginErrorReadLine();
#endif
                child.WaitForExit();
#if DESKTOP
                if (child.ExitCode != 0)
                    Fail("AOK returned " + child.ExitCode + ". Run aok desktop from a terminal for diagnostics.");
#endif
                return child.ExitCode;
            }
        }
        catch (Exception error)
        {
            Fail("Could not launch the bundled AOK runtime (" + error.GetType().Name + ").");
            return 1;
        }
    }

    static void Fail(string message)
    {
#if DESKTOP
        MessageBox.Show(message, "AOK", MessageBoxButtons.OK, MessageBoxIcon.Error);
#else
        Console.Error.WriteLine(message);
#endif
    }
}
