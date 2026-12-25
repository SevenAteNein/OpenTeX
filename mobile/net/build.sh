#!/usr/bin/env bash
# iroh as WebAssembly, into mobile/web/net. Needs Rust with the target wasm32-unknown-unknown, wasm-bindgen-cli of the
# version in Cargo.toml, clang, and llvm-ar (Apple's know no WebAssembly: set CC_ and AR_wasm32_unknown_unknown there).
set -euo pipefail
cd "$(dirname "$0")"
target=${CARGO_TARGET_DIR:-target}
cargo build --release --locked --target wasm32-unknown-unknown
wasm-bindgen --target web --no-typescript --out-dir ../web/net "$target/wasm32-unknown-unknown/release/opentex_net.wasm"
if command -v wasm-opt >/dev/null; then
  # only what Safari 17 and Chrome 111 know
  wasm-opt -Oz --mvp-features --enable-bulk-memory --enable-bulk-memory-opt --enable-reference-types --enable-nontrapping-float-to-int \
    --enable-sign-ext --enable-mutable-globals --enable-multivalue -o ../web/net/small.wasm ../web/net/opentex_net_bg.wasm
  mv ../web/net/small.wasm ../web/net/opentex_net_bg.wasm
fi
ls -l ../web/net
