#!/bin/sh
# Build web/ledger.wasm. Needs a clang with the wasm32 target and a wasm-ld of the same
# LLVM major version or newer. Set BLOOD_WASM_LD and BLOOD_CC to choose them. With
# BLOOD_WASM_LD unset, the pair in an installed Android NDK is used, so a BLOOD_CC exported
# for the native build (Apple clang has no wasm32) does not get in the way.
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
PATH="$HOME/.blood/bin:$PATH"

if [ -z "${BLOOD_WASM_LD:-}" ]; then
  sdk=${ANDROID_HOME:-$HOME/Library/Android/sdk}
  for bin in "$sdk"/ndk/*/toolchains/llvm/prebuilt/*/bin; do
    if [ -x "$bin/wasm-ld" ]; then
      BLOOD_CC=$bin/clang
      BLOOD_WASM_LD=$bin/wasm-ld
      export BLOOD_CC BLOOD_WASM_LD
    fi
  done
fi

cd "$root/native"
blood build --target wasm32-unknown-unknown --emit cdylib -o ../web/ledger.wasm
