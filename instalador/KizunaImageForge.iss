#ifndef AppVersion
  #error Pase AppVersion desde compilar.py
#endif

; Único setup, para usuarios nuevos y para actualizar: el programa, la APK, todas las fichas de personajes con
; retrato, las LoRA propias y el instructivo de esta versión. Todo queda en una sola carpeta ({app}): el programa crea
; {app}\datos y el asistente baja el motor a {app}\motor. Desinstalar no borra datos ni motor. No trae motor, modelos, imágenes ni configuración:
; el asistente descarga y configura todo. compilar.py arma build\setup en cada compilación.
; Dos tipos de instalación (página «Tipo de instalación», o /PORTABLE=1 en silencio):
;   Normal: desinstalador en Programas, menú Inicio, regla del Firewall, inicio del puente móvil con Windows y tarea del actualizador.
;   Portable: solo la carpeta (con portable.txt adentro): sin desinstalador, sin registro, sin tareas ni menú Inicio.
;   El programa abre el Firewall él mismo y se actualiza con el programa abierto.
; En los dos se elige la carpeta del programa y la del motor y los modelos (/MOTOR="..." en silencio), que puede ir
; en otro disco: queda en carpeta-motor.txt y el asistente descarga ahí.
#define Art "arte_completo"
#define Extras "..\build\setup"

