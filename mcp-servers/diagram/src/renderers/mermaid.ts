/**
 * Mermaid renderer — calls the mmdc CLI (installed globally).
 *
 * mmdc requires a headless browser (Chromium) to render.
 * The Dockerfile sets PUPPETEER_EXECUTABLE_PATH to the system Chromium.
 *
 * Input validation:
 *   - Code stripped of null bytes and oversized input rejected
 *   - Temp files cleaned up even on error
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

const MAX_CODE_LEN = 20_000;
const RENDER_TIMEOUT_MS = 20_000;  // mermaid-cli can be slow on first run

export async function renderMermaid(
  code: string,
  format: "svg" | "png" = "svg"
): Promise<string> {
  if (code.length > MAX_CODE_LEN) {
    throw new Error(`Mermaid code too long (${code.length} chars, max ${MAX_CODE_LEN})`);
  }

  const id       = randomUUID();
  const inputFile  = join(tmpdir(), `${id}.mmd`);
  const outputFile = join(tmpdir(), `${id}.${format}`);

  const puppeteerConfig = JSON.stringify({
    executablePath: process.env.PUPPETEER_EXECUTABLE_PATH ?? "/usr/bin/chromium",
    args: ["--no-sandbox", "--disable-setuid-sandbox"],
  });
  const configFile = join(tmpdir(), `${id}-puppeteer.json`);

  try {
    await writeFile(inputFile, code.replace(/\x00/g, ""), "utf-8");
    await writeFile(configFile, puppeteerConfig, "utf-8");

    const cmd = [
      "mmdc",
      `-i "${inputFile}"`,
      `-o "${outputFile}"`,
      `-b transparent`,
      `--puppeteerConfigFile "${configFile}"`,
    ].join(" ");

    await execAsync(cmd, { timeout: RENDER_TIMEOUT_MS });

    const content = await readFile(
      outputFile,
      format === "svg" ? "utf-8" : "base64"
    );
    return content as string;

  } finally {
    // Always clean up temp files
    await Promise.allSettled([
      unlink(inputFile),
      unlink(outputFile),
      unlink(configFile),
    ]);
  }
}
