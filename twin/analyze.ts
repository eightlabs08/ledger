/**
 * Node twin of the Blood analyzer: `node analyze.mjs SESSION.jsonl` prints the
 * contract v1 summary as JSON. tools/oracle.py is the reference.
 */
import { isUtf8 } from "node:buffer";
import { createReadStream, readFileSync } from "node:fs";

const FIELDS = [
  "input_tokens",
  "output_tokens",
  "cache_read_input_tokens",
  "cache_creation_input_tokens",
] as const;

type Tokens = Record<(typeof FIELDS)[number], number>;
type ModelCounts = Tokens & { messages: number };
type Json = Record<string, unknown>;

interface Accumulator {
  lines: number;
  totals: Tokens;
  byModel: Map<string, ModelCounts>;
  byTool: Map<string, number>;
}

const NEWLINE = 0x0a;
// Built from dist/, so the shared rate table is two levels up.
const PRICING = new URL("../../tools/pricing.json", import.meta.url);
// An object value written with a fraction or exponent. May also match inside a string.
const MAYBE_FLOAT = /:\s*-?\d+[.eE]/;

const zeroTokens = (): Tokens => ({
  input_tokens: 0,
  output_tokens: 0,
  cache_read_input_tokens: 0,
  cache_creation_input_tokens: 0,
});

const isObject = (value: unknown): value is Json =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** Index just past the string whose opening quote is at `start`. */
function endOfString(text: string, start: number): number {
  let i = start + 1;
  while (i < text.length && text[i] !== '"') i += text[i] === "\\" ? 2 : 1;
  return i + 1;
}

const startsNumber = (char: string): boolean => char === "-" || (char >= "0" && char <= "9");
const inNumber = (char: string): boolean => startsNumber(char) || "+.eE".includes(char);

/**
 * JSON.parse cannot tell 1.0 from 1, and only integers count as tokens. Re-parse
 * the (already validated) line with every non-integer literal replaced by null.
 * Scans by index: a backtracking regex overflows on strings of millions of characters.
 */
function withoutFloats(text: string): unknown {
  let out = "";
  let copied = 0;
  let i = 0;
  while (i < text.length) {
    if (text[i] === '"') {
      i = endOfString(text, i);
    } else if (startsNumber(text[i])) {
      const start = i;
      let isFloat = false;
      for (; i < text.length && inNumber(text[i]); i++) {
        if (text[i] === "." || text[i] === "e" || text[i] === "E") isFloat = true;
      }
      if (isFloat) {
        out += `${text.slice(copied, start)}null`;
        copied = i;
      }
    } else {
      i++;
    }
  }
  return JSON.parse(out + text.slice(copied));
}

function addTools(acc: Accumulator, content: unknown): void {
  if (!Array.isArray(content)) return;
  for (const block of content) {
    if (isObject(block) && block.type === "tool_use" && typeof block.name === "string") {
      acc.byTool.set(block.name, (acc.byTool.get(block.name) ?? 0) + 1);
    }
  }
}

// The accumulator is updated in place: this is the hot loop.
function addUsage(acc: Accumulator, message: Json, usage: Json): void {
  const model = message.model;
  let entry: ModelCounts | undefined;
  if (typeof model === "string") {
    entry = acc.byModel.get(model);
    if (!entry) {
      entry = { ...zeroTokens(), messages: 0 };
      acc.byModel.set(model, entry);
    }
    entry.messages += 1;
  }
  for (const field of FIELDS) {
    const value = usage[field];
    const count = Number.isInteger(value) ? (value as number) : 0;
    acc.totals[field] += count;
    if (entry) entry[field] += count;
  }
}

/** Fold one line (without its "\n"). Lines that are not strict UTF-8 JSON are skipped. */
function addLine(acc: Accumulator, line: Buffer): void {
  if (line.length === 0 || !isUtf8(line)) return;
  const text = line.toString("utf8");
  let record: unknown;
  try {
    record = JSON.parse(text);
  } catch {
    return;
  }
  acc.lines += 1;
  if (!isObject(record) || !isObject(record.message)) return;
  let message = record.message;
  addTools(acc, message.content);
  if (!isObject(message.usage)) return;
  if (MAYBE_FLOAT.test(text)) message = (withoutFloats(text) as { message: Json }).message;
  addUsage(acc, message, message.usage as Json);
}

/** Stream the file, holding at most one read chunk plus one line. */
async function readLines(path: string, onLine: (line: Buffer) => void): Promise<void> {
  let pending: Buffer[] = []; // pieces of a line that spans chunks
  for await (const chunk of createReadStream(path)) {
    let start = 0;
    for (let end = chunk.indexOf(NEWLINE); end !== -1; end = chunk.indexOf(NEWLINE, start)) {
      const tail = chunk.subarray(start, end);
      if (pending.length === 0) {
        onLine(tail);
      } else {
        onLine(Buffer.concat([...pending, tail]));
        pending = [];
      }
      start = end + 1;
    }
    if (start < chunk.length) pending.push(chunk.subarray(start));
  }
  if (pending.length > 0) onLine(Buffer.concat(pending));
}

function costUsd(byModel: Map<string, ModelCounts>): number {
  const { models } = JSON.parse(readFileSync(PRICING, "utf8")) as {
    models: Record<string, Tokens>;
  };
  const rates = new Map(Object.entries(models));
  let microDollars = 0;
  for (const [model, counts] of byModel) {
    const rate = rates.get(model);
    if (!rate) continue;
    for (const field of FIELDS) microDollars += counts[field] * rate[field];
  }
  return microDollars / 1_000_000;
}

async function summarize(path: string) {
  const acc: Accumulator = {
    lines: 0,
    totals: zeroTokens(),
    byModel: new Map(),
    byTool: new Map(),
  };
  await readLines(path, (line) => addLine(acc, line));
  return {
    lines: acc.lines,
    totals: acc.totals,
    by_model: Object.fromEntries(acc.byModel),
    by_tool: Object.fromEntries(acc.byTool),
    cost_usd: costUsd(acc.byModel),
  };
}

async function main(args: string[]): Promise<number> {
  if (args.length !== 1) {
    process.stderr.write("usage: node analyze.mjs SESSION.jsonl\n");
    return 2;
  }
  try {
    process.stdout.write(`${JSON.stringify(await summarize(args[0]))}\n`);
    return 0;
  } catch (error) {
    process.stderr.write(`twin: ${args[0]}: ${error instanceof Error ? error.message : error}\n`);
    return 1;
  }
}

process.exitCode = await main(process.argv.slice(2));
