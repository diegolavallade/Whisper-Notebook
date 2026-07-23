#ifndef AppVersion
  #define AppVersion "0.3.0-beta.3"
#endif
#ifndef StageDir
  #define StageDir "..\..\artifacts\windows\stage"
#endif
#ifndef OutputDir
  #define OutputDir "..\..\release\windows"
#endif
#ifndef AdvancedEngineAvailable
  #define AdvancedEngineAvailable 1
#endif

#define AppName "Whisper Notebook"
#define AppExeName "WhisperNotebook.exe"
#define WebViewClientId "{F1E7E24E-65B3-4AEE-8632-8D1B9F6B7B53}"

[Setup]
AppId={{71396365-6D86-4C08-BE3F-9A54041467E9}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Whisper Notebook
AppPublisherURL=https://github.com/diegolavallade/Whisper-Notebook
AppSupportURL=https://github.com/diegolavallade/Whisper-Notebook/issues
AppUpdatesURL=https://github.com/diegolavallade/Whisper-Notebook/releases
DefaultDirName={localappdata}\Programs\Whisper Notebook
DefaultGroupName=Whisper Notebook
DisableProgramGroupPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#OutputDir}
OutputBaseFilename=WhisperNotebook-Setup-{#AppVersion}-win-x64
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
CloseApplicationsFilter={#AppExeName}
RestartApplications=no
AppMutex=Local\WhisperNotebook.Desktop
UninstallDisplayIcon={app}\{#AppExeName}
SetupLogging=yes
UsePreviousAppDir=yes
UsePreviousGroup=yes
UsePreviousTasks=yes
ChangesAssociations=no

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Types]
Name: "recommended"; Description: "Recomendada"
Name: "full"; Description: "Completa"
Name: "custom"; Description: "Personalizada"; Flags: iscustom

[Components]
Name: "core"; Description: "Aplicación y motor local ligero"; Types: recommended full custom; Flags: fixed
#if AdvancedEngineAvailable
Name: "advanced"; Description: "Motor local avanzado (whisper-ctranslate2 y CTranslate2)"; Types: full
Name: "advanced\faster_base"; Description: "Modelo Base avanzado para CTranslate2 (148 MB)"; Types: full
#endif
Name: "models"; Description: "Modelos de transcripción local"; Types: recommended full
Name: "models\cpp_base"; Description: "Base cuantizado, recomendado (60 MB)"; Types: recommended full
Name: "models\cpp_tiny"; Description: "Tiny cuantizado, más rápido (32 MB)"
Name: "models\cpp_small"; Description: "Small cuantizado, mayor precisión (190 MB)"

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"; Flags: unchecked

[Dirs]
Name: "{localappdata}\WhisperNotebook"
Name: "{localappdata}\WhisperNotebook\models"

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Excludes: "\prerequisites\*,\resources\advanced-python\*"; Flags: ignoreversion recursesubdirs; Components: core
#if AdvancedEngineAvailable
Source: "{#StageDir}\resources\advanced-python\*"; DestDir: "{app}\resources\advanced-python"; Flags: ignoreversion recursesubdirs; Components: advanced
#endif

Source: "{#StageDir}\prerequisites\MicrosoftEdgeWebview2Setup.exe"; DestDir: "{tmp}"; DestName: "MicrosoftEdgeWebview2Setup.exe"; Hash: "0223fa1e8d5bd5e4344fb8734e60d088e79f262c0a24444d01f240bc996f04e5"; Flags: ignoreversion deleteafterinstall; Check: NeedsWebView2

Source: "https://huggingface.co/ggerganov/whisper.cpp/resolve/f281eb45af861ab5e5297d23694b7d46e090c02c/ggml-tiny-q5_1.bin?download=true"; DestDir: "{localappdata}\WhisperNotebook\models"; DestName: "ggml-tiny-q5_1.bin"; ExternalSize: 32152673; Hash: "818710568da3ca15689e31a743197b520007872ff9576237bda97bd1b469c3d7"; Flags: external download ignoreversion onlyifdoesntexist uninsneveruninstall; Components: models\cpp_tiny
Source: "https://huggingface.co/ggerganov/whisper.cpp/resolve/f281eb45af861ab5e5297d23694b7d46e090c02c/ggml-base-q5_1.bin?download=true"; DestDir: "{localappdata}\WhisperNotebook\models"; DestName: "ggml-base-q5_1.bin"; ExternalSize: 59707625; Hash: "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898"; Flags: external download ignoreversion onlyifdoesntexist uninsneveruninstall; Components: models\cpp_base
Source: "https://huggingface.co/ggerganov/whisper.cpp/resolve/f281eb45af861ab5e5297d23694b7d46e090c02c/ggml-small-q5_1.bin?download=true"; DestDir: "{localappdata}\WhisperNotebook\models"; DestName: "ggml-small-q5_1.bin"; ExternalSize: 190085487; Hash: "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb"; Flags: external download ignoreversion onlyifdoesntexist uninsneveruninstall; Components: models\cpp_small

#if AdvancedEngineAvailable
Source: "https://huggingface.co/Systran/faster-whisper-base/resolve/ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66/config.json?download=true"; DestDir: "{localappdata}\WhisperNotebook\models\faster-whisper-base"; DestName: "config.json"; ExternalSize: 2309; Hash: "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a"; Flags: external download ignoreversion onlyifdoesntexist uninsneveruninstall; Components: advanced\faster_base
Source: "https://huggingface.co/Systran/faster-whisper-base/resolve/ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66/model.bin?download=true"; DestDir: "{localappdata}\WhisperNotebook\models\faster-whisper-base"; DestName: "model.bin"; ExternalSize: 145217532; Hash: "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9"; Flags: external download ignoreversion onlyifdoesntexist uninsneveruninstall; Components: advanced\faster_base
Source: "https://huggingface.co/Systran/faster-whisper-base/resolve/ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66/tokenizer.json?download=true"; DestDir: "{localappdata}\WhisperNotebook\models\faster-whisper-base"; DestName: "tokenizer.json"; ExternalSize: 2203239; Hash: "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"; Flags: external download ignoreversion onlyifdoesntexist uninsneveruninstall; Components: advanced\faster_base
Source: "https://huggingface.co/Systran/faster-whisper-base/resolve/ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66/vocabulary.txt?download=true"; DestDir: "{localappdata}\WhisperNotebook\models\faster-whisper-base"; DestName: "vocabulary.txt"; ExternalSize: 459861; Hash: "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"; Flags: external download ignoreversion onlyifdoesntexist uninsneveruninstall; Components: advanced\faster_base
#endif

[Icons]
Name: "{group}\Whisper Notebook"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\Whisper Notebook"; Filename: "{app}\{#AppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Instalando Microsoft Edge WebView2..."; Flags: waituntilterminated runhidden; Check: NeedsWebView2
Filename: "{app}\{#AppExeName}"; Description: "Abrir Whisper Notebook"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[Code]
function HasWebView2Version(RootKey: Integer; SubKey: String): Boolean;
var
  Version: String;
begin
  Result :=
    RegQueryStringValue(RootKey, SubKey, 'pv', Version) and
    (Version <> '') and
    (Version <> '0.0.0.0');
end;

function NeedsWebView2(): Boolean;
var
  ClientKey: String;
begin
  ClientKey := 'Software\Microsoft\EdgeUpdate\Clients\{#WebViewClientId}';
  Result := not (
    HasWebView2Version(HKCU, ClientKey) or
    HasWebView2Version(HKLM32, ClientKey) or
    HasWebView2Version(HKLM64, ClientKey)
  );
end;
