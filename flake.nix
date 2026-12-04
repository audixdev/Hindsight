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

      # NixOS: imports = [ inputs.hindsight.nixosModules.default ];
      #        programs.hindsight.enable = true;
      nixosModules.default = import ./nix/module.nix { inherit self; };
      nixosModules.hindsight = self.nixosModules.default;

      # `nix build` runs the pytest suite as part of the package build.
      checks = forAllSystems (
        pkgs:
        let
          system = pkgs.stdenv.hostPlatform.system;
          # A minimal NixOS with the module on, evaluated (not built).
          nixos = nixpkgs.lib.nixosSystem {
            inherit system;
            modules = [
              self.nixosModules.default
              {
                programs.hindsight.enable = true;
                boot.loader.grub.enable = false;
                fileSystems."/" = {
                  device = "none";
                  fsType = "tmpfs";
                };
                system.stateVersion = "26.05";
              }
            ];
          };
          cfg = nixos.config;
        in
        {
          hindsight = self.packages.${system}.hindsight;
          module =
            assert builtins.elem self.packages.${system}.hindsight cfg.environment.systemPackages;
            assert cfg.programs.gpu-screen-recorder.enable;
            assert cfg.security.wrappers ? gsr-kms-server;
            pkgs.runCommand "hindsight-module-eval" { } "touch $out";
        }
      );

      devShells = forAllSystems (pkgs: {
        default = let
          # The Qt modules this shell's PySide6 was built against.
          qtModules = with pkgs.qt6; [
            qtbase
            qtdeclarative
            qtmultimedia
            qtsvg
            qtwayland
          ];
        in pkgs.mkShell {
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
            # A Plasma session on NixOS points Qt at the system's plugins and QML
            # modules. They're built against a different Qt than this shell's
            # PySide6 and fail to load (QApplication aborts, QML imports fail), so
            # point Qt at this shell's own modules instead.
            unset NIXPKGS_QT6_QML_IMPORT_PATH NIXPKGS_QT6_PLUGIN_PATH
            export QT_PLUGIN_PATH="${pkgs.lib.makeSearchPath "lib/qt-6/plugins" qtModules}"
            export QML2_IMPORT_PATH="${pkgs.lib.makeSearchPath "lib/qt-6/qml" qtModules}"
            # Qt Multimedia loads PipeWire at runtime for audio devices.
            export LD_LIBRARY_PATH="${pkgs.lib.makeLibraryPath [ pkgs.pipewire ]}''${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
          '';
        };
      });

      formatter = forAllSystems (pkgs: pkgs.nixfmt);
    };
}
