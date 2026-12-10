#define Name "DFUassistant"
#ifndef Version
  #define Version "1.0.0"
#endif
#ifndef RuntimeDir
  #error Run build-windows.ps1 to stage the runtime.
#endif
[Setup]
AppId=DFUassistant
AppName={#Name}
AppVersion={#Version}
AppPublisher=DFUassistant
SetupIconFile=dfuassistant.ico
DefaultDirName={localappdata}\Programs\DFUassistant
DefaultGroupName=DFUassistant
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=DFUassistant-{#Version}-win
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
PrivilegesRequired=lowest
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
UninstallDisplayIcon={app}\dfuassistant.ico
VersionInfoVersion={#Version}.0
VersionInfoDescription=DFUassistant Setup

[Files]
Source: "{#RuntimeDir}\*"; DestDir: "{app}\runtime"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dfu_guide.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\win_usb.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\win_recovery.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\VERSION"; DestDir: "{app}"; Flags: ignoreversion
Source: "dfuassistant.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "dfuassistant.png"; DestDir: "{app}"; Flags: ignoreversion
Source: "dfuassistant-header.png"; DestDir: "{app}"; Flags: ignoreversion
Source: "dfuassistant-header@2x.png"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\DFUassistant"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-E -s -B ""{app}\dfu_guide.py"""; WorkingDir: "{app}"; IconFilename: "{app}\dfuassistant.ico"; IconIndex: 0
Name: "{autodesktop}\DFUassistant"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-E -s -B ""{app}\dfu_guide.py"""; WorkingDir: "{app}"; IconFilename: "{app}\dfuassistant.ico"; IconIndex: 0

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-E -s -B ""{app}\dfu_guide.py"""; WorkingDir: "{app}"; Description: "Start DFUassistant"; Flags: nowait postinstall skipifsilent
