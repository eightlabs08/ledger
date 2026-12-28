// Calls the Blood analyzer in ledger.wasm. Used by index.html and by tools/test_wasm.mjs.
// The session bytes are only copied into the module's own memory; nothing here sends them.

const FIRST_OUTPUT_BYTES = 1 << 20;

/** Compile once. `source` is the bytes of ledger.wasm. */
export async function loadLedger(source) {
  return WebAssembly.compile(source);
}

/**
 * Summarize a session given as a Uint8Array.
 * Each call gets a fresh instance, so memory is released and a trap cannot poison the next file.
 * Returns {json, summary, memoryBytes}; memoryBytes is the linear memory the call grew to.
 */
export function analyze(module, input) {
  const wasm = new WebAssembly.Instance(module, {}).exports;
  wasm.__wasm_call_ctors?.();

  // i32 results are signed in JS, so pointers need >>> 0.
  const allocate = (size) => {
    const pointer = wasm.blood_alloc(size, 16) >>> 0;
    if (pointer === 0) throw new Error("not enough memory for this file");
    return pointer;
  };

  const inputPointer = allocate(Math.max(input.length, 1));
  // memory.grow detaches old views, so make each view after the call that may grow.
  new Uint8Array(wasm.memory.buffer).set(input, inputPointer);

  let capacity = FIRST_OUTPUT_BYTES;
  for (;;) {
    const outputPointer = allocate(capacity);
    // analyze_jsonl returns i64, a BigInt here. Negative means "this many bytes needed".
    const written = Number(wasm.analyze_jsonl(inputPointer, input.length, outputPointer, capacity));
    if (written >= 0) {
      const output = new Uint8Array(wasm.memory.buffer, outputPointer, written);
      const json = new TextDecoder().decode(output);
      return { json, summary: JSON.parse(json), memoryBytes: wasm.memory.buffer.byteLength };
    }
    wasm.blood_free(outputPointer, capacity);
    capacity = -written;
  }
}
