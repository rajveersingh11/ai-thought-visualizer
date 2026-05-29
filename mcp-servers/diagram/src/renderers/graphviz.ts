/**
 * Graphviz renderer — calls the `dot` CLI.
 *
 * graphviz is installed via apt-get in the Dockerfile.
 * dot is the layout engine for directed graphs (use neato/fdp for
 * undirected, circo for circular). The engine is auto-detected from
 * the digraph keyword; defaults to dot.
 *
 * Returns SVG string or throws on failure.
 */

import { exec } from "child_process";
import { writeFile, readFile, unlink } from "fs/promises";
import { join } from "path";
import { tmpdir } from "os";
import { randomUUID } from "crypto";
import { promisify } from "util";

const execAsync = promisify(exec);

const MAX_CODE_LEN   = 20_000;
const RENDER_TIMEOUT = 10_000;   // graphviz is fast

/**
 * Choose the best Graphviz layout engine based on the DOT code.
 *   - digraph → dot  (hierarchical)
 *   - graph   → neato (undirected spring layout)
 */
function detectEngine(code: string): string {
  const lower = code.toLowerCase().trim();
  if (lower.startsWith("digraph"))  return "dot";
  if (lower.startsWith("graph"))    return "neato";
  return "dot";
}

export async function renderGraphviz(
  code: string,
  format: "svg" | "png" = "svg"
): Promise<string> {
  if (code.length > MAX_CODE_LEN) {
    throw new Error(`Graphviz code too long (${code.length} chars, max ${MAX_CODE_LEN})`);
  }

  const id         = randomUUID();
  const inputFile  = join(tmpdir(), `${id}.dot`);
  const outputFile = join(tmpdir(), `${id}.${format}`);
  const engine     = detectEngine(code);

  try {
    await writeFile(inputFile, code.replace(/\x00/g, ""), "utf-8");

    const cmd = `${engine} -T${format} "${inputFile}" -o "${outputFile}"`;
    await execAsync(cmd, { timeout: RENDER_TIMEOUT });

    const content = await readFile(
      outputFile,
      format === "svg" ? "utf-8" : "base64"
    );
    return content as string;

  } finally {
    await Promise.allSettled([
      unlink(inputFile),
      unlink(outputFile),
    ]);
  }
}
