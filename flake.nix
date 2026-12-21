{
  description = "GXFP5A8B offline development and Codex CLI for LG Gram";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { nixpkgs, ... }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      python = pkgs.python313.withPackages (ps: [ ps.pytest ps.gpiod ]);
    in {
      devShells.${system}.default = pkgs.mkShell {
        LIBFPRINT_SRC = pkgs.libfprint.src;
        LIBFPRINT_TOD_SRC = pkgs.libfprint-tod.src;
        GX_MBEDTLS_SRC = pkgs.mbedtls.src;
        nativeBuildInputs = [ pkgs.meson pkgs.ninja ];
        buildInputs = [ pkgs.glib pkgs.gusb pkgs.libgudev pkgs.pixman pkgs.cairo ];
        packages = [
          pkgs.codex
          pkgs.acpica-tools
          pkgs.libgpiod
          pkgs.pahole
          pkgs.git
          pkgs.ripgrep
          pkgs.gnumake
          pkgs.pkg-config
          pkgs.openssl
          python
        ];
        PYTHONNOUSERSITE = "1";
        PYTHONDONTWRITEBYTECODE = "1";
      };
    };
}
