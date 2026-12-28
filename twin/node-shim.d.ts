// The few Node APIs the twin uses, so that typescript stays the only dependency.
interface Buffer extends Uint8Array {
  toString(encoding?: "utf8"): string;
  subarray(start?: number, end?: number): Buffer;
}
declare const Buffer: { concat(list: readonly Buffer[]): Buffer };
declare const process: {
  argv: string[];
  exitCode?: number;
  stdout: { write(text: string): boolean };
  stderr: { write(text: string): boolean };
};
interface ImportMeta { url: string }
declare class URL { constructor(input: string, base: string) }
declare module "node:buffer" {
  export function isUtf8(input: Uint8Array): boolean;
}
declare module "node:fs" {
  export function readFileSync(path: URL, encoding: "utf8"): string;
  export function createReadStream(path: string): AsyncIterable<Buffer>;
}
