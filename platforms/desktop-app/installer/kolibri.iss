; === Preprocessor Definitions: A single source of truth for configuration ===
#define AppName "Kolibri"
#define AppPublisher "Learning Equality"
#define AppPublisherURL "https://learningequality.org/"
#define AppExeName "KolibriApp.exe"
#define CommandExeName "kolibri.exe"
#define ServiceName AppName
#ifndef AppVersion
  #error "The AppVersion definition must be passed to the compiler via the command line, e.g., /DAppVersion=x.y.z"
#endif
; The PyInstaller COLLECT directory is version-less (see kolibri.spec) to keep
; the deeply nested bundled asset paths within Windows' 260-char MAX_PATH limit.
#define SourceDir "..\dist\" + AppName
#define KolibriDataDir "{commonappdata}\kolibri"
#define TaskkillExePath "{sys}\taskkill.exe"
#define PowershellExePath "{sys}\WindowsPowerShell\v1.0\powershell.exe"
#define WaitForExitParams '-NoProfile -Command Wait-Process -Name ' + RemoveFileExt(AppExeName) + ',' + RemoveFileExt(CommandExeName) + ' -Timeout 30 -ErrorAction SilentlyContinue'

; === GUID Constants ===
;
; Application ID: Unique identifier for this Kolibri application installation
; Generated using standard GUID generation, this is specific to our application
#define AppGuid "432F09E1-B036-4A2C-8F99-DAB7FA094507"
;
; WebView2 Runtime Client GUID: Microsoft's official identifier for WebView2 Runtime
; Source: https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution?tabs=dotnetcsharp
; WARNING: If Microsoft changes this GUID in future WebView2 versions, the IsWebView2Installed() function will fail to detect installations
#define WebView2RuntimeGuid "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"

