/**
 * PlantUML renderer — calls the plantuml.jar via Java.
 *
 * The JAR is downloaded to /opt/plantuml.jar in the Dockerfile.
 * PLANTUML_JAR env var overrides the default path.
 *
 * Auto-wraps code in @startuml / @enduml if not already present.
 * Returns SVG string or throws on failure.
 */

import { exec } from "child_process";
import { writeFile, readFile, unlink, rename } from "fs/promises";
import { join, dirname } from "path";
import { tmpdir } from "os";
import { randomUUID } from "crypto";
import { promisify } from "util";

const execAsync = promisify(exec);

const PLANTUML_JAR     = process.env.PLANTUML_JAR ?? "/opt/plantuml.jar";
const MAX_CODE_LEN     = 20_000;
const RENDER_TIMEOUT   = 30_000;   // Java startup is slow on first call

export async function renderPlantUML(
  code: string,
  format: "svg" | "png" = "svg"
): Promise<string> {
  if (code.length > MAX_CODE_LEN) {
    throw new Error(`PlantUML code too long (${code.length} chars, max ${MAX_CODE_LEN})`);
  }

  // Ensure @startuml/@enduml delimiters
  const sanitised = code.replace(/\x00/g, "");
  const wrapped   = sanitised.includes("@startuml")
    ? sanitised
    : `@startuml\n${sanitised}\n@enduml`;

  const id        = randomUUID();
  const inputFile = join(tmpdir(), `${id}.puml`);
  // plantuml writes output alongside the input file
  const outputFile = join(tmpdir(), `${id}.${format}`);

  try {
    await writeFile(inputFile, wrapped, "utf-8");

    const flag = format === "svg" ? "-tsvg" : "-tpng";
    const cmd  = `java -jar "${PLANTUML_JAR}" ${flag} -charset UTF-8 "${inputFile}"`;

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
