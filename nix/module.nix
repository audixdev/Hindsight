# NixOS module: `programs.hindsight.enable = true;`
{ self }:
{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.programs.hindsight;
in
{
  options.programs.hindsight = {
    enable = lib.mkEnableOption "Hindsight, instant replay clipping";

    package = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
      defaultText = lib.literalExpression "inputs.hindsight.packages.\${pkgs.stdenv.hostPlatform.system}.default";
      description = "The Hindsight package to install.";
    };
  };

  config = lib.mkIf cfg.enable {
    # Installs gpu-screen-recorder with the setcap'd gsr-kms-server, so
    # Hindsight can record monitors directly instead of asking the portal.
    programs.gpu-screen-recorder.enable = lib.mkDefault true;

    environment.systemPackages = [ cfg.package ];
  };
}
