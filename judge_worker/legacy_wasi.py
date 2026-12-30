"""Adapt the WASI preview 0 calls used by the WAPM LLVM build to preview 1."""
import wasmtime

# WASI needs the guest's exported memory. A private table lets us instantiate
# the guest first, then bind the adapters to its memory before calling _start.
CALLS = {
    "fd_seek": "i32 i64 i32 i32",
    "fd_filestat_get": "i32 i32",
    "path_filestat_get": "i32 i32 i32 i32 i32",
}

FORWARD = """
(module
  (table (export "calls") 3 funcref)
  (func (export "poll_oneoff") (param i32 i32 i32 i32) (result i32) i32.const 52)
""" + "".join(
    f'(func (export "{name}") (param {params}) (result i32) '
    + " ".join(f"local.get {n}" for n in range(len(params.split())))
    + f" i32.const {index} call_indirect (param {params}) (result i32))"
    for index, (name, params) in enumerate(CALLS.items())
) + ")"

ADAPT = """
(module
  (import "guest" "memory" (memory 0))
  (import "bridge" "calls" (table 3 funcref))
  (import "wasi_snapshot_preview1" "fd_seek" (func $seek (param i32 i64 i32 i32) (result i32)))
  (import "wasi_snapshot_preview1" "fd_filestat_get" (func $fd (param i32 i32) (result i32)))
  (import "wasi_snapshot_preview1" "path_filestat_get" (func $path (param i32 i32 i32 i32 i32) (result i32)))
  (export "memory" (memory 0))
  (elem (i32.const 0) $oldseek $oldfd $oldpath)
  (func $oldseek (param i32 i64 i32 i32) (result i32)
    local.get 2 i32.const 2 i32.gt_u if i32.const 28 return end
    local.get 0 local.get 1
    local.get 2 i32.const 1 i32.add i32.const 3 i32.rem_u
    local.get 3 call $seek)
  ;; Preview 0 uses a 32-bit link count at byte 20 and a 56-byte struct.
  ;; Restore the eight bytes following it after preview 1 writes 64 bytes.
  (func $pack (param $p i32) (param $tail i64) (param $err i32) (result i32)
    local.get $err i32.eqz if
      local.get $p local.get $p i32.load offset=24 i32.store offset=20
      local.get $p i32.const 24 i32.add local.get $p i32.const 32 i32.add i32.const 32 memory.copy
    end
    local.get $p local.get $tail i64.store offset=56 local.get $err)
  (func $oldfd (param i32 i32) (result i32)
    local.get 1 local.get 1 i64.load offset=56
    local.get 0 local.get 1 call $fd call $pack)
  (func $oldpath (param i32 i32 i32 i32 i32) (result i32)
    local.get 4 local.get 4 i64.load offset=56
    local.get 0 local.get 1 local.get 2 local.get 3 local.get 4 call $path call $pack))
"""


def instantiate(engine, store, module):
    linker = wasmtime.Linker(engine)
    linker.define_wasi()
    bridge = linker.instantiate(store, wasmtime.Module(engine, FORWARD))
    for item in module.imports:
        if item.module == "wasi_unstable":
            target = bridge.exports(store).get(item.name)
            if target is None:
                target = linker.get(store, "wasi_snapshot_preview1", item.name)
            linker.define(store, item.module, item.name, target)
    guest = linker.instantiate(store, module)
    linker.define(store, "guest", "memory", guest.exports(store)["memory"])
    linker.define(store, "bridge", "calls", bridge.exports(store)["calls"])
    linker.instantiate(store, wasmtime.Module(engine, ADAPT))
    return guest