[Setup]
AppId={#AppGuid}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppPublisherURL}
DefaultDirName={autopf64}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=dist-installer
OutputBaseFilename=kolibri-setup-{#AppVersion}
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#AppExeName}
SetupIconFile=..\src\kolibri_app\icons\kolibri.ico
SetupLogging=yes
CloseApplicationsFilter={#AppExeName},{#CommandExeName}
ChangesEnvironment=yes
ShowLanguageDialog=yes

[Languages]
; Written by translations/write_language_files.py from definitions.py (make
; installer-language-files), which the build runs before iscc.
#include "translations\languages.iss"

[Registry]
; This registry key is used to detect the installed version for upgrades/repairs.
Root: HKLM; Subkey: "Software\Kolibri"; ValueType: string; ValueName: "Version"; ValueData: "{#AppVersion}"; Flags: uninsdeletekey
Root: HKLM; Subkey: "Software\Kolibri"; ValueType: string; ValueName: "Language"; ValueData: "{cm:LanguageCode}"
Root: HKLM; Subkey: "Software\Kolibri"; ValueType: dword; ValueName: "ShowTrayIcon"; ValueData: "1"; Tasks: installservice
Root: HKLM; Subkey: "Software\Kolibri"; ValueType: dword; ValueName: "ShowTrayIcon"; ValueData: "0"; Tasks: not installservice
Root: HKLM; Subkey: "SOFTWARE\Microsoft\Windows\CurrentVersion\Run"; ValueName: "KolibriTray"; Flags: uninsdeletevalue

[Tasks]
Name: "installservice"; Description: "{cm:InstallServiceTask}"; GroupDescription: "{cm:InstallationType}";
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}";

[Dirs]
Name: "{#KolibriDataDir}"
Name: "{#KolibriDataDir}\logs"

[Files]
; WebView2 runtime installer, placed in {tmp} and deleted after installation
Source: "MicrosoftEdgeWebView2RuntimeInstallerX64.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall

Source: "{#SourceDir}\{#AppName}-{#AppVersion}.exe"; DestDir: "{app}"; DestName: "{#AppExeName}"; Flags: ignoreversion
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "{#AppName}-{#AppVersion}.exe"

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
; Run WebView2 installer only if runtime is not already installed and windows version is not legacy (7, 8, 8.1)
Filename: "{tmp}\MicrosoftEdgeWebView2RuntimeInstallerX64.exe"; \
    Parameters: "/silent /install"; \
    Flags: runhidden waituntilterminated; \
    Check: not IsWebView2Installed and ShouldInstallWebView2
; Launch app UI after installation completes
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall shellexec

[UninstallRun]
; Service uninstallation sequence - stops and removes service before file deletion
; 1. Stop the Kolibri service.
Filename: "net.exe"; Parameters: "stop {#ServiceName}"; Flags: runhidden waituntilterminated; RunOnceId: "stopservice"
; 2. Remove the Kolibri service definition.
Filename: "{sys}\sc.exe"; Parameters: "delete {#ServiceName}"; Flags: runhidden waituntilterminated; RunOnceId: "removeservice"
; 3. Stop the UI process
Filename: "{#TaskkillExePath}"; Parameters: "/F /IM {#AppExeName}"; Flags: runhidden waituntilterminated; RunOnceId: "killapp"
; 4. Stop any running kolibri command, and wait for both to exit
Filename: "{#TaskkillExePath}"; Parameters: "/F /IM {#CommandExeName}"; Flags: runhidden waituntilterminated; RunOnceId: "killcommand"
Filename: "{#PowershellExePath}"; Parameters: "{#WaitForExitParams}"; Flags: runhidden waituntilterminated; RunOnceId: "waitforexit"

[Code]

// Constants to avoid magic numbers and repeated paths
const
  TASKKILL_ERR_NOT_FOUND = 128;
  ICACLS_EXE_PATH = '{sys}\icacls.exe';
  SC_EXE_PATH = '{sys}\sc.exe';
  NET_EXE_PATH = '{sys}\net.exe';
  ENVIRONMENT_KEY = 'SYSTEM\CurrentControlSet\Control\Session Manager\Environment';
  LEGACY_UNINSTALL_KEY = 'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Kolibri-Foundation for Learning Equality_is1';

procedure KillProcesses(const ImageName: String);
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{#TaskkillExePath}'),
       '/F /IM "' + ImageName + '"',
       '',
       SW_HIDE, ewWaitUntilTerminated,
       ResultCode);

  if ResultCode = 0 then
    Log('Successfully killed ' + ImageName + '.')
  else if ResultCode = TASKKILL_ERR_NOT_FOUND then
    Log('No running ' + ImageName + ' found (taskkill returned expected error code).')
  else
    // Log a warning, but don't abort the installation.
    Log(Format('Warning: taskkill for %s finished with unexpected exit code %d.', [ImageName, ResultCode]));
end;

function PathContains(const Paths, Entry: String): Boolean;
begin
  Result := Pos(';' + Uppercase(Entry) + ';', ';' + Uppercase(Paths) + ';') > 0;
end;

procedure WriteSystemPath(const Paths: String);
begin
  if RegWriteExpandStringValue(HKLM, ENVIRONMENT_KEY, 'Path', Paths) then
    Log('Set the system PATH to: ' + Paths)
  else
    Log('WARNING: Failed to write the system PATH.');
end;

procedure AddToSystemPath(const Entry: String);
var
  Paths: String;
begin
  if not RegQueryStringValue(HKLM, ENVIRONMENT_KEY, 'Path', Paths) then
    Log('WARNING: Could not read the system PATH. Leaving it unchanged.')
  else if not PathContains(Paths, Entry) then
    WriteSystemPath(Entry + ';' + Paths);
end;

procedure RemoveFromSystemPath(const Entry: String);
var
  Paths: String;
begin
  if not RegQueryStringValue(HKLM, ENVIRONMENT_KEY, 'Path', Paths) then
    Exit;
  if not PathContains(Paths, Entry) then
    Exit;

  Paths := ';' + Paths + ';';
  while PathContains(Paths, Entry) do
    Delete(Paths, Pos(';' + Uppercase(Entry) + ';', Uppercase(Paths)), Length(Entry) + 1);
  WriteSystemPath(Copy(Paths, 2, Length(Paths) - 2));
end;

procedure DeleteSystemEnvironmentVariable(const Name: String);
begin
  if RegDeleteValue(HKLM, ENVIRONMENT_KEY, Name) then
    Log('Deleted the system environment variable ' + Name + '.');
end;

procedure UninstallLegacyPipPackage(const ScriptDir: String);
var
  PipPath: String;
  ResultCode: Integer;
begin
  PipPath := AddBackslash(ScriptDir) + 'pip.exe';
  Log('Uninstalling the legacy kolibri Python package with: ' + PipPath);
  if not Exec(PipPath, 'uninstall --yes kolibri', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
    Log('WARNING: Could not run pip: ' + SysErrorMessage(ResultCode))
  else if ResultCode <> 0 then
    Log(Format('WARNING: pip uninstall failed with exit code %d.', [ResultCode]))
  else
    Log('Successfully uninstalled the legacy kolibri Python package.');
end;

// Kolibri 0.20 betas deleted the legacy uninstall key and left the rest behind,
// so KOLIBRI_SCRIPT_DIR also identifies a legacy install.
procedure CleanUpLegacyCommand();
var
  ScriptDir: String;
  HasScriptDir: Boolean;
begin
  HasScriptDir := RegQueryStringValue(HKLM, ENVIRONMENT_KEY, 'KOLIBRI_SCRIPT_DIR', ScriptDir);
  if not HasScriptDir and not RegKeyExists(HKLM, LEGACY_UNINSTALL_KEY) then
  begin
    Log('No legacy kolibri command found.');
    Exit;
  end;

  if HasScriptDir then
    UninstallLegacyPipPackage(ScriptDir);

  RemoveFromSystemPath('%KOLIBRI_SCRIPT_DIR%');
  DeleteSystemEnvironmentVariable('KOLIBRI_SCRIPT_DIR');
  DeleteSystemEnvironmentVariable('KOLIBRI_GUI_LANG');
  DeleteSystemEnvironmentVariable('KOLIBRI_INSTALLATION_TYPE');
  DeleteSystemEnvironmentVariable('KOLIBRI_INSTALLER_VERSION');
end;

// This procedure performs a forceful, silent cleanup of any legacy files and registry keys.
procedure ForcefullyCleanUpLegacyApp();
var
  LegacyInstallPath: String;
begin
  Log('Starting forceful cleanup of legacy application remnants.');

  // Check if the legacy application is registered as installed.
  if RegKeyExists(HKLM, LEGACY_UNINSTALL_KEY) then
  begin
    if RegQueryStringValue(HKLM, LEGACY_UNINSTALL_KEY, 'InstallLocation', LegacyInstallPath) then
    begin
      Log('Found legacy installation path in registry: ' + LegacyInstallPath);

      if DirExists(LegacyInstallPath) then
      begin
        Log('Legacy directory exists. Deleting...');
        if DelTree(LegacyInstallPath, True, True, True) then
          Log('Successfully deleted legacy installation directory.')
        else
          Log('WARNING: Could not delete legacy installation directory at: ' + LegacyInstallPath);
      end
      else
        Log('Legacy directory path found in registry, but it does not exist on disk: ' + LegacyInstallPath);
    end
    else
    begin
      Log('Could not read legacy InstallLocation from registry. The application files may remain if installed in a custom location.');
    end;

    Log('Deleting legacy uninstall registry key...');
    if RegDeleteKeyIncludingSubkeys(HKLM, LEGACY_UNINSTALL_KEY) then
      Log('Successfully deleted legacy uninstall registry key.')
    else
      Log('WARNING: Failed to delete legacy uninstall registry key.');
  end
  else
    Log('Legacy application uninstall key not found. No cleanup needed.');
  Log('Forceful legacy cleanup finished.');
end;

// This procedure moves user data from the legacy per-user location to the new system-wide location.
procedure MigrateLegacyUserData();
var
  SourcePath, DestPath, Params: String;
  ResultCode: Integer;
begin
  Log('Checking if legacy user data migration is needed.');

  // Condition 1: Only proceed if the legacy app was actually installed.
  if not RegKeyExists(HKLM, LEGACY_UNINSTALL_KEY) then
  begin
    Log('Legacy application not detected. Skipping user data migration.');
    Exit;
  end;

  // Define source and destination paths.
  SourcePath := GetEnv('USERPROFILE') + '\.kolibri';
  DestPath := ExpandConstant('{#KolibriDataDir}'); // Resolves to C:\ProgramData\kolibri

  // Condition 2: Check if the old data folder actually exists.
  if not DirExists(SourcePath) then
  begin
    Log('Legacy user data folder not found at: ' + SourcePath + '. No data to migrate.');
    Exit;
  end;

  // Condition 3: SAFETY CHECK: Abort migration if a database file already exists in the new data folder.  if FileExists(DestPath + '\db.sqlite3') then
  if FileExists(DestPath + '\db.sqlite3') then
  begin
    Log('WARNING: A database file (db.sqlite3) was found in the new data directory (' + DestPath + '). Migration will be skipped to prevent data loss.');
    Exit;
  end;


  Log('Legacy user data found at "' + SourcePath + '". Migrating to "' + DestPath + '".');

  // Use robocopy to move files.
  // /E        - Copies subdirectories, including empty ones.
  // /COPY:DAT - Copies data, attributes and timestamps, so files inherit the data folder's ACLs.
  //             /COPYALL would copy the profile's ACLs as explicit, inheritance-blocking entries
  //             that only grant the installing user, locking out the service and other users.
  // /MOVE     - Moves files and directories (deletes from source after copying).
  // /NJH      - No Job Header.
  // /NJS      - No Job Summary.
  Params := '"' + SourcePath + '" "' + DestPath + '" /E /COPY:DAT /MOVE /NJH /NJS';

  if Exec('robocopy.exe', Params, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
  begin
    // Robocopy returns codes < 8 for success (e.g., 1 means files were copied successfully).
    if ResultCode < 8 then
      Log('User data migration successful. Robocopy exit code: ' + IntToStr(ResultCode))
    else
    begin
      Log('ERROR: User data migration failed. Robocopy exit code: ' + IntToStr(ResultCode));
      // Even if robocopy runs but fails, we should inform the user.
      MsgBox(FmtMessage(CustomMessage('MigrationFailed'), [SourcePath, DestPath]), mbError, MB_OK);
    end
  end
  else
  begin
    // This block runs if robocopy.exe itself could not be found or executed.
    Log('ERROR: Failed to execute robocopy.exe. Ensure it is in the system PATH. Error code: ' + IntToStr(ResultCode));
    MsgBox(FmtMessage(CustomMessage('MigrationFailed'), [SourcePath, DestPath]), mbError, MB_OK);
  end;
end;

// Robust wrapper for executing external commands with error checking
procedure ExecChecked(const Filename, Params, WorkingDir: String; const Description: String);
var
   ResultCode: Integer;
begin
   Log(Format('Executing command: %s', [Description]));
   Log(Format('   -> File: %s', [Filename]));
   Log(Format('   -> Parameters: %s', [Params]));
   if not Exec(Filename, Params, WorkingDir, SW_HIDE, ewWaitUntilTerminated, ResultCode) then
   begin
      // if the process fails to launch
      Log(Format('ERROR: Failed to launch process for "%s". System Error: %s', [Description, SysErrorMessage(ResultCode)]));
      if not WizardSilent() then
         MsgBox(FmtMessage(CustomMessage('CriticalError'), [Description]), mbError, MB_OK);
      Abort;
   end;
   if ResultCode <> 0 then
   begin
      Log(Format('ERROR: Command "%s" failed with a non-zero exit code: %d.', [Description, ResultCode]));
      if not WizardSilent() then
         MsgBox(FmtMessage(CustomMessage('CommandError'), [Description, IntToStr(ResultCode)]), mbError, MB_OK);
      Abort;
   end
   else
   begin
      Log(Format('Command "%s" completed successfully.', [Description]));
   end;
end;

// Function to check if the OS is Windows 7, 8, or 8.1
function IsLegacyWindows(): Boolean;
var
  WinVersion: TWindowsVersion;
begin
  GetWindowsVersionEx(WinVersion);

  // Windows versions older than Windows 10 have a Major version number less than 10.
  // (e.g., Win 7 is 6.1, Win 8 is 6.2, Win 8.1 is 6.3)
  if WinVersion.Major < 10 then
  begin
    Log('Detected legacy Windows version');
    Result := True;
  end
  else
  begin
    Log('Detected modern Windows version');
    Result := False;
  end;
end;

// This function will be called by the [Run] section's "Check" parameter.
// It returns true ONLY if we should proceed with the WebView2 installation.
function ShouldInstallWebView2(): Boolean;
begin
  // We should install WebView2 if the OS is NOT a legacy version.
  Result := not IsLegacyWindows();
end;

// Check for existing versions and handle upgrade/downgrade/repair scenarios
function InitializeSetup(): Boolean;
var
   InstalledVersionString, InstallerVersionString: string;
   InstalledVersionPacked, InstallerVersionPacked: Int64;
   VersionDiff: Integer;
begin
   Result := True;
   InstallerVersionString := '{#AppVersion}';

   // Read installed version from registry
   if not RegQueryStringValue(HKLM, 'Software\Kolibri', 'Version', InstalledVersionString) then
   begin
      Log('No previous installation detected. Proceeding with a fresh install.');
      Exit; // No previous installation, proceed with fresh install
   end;

   Log(Format('Found installed version: %s. This installer version: %s.', [InstalledVersionString, InstallerVersionString]));

   // Parse both installer and installed version strings for comparison
   if (not StrToVersion(InstallerVersionString, InstallerVersionPacked)) or (not StrToVersion(InstalledVersionString, InstalledVersionPacked)) then
   begin
      Log('ERROR: Could not parse version strings for comparison.');
      Log(Format('  -> Installer Version String: "%s"', [InstallerVersionString]));
      Log(Format('  -> Installed Version String: "%s"', [InstalledVersionString]));
      if not WizardSilent() then
         MsgBox(CustomMessage('VersionParseError'), mbError, MB_OK);
      Result := False;
      Exit;
   end;

   // Log packed version values for debugging
   Log(Format('Packed installer version: %d. Packed installed version: %d.', [InstallerVersionPacked, InstalledVersionPacked]));

   VersionDiff := ComparePackedVersion(InstallerVersionPacked, InstalledVersionPacked);

   if VersionDiff < 0 then
   begin
      Log(Format('Downgrade detected. Installed version %s is newer than installer version %s. Aborting.', [InstalledVersionString, InstallerVersionString]));
      if not WizardSilent() then
         MsgBox(FmtMessage(CustomMessage('NewerVersionInstalled'), [InstalledVersionString, InstallerVersionString]), mbInformation, MB_OK);
      Result := False;
   end
   else if VersionDiff = 0 then
   begin
      Log('Same version detected. Proposing a repair/reinstall.');
      if not WizardSilent() then
      begin
         if MsgBox(FmtMessage(CustomMessage('SameVersionInstalled'), ['{#AppName}']), mbConfirmation, MB_YESNO) <> IDYES then
            Result := False;
      end;
   end
   else // VersionDiff > 0
   begin
      Log('Older version detected. Proposing an upgrade.');
      if not WizardSilent() then
      begin
         if MsgBox(FmtMessage(CustomMessage('OlderVersionInstalled'), [InstalledVersionString]), mbConfirmation, MB_YESNO) <> IDYES then
            Result := False;
      end;
   end;
end;

// Pre-installation cleanup to unlock files for upgrades
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Log('Setup is preparing to install. Attempting to stop the Kolibri service if it exists...');
  // Unlike sc stop, net stop waits for the service to reach STOPPED.
  Exec(ExpandConstant(NET_EXE_PATH), 'stop "{#ServiceName}"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  if ResultCode = 0 then
    Log('Service "{#ServiceName}" stopped successfully.')
  else
    Log(Format('Command "net stop" finished with exit code %d. This is normal if the service was not running.', [ResultCode]));

  // Force-kill any running UI processes and kolibri commands
  KillProcesses('{#AppExeName}');
  KillProcesses('{#CommandExeName}');

  // taskkill returns before the processes exit, and Restart Manager aborts a
  // silent install while any of them still holds a file.
  Exec(ExpandConstant('{#PowershellExePath}'),
       '{#WaitForExitParams}',
       '',
       SW_HIDE, ewWaitUntilTerminated,
       ResultCode);

  Result := '';
end;

// Check if Windows service is installed
function IsServiceInstalled(const ServiceName: string): Boolean;
var
  ResultCode: Integer;
begin
  // Use 'sc.exe query' - non-zero exit code means service doesn't exist
  // Don't use ExecChecked since non-zero exit code is expected for missing services
  Exec(ExpandConstant(SC_EXE_PATH), 'query "' + ServiceName + '"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := (ResultCode = 0);
  if Result then
    Log(Format('Checked for service "%s". Exists: yes. (sc.exe query exit code: %d)', [ServiceName, ResultCode]))
  else
    Log(Format('Checked for service "%s". Exists: no. (sc.exe query exit code: %d)', [ServiceName, ResultCode]));
end;

// Configure service after file installation
procedure CurStepChanged(CurStep: TSetupStep);
var
  SC, BinPath: String;
  ResultCode: Integer;
begin
  // Only act after file installation is complete
  if (CurStep = ssPostInstall) then
  begin
    // Pre-expand constants for clarity
    SC := ExpandConstant(SC_EXE_PATH);
    BinPath := '"\"' + ExpandConstant('{app}\{#AppExeName}') + '\" --run-as-service"';

    Log('Post-install step: Installing or updating the Kolibri service...');

    // STEP 1: Install or update the service definition, but DO NOT start it yet.
    if not IsServiceInstalled('{#ServiceName}') then
    begin
      Log('Service "{#ServiceName}" not found. Performing fresh installation...');
      ExecChecked(SC, 'create "{#ServiceName}" binPath= ' + BinPath, '', 'Install {#ServiceName} Service');
    end;

    // STEP 2: Apply common service configuration and directory permissions.
    // This is important so the migration step can write to the ProgramData folder.
    Log('Applying common service configuration...');
    ExecChecked(SC, 'config "{#ServiceName}" binPath= ' + BinPath + ' obj= "NT AUTHORITY\LocalService" password= ""', '', 'Set Service Executable and User');
    ExecChecked(SC, 'description "{#ServiceName}" "This service runs the Kolibri server in the background"', '', 'Set Service Description');
    ExecChecked(ExpandConstant(ICACLS_EXE_PATH), '"' + ExpandConstant('{#KolibriDataDir}') + '" /grant "NT AUTHORITY\LocalService":(OI)(CI)M /T', '', 'Grant Permissions to Data Folder for Service');
    ExecChecked(ExpandConstant(ICACLS_EXE_PATH), '"' + ExpandConstant('{#KolibriDataDir}') + '" /grant "Users":(OI)(CI)M /T', '', 'Grant Permissions to Data Folder for Users');

    // STEP 3: Handle legacy migration and cleanup.
    // This is now safe to do because the service has not started and the data directory is empty.
    Log('Starting legacy migration and cleanup...');
    // Attempt to terminate the running legacy application process to unlock files.
    KillProcesses('Kolibri.exe');
    MigrateLegacyUserData();
    CleanUpLegacyCommand();
    ForcefullyCleanUpLegacyApp();
    Log('Data migration complete.');
    AddToSystemPath(ExpandConstant('{app}'));

    // Conditionally set the service start type based on user selection
    if (WizardIsTaskSelected('installservice')) then
    begin
      Log('User selected to enable the service. Setting to Auto-Start and starting it.');
      ExecChecked(SC, 'config "{#ServiceName}" start= auto', '', 'Set Service Start Type to Automatic');
      ExecChecked(SC, 'start "{#ServiceName}"', '', 'Start {#ServiceName} Service');
    end
    else
    begin
      Log('User did not select to enable the service. Setting to Disabled.');
      // Stop the service first, in case it was running from a previous installation.
      Exec(SC, 'stop "{#ServiceName}"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
      if ResultCode = 0 then
        Log('Service was running and has been stopped.')
      else
        Log(Format('sc stop finished with code %d. This is normal if the service was not running.', [ResultCode]));

      // Set the service to be disabled.
      ExecChecked(SC, 'config "{#ServiceName}" start= disabled', '', 'Set Service Start Type to Disabled');
    end;
    Log('Service configuration completed successfully.');
    // Add tray icon to startup if service is enabled
    if (WizardIsTaskSelected('installservice')) then
    begin
      Log('Adding tray icon to startup for all users.');
      // Add to HKLM Run key for all users
      RegWriteStringValue(HKLM, 'SOFTWARE\Microsoft\Windows\CurrentVersion\Run',
        'KolibriTray', ExpandConstant('"{app}\{#AppExeName}" --tray-only'));
    end
    else
    begin
      // Remove from startup if exists
      RegDeleteValue(HKLM, 'SOFTWARE\Microsoft\Windows\CurrentVersion\Run', 'KolibriTray');
    end;

    // Handle the desktop icon based on user selection during upgrades/repairs.
    if not WizardIsTaskSelected('desktopicon') then
    begin
      if FileExists(ExpandConstant('{commondesktop}\Kolibri.lnk')) then
      begin
        Log('User opted not to create a desktop icon. Removing existing shortcut.');
        if DeleteFile(ExpandConstant('{commondesktop}\Kolibri.lnk')) then
            Log('Successfully removed the old desktop shortcut.')
        else
            Log('WARNING: Failed to delete the old desktop shortcut.');
      end;
    end
    else
    begin
        // If the user checked the box, the [Icons] section will create/overwrite it.
        Log('User opted to create a desktop icon. The [Icons] section will manage it.');
    end;
  end;
end;

// Check if WebView2 Runtime is installed to avoid unnecessary installer run
function IsWebView2Installed(): Boolean;
var
    Version: String;
begin
    if RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{#WebView2RuntimeGuid}', 'pv', Version) then
    begin
        Log('Found WebView2 Runtime version ' + Version + ' (system-wide).');
        Result := True;
    end
    else if RegQueryStringValue(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\{#WebView2RuntimeGuid}', 'pv', Version) then
    begin
        Log('Found WebView2 Runtime version ' + Version + ' (per-user).');
        Result := True;
    end
    else
    begin
        Log('WebView2 Runtime not found. The installer will be run.');
        Result := False;
    end;
end;

var
  g_DeleteUserData: Boolean;

function InitializeUninstall(): Boolean;
begin
  // Default to NOT deleting user data unless the user explicitly agrees.
  g_DeleteUserData := False;

  if MsgBox(CustomMessage('ConfirmUninstallData'),
    mbConfirmation, MB_YESNO) = IDYES then
  begin
    g_DeleteUserData := True;
    Log('User has opted to delete all user data upon uninstallation.');
  end else
  begin
    Log('User has opted to keep user data upon uninstallation.');
  end;

  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  // Inno Setup 6.6.1 announces environment changes before usPostUninstall.
  if (CurUninstallStep = usUninstall) then
    RemoveFromSystemPath(ExpandConstant('{app}'));

  // The CurUninstallStepChanged event fires at different stages of the uninstallation.
  // User data is only deleted after all files have been removed.
  if (CurUninstallStep = usPostUninstall) then
  begin
    if g_DeleteUserData then
    begin
      Log('Executing post-uninstall step: removing user data directory.');
      if DelTree(ExpandConstant('{#KolibriDataDir}'), True, True, True) then
      begin
        Log('Successfully deleted user data directory: ' + ExpandConstant('{#KolibriDataDir}'));
      end
      else
      begin
        Log('WARNING: Failed to delete user data directory: ' + ExpandConstant('{#KolibriDataDir}') +
            '. It may be in use by another process, or permissions may have been altered.');
      end;
    end;
  end;
end;
