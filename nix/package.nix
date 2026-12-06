{
  lib,
  python3Packages,
  qt6,
  dbus,
  ffmpeg,
  gpu-screen-recorder,
  pipewire,
  desktop-file-utils,
  appstream,
}:

let
  # Qt modules Hindsight loads at runtime: the tray (svg), QML (declarative),
  # playback (multimedia) and Wayland shell integration.
  qtModules = [
    qt6.qtbase
    qt6.qtdeclarative
    qt6.qtmultimedia
    qt6.qtsvg
  ]
  ++ lib.optional (qt6 ? qtwayland) qt6.qtwayland;
in
python3Packages.buildPythonApplication {
  pname = "hindsight";
  version = "0.1.2";
  pyproject = true;

  src = lib.cleanSource ../.;

  build-system = [ python3Packages.setuptools ];

  dependencies = [
    python3Packages.pyside6
    python3Packages.jeepney
  ];

  nativeBuildInputs = [ qt6.wrapQtAppsHook ];
  buildInputs = qtModules;

  # Wrap the Python entry point once, with both the Qt and the Python wrapper args.
  # gpu-screen-recorder and ffmpeg go on the end of PATH so a system-wide
  # gpu-screen-recorder (from the NixOS module) wins. Qt Multimedia loads
  # PipeWire at runtime for audio.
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
      --prefix LD_LIBRARY_PATH : ${lib.makeLibraryPath [ pipewire ]}
    )
  '';

  # Tray icons, fonts, sounds and the notification icon are read at runtime from
  # share/hindsight/brand (see hindsight/resources.py).
  postInstall = ''
    mkdir -p $out/share/hindsight/brand
    cp -r assets/brand/{svg,png,fonts,sounds,tokens.json} $out/share/hindsight/brand/

    # Desktop integration: launcher, icon, software-centre metadata
    install -Dm644 data/io.github.audixdev.Hindsight.desktop -t $out/share/applications
    install -Dm644 data/io.github.audixdev.Hindsight.metainfo.xml -t $out/share/metainfo
    mkdir -p $out/share/icons
    cp -r assets/brand/png/app-icon/hicolor $out/share/icons/
    install -Dm644 assets/brand/svg/app-icon/hindsight.svg $out/share/icons/hicolor/scalable/apps/hindsight.svg
  '';

  # dbus-daemon for the private test buses, ffmpeg for the thumbnail tests.
  nativeCheckInputs = [
    python3Packages.pytestCheckHook
    dbus
    ffmpeg
    desktop-file-utils
    appstream
  ];
  preCheck = ''
    export HOME=$TMPDIR
    export QT_PLUGIN_PATH=${lib.makeSearchPath "lib/qt-6/plugins" qtModules}
    export QML2_IMPORT_PATH=${lib.makeSearchPath "lib/qt-6/qml" qtModules}
  '';
  pythonImportsCheck = [ "hindsight" ];

  postCheck = ''
    desktop-file-validate data/io.github.audixdev.Hindsight.desktop
    appstreamcli validate --no-net --pedantic data/io.github.audixdev.Hindsight.metainfo.xml
  '';

  meta = {
    description = "Instant replay clipping for Linux";
    homepage = "https://github.com/audixdev/Hindsight";
    license = lib.licenses.gpl3Plus;
    mainProgram = "hindsight";
    platforms = lib.platforms.linux;
  };
}
