# iroh's Python bindings, which nixpkgs does not have: the wheels its makers publish.
{
  lib,
  stdenv,
  buildPythonPackage,
  fetchPypi,
  autoPatchelfHook,
}:

let
  version = "2.0.0";
  wheels = {
    x86_64-linux = {
      platform = "manylinux_2_28_x86_64";
      hash = "sha256-t0eLFYPqP41ZSnqz+bx40Gf2FK1mSe0tKhTXk/O3LPI=";
    };
    aarch64-linux = {
      platform = "manylinux_2_28_aarch64";
      hash = "sha256-QkifvpR5PitozJQTOKh1BKaCQ1qwYCiCUD40D8866yA=";
    };
    aarch64-darwin = {
      platform = "macosx_11_0_arm64";
      hash = "sha256-f/wizFdXO6buEUZNc8KYbCkhG6A6hwUWExNsyB/t4eY=";
    };
  };
in
buildPythonPackage {
  pname = "iroh";
  inherit version;
  format = "wheel";

  src = fetchPypi (
    {
      pname = "iroh";
      inherit version;
      format = "wheel";
      dist = "py3";
      python = "py3";
    }
    // wheels.${stdenv.hostPlatform.system}
  );

  nativeBuildInputs = lib.optionals stdenv.hostPlatform.isLinux [ autoPatchelfHook ];
  buildInputs = lib.optionals stdenv.hostPlatform.isLinux [ stdenv.cc.cc.lib ];

  pythonImportsCheck = [ "iroh" ];

  meta = {
    description = "Encrypted connections between any two computers";
    homepage = "https://github.com/n0-computer/iroh-ffi";
    license = with lib.licenses; [
      asl20
      mit
    ];
    sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
    platforms = lib.attrNames wheels;
  };
}
