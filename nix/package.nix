{
  lib,
  python3Packages,
  qt6,
  dbus,
  ffmpeg,
  gpu-screen-recorder,
}:

python3Packages.buildPythonApplication {
  pname = "hindsight";
  version = "0.1.0";
  pyproject = true;

  src = lib.cleanSource ../.;

  build-system = [ python3Packages.setuptools ];

  dependencies = [
    python3Packages.pyside6
    python3Packages.jeepney
  ];

  nativeBuildInputs = [ qt6.wrapQtAppsHook ];
  buildInputs = [ qt6.qtbase ] ++ lib.optional (qt6 ? qtwayland) qt6.qtwayland;

  # Wrap the Python entry point once, with both the Qt and the Python wrapper args.
  # gpu-screen-recorder and ffmpeg go on the end of PATH so a system-wide
  # gpu-screen-recorder (from the NixOS module) wins.
  dontWrapQtApps = true;
  preFixup = ''
    makeWrapperArgs+=(
      "''${qtWrapperArgs[@]}"
      --suffix PATH : ${
        lib.makeBinPath [
          ffmpeg
          gpu-screen-recorder
        ]
      }
    )
  '';

  # dbus provides dbus-daemon for the end-to-end test's private session bus.
  # Tray icons and the notification icon are read at runtime from
  # share/hindsight/brand (see hindsight/resources.py).
  postInstall = ''
    mkdir -p $out/share/hindsight/brand
    cp -r assets/brand/{svg,png,fonts,tokens.json} $out/share/hindsight/brand/
  '';

  nativeCheckInputs = [
    python3Packages.pytestCheckHook
    dbus
  ];
  pythonImportsCheck = [ "hindsight" ];

  meta = {
    description = "Instant replay clipping for Linux";
    homepage = "https://github.com/audixdev/Hindsight";
    license = lib.licenses.gpl3Plus;
    mainProgram = "hindsight";
    platforms = lib.platforms.linux;
  };
}
