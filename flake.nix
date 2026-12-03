{
  description = "Hindsight: instant replay clipping for Linux";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";

  outputs =
    { self, nixpkgs }:
    let
      systems = [
        "x86_64-linux"
        "aarch64-linux"
      ];
      forAllSystems = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
    in
    {
      packages = forAllSystems (pkgs: rec {
        hindsight = pkgs.callPackage ./nix/package.nix { };
        default = hindsight;
      });

      # `nix build` runs the pytest suite as part of the package build.
      checks = forAllSystems (pkgs: {
        hindsight = self.packages.${pkgs.stdenv.hostPlatform.system}.hindsight;
      });

      devShells = forAllSystems (pkgs: {
        default = pkgs.mkShell {
          packages = [
            (pkgs.python3.withPackages (ps: [
              ps.pyside6
              ps.jeepney
              ps.pytest
              ps.setuptools
            ]))
            pkgs.ffmpeg
            pkgs.dbus # dbus-daemon for the end-to-end test
            # Monitor (KMS) capture also needs `programs.gpu-screen-recorder.enable = true;`
            # in the NixOS config, which installs the setcap'd gsr-kms-server.
            pkgs.gpu-screen-recorder
          ];
          shellHook = ''
            export PYTHONPATH="$PWD/src''${PYTHONPATH:+:$PYTHONPATH}"
            # A Plasma session on NixOS points these at the system's Qt plugins.
            # Built against a different Qt than this shell's PySide6, they make
            # QApplication abort ("found but could not be loaded").
            unset QT_PLUGIN_PATH QML2_IMPORT_PATH
          '';
        };
      });

      formatter = forAllSystems (pkgs: pkgs.nixfmt);
    };
}