[Setup]
AppId={{D050AA93-E558-4868-86BB-98495445D201}
AppName=Kizuna Image Forge
AppVersion={#AppVersion}
AppVerName=Kizuna Image Forge {#AppVersion}
UninstallDisplayName=Kizuna Image Forge {#AppVersion}
AppPublisher=Kizuna Image Forge
DefaultDirName={code:CarpetaAnterior}
DefaultGroupName=Kizuna Image Forge
Uninstallable=not EsPortable
CreateUninstallRegKey=not EsPortable
; Con permisos de administrador (lo pide al abrirlo): crea la regla del Firewall al terminar. La carpeta, los accesos y
; la entrada de Programas siguen siendo del usuario que instala, como en las versiones anteriores.
PrivilegesRequired=admin
; /CURRENTUSER instala sin pedir administrador (pensado para la portable y las pruebas sin UAC).
PrivilegesRequiredOverridesAllowed=commandline
UsedUserAreasWarning=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableProgramGroupPage=yes
DisableWelcomePage=no
DisableDirPage=no
OutputDir=..\dist\windows
OutputBaseFilename=KizunaImageForge-Setup-{#AppVersion}
SetupIconFile={#Art}\setup.ico
UninstallDisplayIcon={app}\KizunaImageForge.exe
#ifdef Rapido
; Setup para instalar en esta PC (compilar.py setup --sin-publicar): comprime en segundos, en varios hilos.
Compression=lzma2/fast
LZMANumBlockThreads=8
#else
Compression=lzma2
LZMANumBlockThreads=4
#endif
LZMAUseSeparateProcess=yes
SolidCompression=yes
WizardStyle=modern dark
WizardBackColor=#0c1734
WizardBackColorDynamicDark=#0c1734
WizardImageBackColor=#0c1734
WizardSmallImageBackColor=#0c1734
WizardImageFile={#Art}\bienvenida_100.png,{#Art}\bienvenida_125.png,{#Art}\bienvenida_150.png,{#Art}\bienvenida_175.png,{#Art}\bienvenida_200.png,{#Art}\bienvenida_225.png,{#Art}\bienvenida_250.png
WizardSmallImageFile={#Art}\icono_100.png,{#Art}\icono_125.png,{#Art}\icono_150.png,{#Art}\icono_175.png,{#Art}\icono_200.png,{#Art}\icono_225.png,{#Art}\icono_250.png
CloseApplications=yes
RestartApplications=no
; Página «Créditos» (los proyectos y modelos en los que se apoya la app) antes de instalar; también queda en {app}.
InfoBeforeFile={#Extras}\Creditos.txt

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Messages]
es.WelcomeLabel1=Bienvenido a Kizuna Image Forge
es.WelcomeLabel2=Este asistente instalará Kizuna Image Forge en tu PC, con la lista completa de personajes, la app para el celular y un instructivo de uso.%n%nAl abrirlo por primera vez, el asistente de configuración descarga el motor y los modelos (unos 16 GB, hace falta internet), ofrece bajar las LoRA de los personajes y te guía para conectar el celular. Cada paso se puede omitir y completar después.%n%nRecomendado: Windows 10 u 11 de 64 bits, placa de video NVIDIA con 8 GB y unos 35 GB libres en el disco.
es.FinishedHeadingLabel=Kizuna Image Forge está listo
es.FinishedLabel=Abrí Kizuna Image Forge: el asistente de configuración descarga el motor y los modelos y deja todo listo. Si lo cerrás antes de terminar, vuelve a aparecer la próxima vez. El instructivo explica cómo usar el programa y la app del celular.
es.FinishedLabelNoIcons=Kizuna Image Forge se instaló correctamente.
es.WizardInfoBefore=Créditos
es.InfoBeforeLabel=Kizuna Image Forge se apoya en el trabajo de estos proyectos, modelos y personas.
es.InfoBeforeClickLabel=Cuando termines de leer, hacé clic en Siguiente.

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"
; «Servicios en segundo plano» de Ajustes, marcada por defecto. Si ya está instalado, arranca como esté en Ajustes
; (CurPageChanged); las actualizaciones en silencio no la tocan.
Name: "segundoplano"; Description: "Servicios en segundo plano: el puente móvil arranca al encender la PC, sin iniciar sesión en Windows"; Check: not EsPortable
; La conexión propia del puente (puente/conector.py): el asistente se abre en ese paso para entrar a la cuenta.
Name: "funnel"; Description: "Usar el celular fuera de casa: conexión HTTPS propia, sin instalar Tailscale (se termina de configurar al abrir el programa)"; Flags: unchecked; Check: not EsPortable

[Files]
Source: "{#Art}\banner.png"; Flags: dontcopy
Source: "firewall.ps1"; DestDir: "{tmp}"; Flags: deleteafterinstall
Source: "rivatuner.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\windows\{#AppVersion}\KizunaImageForge\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Extras}\Instructivo.html"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Extras}\Creditos.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Extras}\fichas\*"; DestDir: "{app}\fichas"; Flags: recursesubdirs createallsubdirs ignoreversion

[InstallDelete]
; Hasta 1.6.40 el programa se llamaba Anime Studio Nuevo: se borran el exe y los accesos con el nombre viejo.
Type: files; Name: "{app}\AnimeStudioNuevo.exe"
Type: files; Name: "{userprograms}\Anime Studio Nuevo.lnk"
Type: files; Name: "{userprograms}\Instructivo de Anime Studio Nuevo.lnk"
Type: files; Name: "{userdesktop}\Anime Studio Nuevo.lnk"

[Icons]
Name: "{userprograms}\Kizuna Image Forge"; Filename: "{app}\KizunaImageForge.exe"; Check: not EsPortable
Name: "{userprograms}\Instructivo de Kizuna Image Forge"; Filename: "{app}\Instructivo.html"; Check: not EsPortable
Name: "{userdesktop}\Kizuna Image Forge"; Filename: "{app}\KizunaImageForge.exe"; Tasks: desktopicon

[Run]
; Al terminar: regla del Firewall para el programa instalado, así Windows no pregunta «Permitir o Rechazar» cada vez.
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{tmp}\firewall.ps1"" -Programa ""{app}\KizunaImageForge.exe"""; StatusMsg: "Agregando la regla del Firewall de Windows…"; Flags: runhidden waituntilterminated; Check: not EsPortable
; Estabilidad: perfil de RivaTuner sin hooking para el programa y el motor (su DLL estaba en el cierre del 12-12-2026).
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\rivatuner.ps1"""; StatusMsg: "Ajustando RivaTuner para Kizuna Image Forge…"; Flags: runhidden waituntilterminated
; Actualizador automático: tarea programada que instala sola cada versión nueva publicada en GitHub.
Filename: "{app}\KizunaImageForge.exe"; Parameters: "--registrar-actualizador{code:ArgPuente}"; StatusMsg: "Activando las actualizaciones automáticas y el inicio del puente móvil…"; Flags: runhidden waituntilterminated; Check: not EsPortable
; Actualización automática (/ABRIR=ventana|bandeja|puente): vuelve a abrir el programa como estaba.
Filename: "{app}\KizunaImageForge.exe"; Parameters: "{code:ArgsAbrir}"; Flags: nowait; Check: AbrirTrasActualizar
Filename: "{app}\KizunaImageForge.exe"; Description: "Abrir Kizuna Image Forge"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Instructivo.html"; Description: "Leer el instructivo"; Flags: shellexec nowait postinstall skipifsilent unchecked runasoriginaluser

[UninstallRun]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -WindowStyle Hidden -Command ""Get-NetFirewallApplicationFilter | Where-Object Program -eq '{app}\KizunaImageForge.exe' | Get-NetFirewallRule | Remove-NetFirewallRule; Get-NetFirewallRule -Group 'Kizuna Image Forge' | Remove-NetFirewallRule; Get-NetFirewallRule -Group 'Anime Studio Nuevo' -ErrorAction SilentlyContinue | Remove-NetFirewallRule"""; Flags: runhidden waituntilterminated; RunOnceId: "QuitarFirewall"
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ""{app}\rivatuner.ps1"" -Quitar"; Flags: runhidden waituntilterminated; RunOnceId: "QuitarRivaTuner"
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /TN ""Kizuna Image Forge"" /F"; Flags: runhidden waituntilterminated; RunOnceId: "QuitarInicio"
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /TN ""Kizuna Image Forge (puente)"" /F"; Flags: runhidden waituntilterminated; RunOnceId: "QuitarInicioPuente"
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /TN ""Kizuna Image Forge (encendido)"" /F"; Flags: runhidden waituntilterminated; RunOnceId: "QuitarEncendidoPuente"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=KizunaImageForge.Funnel"; Flags: runhidden waituntilterminated; RunOnceId: "QuitarReglaFunnel"
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /TN ""Kizuna Image Forge (actualizador)"" /F"; Flags: runhidden waituntilterminated; RunOnceId: "QuitarActualizador"
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /TN ""Anime Studio Nuevo"" /F"; Flags: runhidden waituntilterminated; RunOnceId: "QuitarInicioViejo"
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /TN ""Anime Studio Nuevo (actualizador)"" /F"; Flags: runhidden waituntilterminated; RunOnceId: "QuitarActualizadorViejo"

[Code]
const
  ClaveDesinstalar = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{D050AA93-E558-4868-86BB-98495445D201}_is1';
  GB = 1024 * 1024 * 1024;

var
  PaginaTipo: TInputOptionWizardPage;
  PaginaMotor: TInputDirWizardPage;
  CarpetaNormal, CarpetaPortable, MotorPropuesto: String;
  SegundoPlanoLeido: Boolean;

// Portable: lo eligió en la página o vino /PORTABLE=1 (las actualizaciones de una portable lo pasan siempre).
function EsPortable: Boolean;
begin
  if PaginaTipo <> nil then
    Result := PaginaTipo.Values[1]
  else
    Result := ExpandConstant('{param:PORTABLE|0}') = '1';
end;

function SinBarra(Carpeta: String): String;
begin
  Result := RemoveBackslashUnlessRoot(Trim(Carpeta));
end;

function MotorDentro(App: String): String;
begin
  Result := AddBackslash(SinBarra(App)) + 'motor';
end;

// Carpeta del motor: la de la página, la de /MOTOR=, o la que se eligió al instalar antes (carpeta-motor.txt).
function MotorGuardado(App: String): String;
var
  Guardada: AnsiString;
begin
  Result := '';
  if LoadStringFromFile(AddBackslash(App) + 'carpeta-motor.txt', Guardada) then
    Result := SinBarra(UTF8Decode(String(Guardada)));
  if Result = '' then
    Result := MotorDentro(App);
end;

function CarpetaMotor(App: String): String;
begin
  if (PaginaMotor <> nil) and not WizardSilent then
    Result := SinBarra(PaginaMotor.Values[0])
  else
  begin
    Result := SinBarra(ExpandConstant('{param:MOTOR|}'));
    if Result = '' then
      Result := MotorGuardado(App);
  end;
  if Result = '' then
    Result := MotorDentro(App);
end;

function PortableInicial: Boolean;
begin
  Result := (ExpandConstant('{param:PORTABLE|0}') = '1') or
    FileExists(AddBackslash(WizardDirValue) + 'portable.txt');
end;

// Actualizando desde 1.6.37 o anterior, la carpeta quedó registrada en HKCU (el setup nuevo mira HKLM): se reusa.
function CarpetaAnterior(Param: String): String;
begin
  if not RegQueryStringValue(HKCU, ClaveDesinstalar, 'Inno Setup: App Path', Result) or (Result = '') then
    Result := ExpandConstant('{localappdata}\Programs\Kizuna Image Forge');
end;

function AbrirTrasActualizar: Boolean;
var
  Modo: String;
begin
  Modo := Lowercase(ExpandConstant('{param:ABRIR|}'));
  Result := (Modo = 'ventana') or (Modo = 'bandeja') or (Modo = 'puente');
end;

procedure CurPageChanged(CurPageID: Integer);
var
  Valor: String;
begin
  if (CurPageID <> wpSelectTasks) or SegundoPlanoLeido or EsPortable then
    Exit;
  SegundoPlanoLeido := True;
  Valor := Lowercase(GetIniString('segundo_plano', 'activo', '', ExpandConstant('{app}\datos\preferencias.ini')));
  if Valor = 'false' then
    WizardSelectTasks('!segundoplano')
  else if Valor = 'true' then
    WizardSelectTasks('segundoplano');
  if Lowercase(GetIniString('funnel', 'propio', '', ExpandConstant('{app}\datos\preferencias.ini'))) = 'true' then
    WizardSelectTasks('funnel');
end;

function ArgPuente(Param: String): String;
begin
  if WizardSilent then
    Result := ''
  else if WizardIsTaskSelected('segundoplano') then
    Result := ' --segundo-plano si'
  else
    Result := ' --segundo-plano no';
  if not WizardSilent and WizardIsTaskSelected('funnel') then
    Result := Result + ' --funnel-propio si';
end;

function ArgsAbrir(Param: String): String;
var
  Modo: String;
begin
  Modo := Lowercase(ExpandConstant('{param:ABRIR|}'));
  if Modo = 'bandeja' then
    Result := '--bandeja'
  else if Modo = 'puente' then
    Result := '--solo-puente'
  else
    Result := '';
end;

function GetVolumeInformation(lpRootPathName, lpVolumeNameBuffer: String; nVolumeNameSize: DWORD;
  var lpVolumeSerialNumber, lpMaximumComponentLength, lpFileSystemFlags: DWORD; lpFileSystemNameBuffer: String;
  nFileSystemNameSize: DWORD): Boolean; external 'GetVolumeInformationW@kernel32.dll stdcall';

// FAT y FAT32 (pendrives y discos externos de fábrica) no guardan archivos de más de 4 GB, y varios modelos lo son.
function EsFAT(Carpeta: String): Boolean;
var
  Nombre, Sistema: String;
  Serie, Largo, Marcas: DWORD;
begin
  Nombre := StringOfChar(' ', 261);
  Sistema := StringOfChar(' ', 261);
  Result := GetVolumeInformation(AddBackslash(ExtractFileDrive(Carpeta)), Nombre, 261, Serie, Largo, Marcas,
    Sistema, 261) and (Pos('FAT', Uppercase(Copy(Trim(Sistema), 1, 3))) = 1);
end;

function LibreGB(Carpeta: String): Int64;
var
  Libre, Total: Int64;
begin
  if GetSpaceOnDisk64(AddBackslash(ExtractFileDrive(Carpeta)), Libre, Total) then
    Result := Libre div GB
  else
    Result := -1;
end;

// Cuánto hace falta en cada unidad: el motor y los modelos son unos 20 GB; programa, personajes, LoRA,
// entrenamientos e imágenes, unos 15. En la misma unidad, 35.
function FaltaEspacio(Carpeta: String; Necesita: Int64; Que: String): Boolean;
var
  Libre: Int64;
begin
  Libre := LibreGB(Carpeta);
  Result := (Libre >= 0) and (Libre < Necesita) and (SuppressibleMsgBox('En la unidad ' + ExtractFileDrive(Carpeta) +
    ' quedan ' + IntToStr(Libre) + ' GB libres y ' + Que + ' necesita unos ' + IntToStr(Necesita) +
    ' GB: conviene elegir otro disco.' + #13#10#13#10 + '¿Seguir con esta carpeta?', mbConfirmation, MB_YESNO,
    IDNO) <> IDYES);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Motor: String;
begin
  Result := True;
  if WizardSilent then
    Exit;
  if (PaginaTipo <> nil) and (CurPageID = PaginaTipo.ID) then
  begin
    // Propone la carpeta del tipo elegido, salvo que ya la haya cambiado a mano.
    if PaginaTipo.Values[1] and SameText(SinBarra(WizardForm.DirEdit.Text), SinBarra(CarpetaNormal)) then
      WizardForm.DirEdit.Text := CarpetaPortable
    else if PaginaTipo.Values[0] and SameText(SinBarra(WizardForm.DirEdit.Text), SinBarra(CarpetaPortable)) then
      WizardForm.DirEdit.Text := CarpetaNormal;
  end
  else if CurPageID = wpSelectDir then
  begin
    // Propone el motor dentro de la carpeta elegida, salvo que ya haya elegido otra.
    if (PaginaMotor.Values[0] = '') or SameText(SinBarra(PaginaMotor.Values[0]), SinBarra(MotorPropuesto)) then
    begin
      MotorPropuesto := MotorGuardado(WizardDirValue);
      PaginaMotor.Values[0] := MotorPropuesto;
    end;
  end
  else if CurPageID = PaginaMotor.ID then
  begin
    Motor := SinBarra(PaginaMotor.Values[0]);
    if (Length(Motor) < 3) or (Copy(Motor, 2, 2) <> ':\') and (Copy(Motor, 1, 2) <> '\\') then
    begin
      MsgBox('Elegí una carpeta completa para el motor y los modelos (por ejemplo D:\Kizuna Image Forge\motor).',
        mbError, MB_OK);
      Result := False;
    end
    else if EsFAT(Motor) then
    begin
      MsgBox('La unidad ' + ExtractFileDrive(Motor) + ' está formateada en FAT32, que no guarda archivos de más de ' +
        '4 GB, y varios modelos los superan. Elegí otro disco, o formateá esa unidad en NTFS o exFAT.', mbError, MB_OK);
      Result := False;
    end
    else if SameText(ExtractFileDrive(Motor), ExtractFileDrive(WizardDirValue)) then
      Result := not FaltaEspacio(Motor, 35, 'Kizuna Image Forge (programa, personajes, motor y modelos)')
    else
      Result := not FaltaEspacio(WizardDirValue, 15, 'el programa con sus personajes, LoRA e imágenes') and
        not FaltaEspacio(Motor, 20, 'el motor con sus modelos');
  end;
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo,
  MemoGroupInfo, MemoTasksInfo: String): String;
begin
  if EsPortable then
    Result := 'Tipo de instalación:' + NewLine + Space + 'Portable (sin desinstalador, sin menú Inicio ni tareas de Windows)'
  else
    Result := 'Tipo de instalación:' + NewLine + Space + 'Normal';
  Result := Result + NewLine + NewLine + MemoDirInfo + NewLine + NewLine + 'Motor y modelos:' + NewLine + Space +
    CarpetaMotor(WizardDirValue);
  if MemoTasksInfo <> '' then
    Result := Result + NewLine + NewLine + MemoTasksInfo;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  App, Motor: String;
  Lineas: TArrayOfString;
begin
  if CurStep <> ssPostInstall then
    Exit;
  App := ExpandConstant('{app}');
  // Marca de portable: el programa no crea tareas programadas ni se lleva los datos de otra instalación.
  if EsPortable then
    SaveStringToFile(AddBackslash(App) + 'portable.txt', 'Instalación portable de Kizuna Image Forge: todo vive ' +
      'en esta carpeta. Para quitarla, borrá la carpeta entera.' + #13#10, False)
  else
    DeleteFile(AddBackslash(App) + 'portable.txt');
  // Carpeta del motor: solo se anota si no es la de siempre (App\motor).
  Motor := CarpetaMotor(App);
  if SameText(Motor, MotorDentro(App)) then
    DeleteFile(AddBackslash(App) + 'carpeta-motor.txt')
  else
  begin
    ForceDirectories(Motor);
    SetArrayLength(Lineas, 1);
    Lineas[0] := Motor;
    SaveStringsToUTF8FileWithoutBOM(AddBackslash(App) + 'carpeta-motor.txt', Lineas, False);
  end;
  // Hasta 1.6.37 el setup era sin administrador y registraba la desinstalación en HKCU; ahora queda en HKLM.
  // Se borra la vieja para que no aparezca dos veces en Programas.
  if not EsPortable and IsAdminInstallMode and RegKeyExists(HKCU, ClaveDesinstalar) then
    RegDeleteKeyIncludingSubkeys(HKCU, ClaveDesinstalar);
end;

procedure WidenSideImage(Img: TBitmapImage; const Controls: array of TControl);
var
  Delta, I: Integer;
begin
  Delta := Img.Height * 2 div 3 - Img.Width;
  Img.Width := Img.Width + Delta;
  for I := 0 to GetArrayLength(Controls) - 1 do
  begin
    Controls[I].Left := Controls[I].Left + Delta;
    Controls[I].Width := Controls[I].Width - Delta;
  end;
end;

procedure InitializeWizard;
var
  Banner: TBitmapImage;
  Extra: Integer;
begin
  Extra := WizardForm.MainPanel.Width * 467 div 1400;
  WizardForm.ClientHeight := WizardForm.ClientHeight + Extra;
  WizardForm.MainPanel.Height := WizardForm.MainPanel.Height + Extra;
  WizardForm.PageNameLabel.Top := WizardForm.PageNameLabel.Top + Extra;
  WizardForm.PageDescriptionLabel.Top := WizardForm.PageDescriptionLabel.Top + Extra;
  WizardForm.WizardSmallBitmapImage.Top := WizardForm.WizardSmallBitmapImage.Top + Extra;
  WizardForm.Bevel1.Top := WizardForm.Bevel1.Top + Extra;
  WizardForm.InnerNotebook.Top := WizardForm.InnerNotebook.Top + Extra;
  WizardForm.InnerNotebook.Height := WizardForm.InnerNotebook.Height - Extra;

  ExtractTemporaryFile('banner.png');
  Banner := TBitmapImage.Create(WizardForm);
  Banner.Parent := WizardForm.MainPanel;
  Banner.SetBounds(0, 0, WizardForm.MainPanel.Width, Extra);
  Banner.Anchors := [akLeft, akTop, akRight];
  Banner.Stretch := True;
  Banner.PngImage.LoadFromFile(ExpandConstant('{tmp}\banner.png'));

  WidenSideImage(WizardForm.WizardBitmapImage, [WizardForm.WelcomeLabel1,
    WizardForm.WelcomeLabel2]);
  WidenSideImage(WizardForm.WizardBitmapImage2, [WizardForm.FinishedHeadingLabel,
    WizardForm.FinishedLabel, WizardForm.RunList]);

  // Tipo de instalación y carpeta del motor (en silencio se usan /PORTABLE=1 y /MOTOR=).
  CarpetaNormal := WizardForm.DirEdit.Text;
  CarpetaPortable := AddBackslash(ExtractFileDrive(ExpandConstant('{src}'))) + 'Kizuna Image Forge';
  if WizardSilent then
    Exit;
  PaginaTipo := CreateInputOptionPage(wpWelcome, 'Tipo de instalación', '¿Cómo querés instalar Kizuna Image Forge?',
    'Las dos guardan todo (programa, personajes, motor, modelos e imágenes) en las carpetas que elijas en los ' +
    'pasos siguientes.', True, False);
  PaginaTipo.Add('Normal (recomendada): con desinstalador en Programas, accesos en el menú Inicio, ' +
    'regla del Firewall para el celular y actualizaciones automáticas aunque el programa esté cerrado.');
  PaginaTipo.Add('Portable: solo una carpeta que podés llevar a otro disco o a otra PC. No queda nada en Windows ' +
    '(ni desinstalador, ni menú Inicio, ni tareas); se actualiza con el programa abierto y se quita borrando la carpeta.');
  if PortableInicial then
    PaginaTipo.Values[1] := True
  else
    PaginaTipo.Values[0] := True;

  PaginaMotor := CreateInputDirPage(wpSelectDir, 'Motor y modelos', '¿Dónde van ComfyUI y los modelos?',
    'El asistente de configuración descarga acá el motor y los modelos (unos 16 GB, después crecen con las ' +
    'LoRA). Puede ser otro disco, uno más rápido o con más espacio. Si ya tenés el motor descargado, el programa ' +
    'lo sigue usando donde está.', False, '');
  PaginaMotor.Add('Carpeta del motor y los modelos:');
end;
