# NixOS: OpenTeX for tablets as a web page on this computer, and with Tailscale on all devices of its tailnet.
self:
{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.services.opentex-web;
  # Caddy knows that all files in the Nix store have the same date, and does not tell browsers that nothing has changed.
  caddyfile = pkgs.writeText "opentex-web.caddyfile" ''
    {
      admin off
      auto_https off
      persist_config off
    }
    http://:${toString cfg.port} {
      bind 127.0.0.1
      root * ${cfg.package}
      header Cache-Control no-cache
      header X-Content-Type-Options nosniff
      header Referrer-Policy no-referrer
      encode zstd gzip
      file_server
    }
  '';
in
{
  options.services.opentex-web = {
    enable = lib.mkEnableOption "OpenTeX for tablets as a web page";
    package = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${pkgs.stdenv.hostPlatform.system}.opentex-web;
      defaultText = lib.literalExpression "opentex.packages.\${system}.opentex-web";
      description = "The files to serve.";
    };
    port = lib.mkOption {
      type = lib.types.port;
      default = 8469;
      description = "The port on this computer. Nothing outside of it can reach the port.";
    };
    tailscale = {
      enable = lib.mkEnableOption "sharing the page with the devices of the tailnet, by `tailscale serve`";
      port = lib.mkOption {
        type = lib.types.port;
        default = 443;
        description = "The https port on the tailnet. Another one than 443 stands in the page's address.";
      };
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [
      {
        assertion = cfg.tailscale.enable -> config.services.tailscale.enable;
        message = "services.opentex-web.tailscale needs services.tailscale.enable = true.";
      }
    ];
    systemd.services.opentex-web = {
      description = "OpenTeX for tablets";
      wantedBy = [ "multi-user.target" ];
      after = [ "network.target" ];
      serviceConfig = {
        ExecStart = "${lib.getExe pkgs.caddy} run --adapter caddyfile --config ${caddyfile}";
        Restart = "on-failure";
        DynamicUser = true;
        StateDirectory = "opentex-web";
        Environment = [ "HOME=/var/lib/opentex-web" ];
        CapabilityBoundingSet = "";
        LockPersonality = true;
        NoNewPrivileges = true;
        PrivateDevices = true;
        ProtectClock = true;
        ProtectControlGroups = true;
        ProtectHome = true;
        ProtectKernelModules = true;
        ProtectKernelTunables = true;
        ProtectSystem = "strict";
        RestrictAddressFamilies = [
          "AF_INET"
          "AF_INET6"
          "AF_UNIX"
        ];
        RestrictNamespaces = true;
      };
    };
    systemd.services.opentex-web-tailscale = lib.mkIf cfg.tailscale.enable {
      description = "OpenTeX for tablets, on the tailnet";
      wantedBy = [ "multi-user.target" ];
      wants = [ "network-online.target" ];
      requires = [ "tailscaled.service" ];
      after = [
        "tailscaled.service"
        "network-online.target"
        "opentex-web.service"
      ];
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        # Until https is switched on for the tailnet, it waits, and says in the log where to do that.
        TimeoutStartSec = 60;
        Restart = "on-failure";
        RestartSec = 60;
        ExecStart = "${lib.getExe config.services.tailscale.package} serve --bg --https=${toString cfg.tailscale.port} http://127.0.0.1:${toString cfg.port}";
        ExecStop = "-${lib.getExe config.services.tailscale.package} serve --https=${toString cfg.tailscale.port} off";
      };
    };
  };
}
