; Self-contained per-user installer, no elevation, no provider login,
; no changes to user PATH or project files. Each source gets an isolated
; version directory, so an existing worker is not overwritten on update.
Unicode true
Name "AOK ${VERSION} QC"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Programs\AOK\${SOURCE}"
RequestExecutionLevel user
SilentInstall normal
SetCompressor /SOLID lzma
Page instfiles
UninstPage uninstConfirm
UninstPage instfiles
; Prevent simultaneous installer/uninstaller instances for this source in
; the current Windows session. Kernel releases the handle at process exit.
!macro AcquirePackageLock
    System::Call 'kernel32::CreateMutexW(p 0, i 0, w "Local\AOK-Package-${SOURCE}") p.r1 ?e'
    Pop $0
    StrCmp $1 "0" 0 +3
        SetErrorLevel 1
        Abort "Could not acquire the package lock."
    StrCmp $0 "183" 0 +3
        SetErrorLevel 1
        Abort "Another installer or uninstaller owns this package."
!macroend
Section "AOK"
    SetShellVarContext current
    !insertmacro AcquirePackageLock
    StrCmp "$INSTDIR" "$LOCALAPPDATA\Programs\AOK\${SOURCE}" +3 0
        SetErrorLevel 1
        Abort "Unexpected install location."
    ; Refuse replacement of an installed source. Updating means installing
    ; a new version without touching the previous runtime or workers.
    IfFileExists "$INSTDIR\aok-installed.txt" 0 +3
        SetErrorLevel 1
        Abort "This AOK build is already installed. Uninstall it first."
    IfFileExists "$INSTDIR\*.*" 0 +3
        SetErrorLevel 1
        Abort "The installation directory is not empty."
    IfFileExists "$INSTDIR.pending" 0 +3
        SetErrorLevel 1
        Abort "An earlier installation was interrupted. Remove the source-specific .pending directory after checking it is idle."
    ; Never expose a partially extracted runtime at the final install path.
    SetOutPath "$INSTDIR.pending"
    ClearErrors
    File /r "${PAYLOAD}\*"
    IfErrors 0 +3
        SetErrorLevel 1
        Abort "Package extraction failed. Previous AOK versions were not modified."
    ClearErrors
    FileOpen $0 "$INSTDIR.pending\aok-installed.txt" w
    IfErrors 0 +3
        SetErrorLevel 1
        Abort "Could not create the installation marker."
    ClearErrors
    FileWrite $0 "${SOURCE}$\r$\n"
    FileClose $0
    IfErrors 0 +3
        SetErrorLevel 1
        Abort "Could not persist the installation marker."
    ClearErrors
    WriteUninstaller "$INSTDIR.pending\Uninstall.exe"
    IfErrors 0 +3
        SetErrorLevel 1
        Abort "Could not stage the uninstaller."
    SetOutPath "$LOCALAPPDATA\Programs\AOK"
    ClearErrors
    Rename "$INSTDIR.pending" "$INSTDIR"
    IfErrors 0 +3
        SetErrorLevel 1
        Abort "Could not activate staged runtime; existing AOK builds were not changed."
    SetOutPath "$INSTDIR"
    CreateDirectory "$SMPROGRAMS\AOK"
    CreateShortcut "$SMPROGRAMS\AOK\AOK ${SOURCE}.lnk" "$INSTDIR\AOK Desktop.exe"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AOK-${SOURCE}" "DisplayName" "AOK ${VERSION} QC (${SOURCE})"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AOK-${SOURCE}" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AOK-${SOURCE}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AOK-${SOURCE}" "InstallLocation" "$INSTDIR"
    WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AOK-${SOURCE}" "NoModify" 1
    WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AOK-${SOURCE}" "NoRepair" 1
SectionEnd
Section "Uninstall"
    SetShellVarContext current
    !insertmacro AcquirePackageLock
    ; Only delete the fixed, version-specific installation owned by this
    ; uninstaller. Do not delete any AOK state, credentials or projects.
    StrCmp "$INSTDIR" "$LOCALAPPDATA\Programs\AOK\${SOURCE}" +3 0
        SetErrorLevel 1
        Abort "Unexpected install location."
    IfFileExists "$INSTDIR\aok-installed.txt" +3 0
        SetErrorLevel 1
        Abort "Installation marker is missing."
    ; Latch out new managed CLI/GUI launches before checking existing
    ; processes. A failed or interrupted removal remains retryable.
    ClearErrors
    FileOpen $0 "$INSTDIR\aok-uninstalling.txt" w
    IfErrors 0 +3
        SetErrorLevel 1
        Abort "Could not fence new package launches."
    FileWrite $0 "${SOURCE}$\r$\n"
    FileClose $0
    ClearErrors
    ExecWait '"$INSTDIR\aok.exe" --internal-package-idle' $0
    IfErrors idle_failed
    StrCmp $0 "0" idle_ready idle_failed
    idle_failed:
        Delete "$INSTDIR\aok-uninstalling.txt"
        SetErrorLevel 1
        Abort "This package may be in use. Close its programs and retry."
    idle_ready:
    ; If a worker still holds its bundled runtime, deletion fails. Never
    ; schedule destructive removal at reboot or terminate agent processes.
    ClearErrors
    RMDir /r "$INSTDIR\python"
    IfErrors 0 +3
        SetErrorLevel 1
        Abort "Runtime is in use. Close AOK and all tasks before retrying uninstall."
    Delete "$INSTDIR\aok.exe"
    Delete "$INSTDIR\AOK Desktop.exe"
    Delete "$INSTDIR\AOK-LICENSE.txt"
    Delete "$INSTDIR\AOK-USER-GUIDE.md"
    Delete "$INSTDIR\aok-installed.txt"
    Delete "$INSTDIR\aok-uninstalling.txt"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
    Delete "$SMPROGRAMS\AOK\AOK ${SOURCE}.lnk"
    RMDir "$SMPROGRAMS\AOK"
    DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AOK-${SOURCE}"
SectionEnd
