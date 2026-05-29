/**
 * MCP Diagram Server — Phase 3
 *
 * Exposes two interfaces:
 *
 *   1. MCP protocol (StreamableHTTP)
 *      POST /mcp         — JSON-RPC tool calls from MCP clients
 *      Tool: render_diagram({ type, code, format })
 *
 *   2. REST endpoint (used by the Python API for simplicity)
 *      POST /render      — { type, code, format } → { success, content, format }
 *      GET  /health      — { status, renderers }
 *
 * Supported diagram types:
 *   mermaid   — mermaid-cli (via Chromium headless)
 *   plantuml  — plantuml.jar (via Java)
 *   graphviz  — dot/neato CLI
 *
 * Security:
 *   - Input length limits enforced in each renderer
 *   - No shell-injectable user input (code written to temp file, not interpolated)
 *   - Temp files always cleaned up (finally blocks)
 *   - Server bound to 0.0.0.0:3001 (Docker internal network only)
 */

import express, { Request, Response } from "express";
import { McpServer }                   from "@modelcontextprotocol/sdk/server/mcp.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { z }                           from "zod";
import { randomUUID }                  from "crypto";

import { renderMermaid }   from "./renderers/mermaid.js";
import { renderPlantUML }  from "./renderers/plantuml.js";
import { renderGraphviz }  from "./renderers/graphviz.js";

const PORT = parseInt(process.env.PORT ?? "3001", 10);

// ── Render dispatch ───────────────────────────────────────────────────────────

type DiagramType = "mermaid" | "plantuml" | "graphviz";
type OutputFormat = "svg" | "png";

interface RenderResult {
  success: boolean;
  content: string | null;
  format:  OutputFormat;
  error:   string | null;
  type:    DiagramType;
}

async function renderDiagram(
  type: DiagramType,
  code: string,
  format: OutputFormat = "svg"
): Promise<RenderResult> {
  try {
    let content: string;

    switch (type) {
      case "mermaid":
        content = await renderMermaid(code, format);
        break;
      case "plantuml":
        content = await renderPlantUML(code, format);
        break;
      case "graphviz":
        content = await renderGraphviz(code, format);
        break;
      default:
        throw new Error(`Unsupported diagram type: ${type}`);
    }

    return { success: true, content, format, error: null, type };
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    console.error(`[render] ${type} failed:`, message);
    return { success: false, content: null, format, error: message, type };
  }
}

// ── MCP Server ────────────────────────────────────────────────────────────────

const mcpServer = new McpServer({
  name:    "diagram-renderer",
  version: "1.0.0",
});

mcpServer.tool(
  "render_diagram",
  "Render a diagram from Mermaid, PlantUML, or Graphviz DOT source code into SVG or PNG.",
  {
    type:   z.enum(["mermaid", "plantuml", "graphviz"])
              .describe("Diagram language / format"),
    code:   z.string().min(1).max(20_000)
              .describe("Raw diagram source code"),
    format: z.enum(["svg", "png"]).default("svg")
              .describe("Output image format"),
  },
  async ({ type, code, format }) => {
    const result = await renderDiagram(type, code, format);

    if (!result.success || !result.content) {
      return {
        isError: true,
        content: [{ type: "text", text: `Render failed: ${result.error}` }],
      };
    }

    return {
      content: [
        {
          type: "text",
          text: JSON.stringify({
            success: true,
            format:  result.format,
            type:    result.type,
            // Return first 200 chars as preview, full content in data
            preview: result.content.slice(0, 200),
            content: result.content,
          }),
        },
      ],
    };
  }
);

// ── Express App ───────────────────────────────────────────────────────────────

const app = express();
app.use(express.json({ limit: "2mb" }));

// ── MCP endpoint (StreamableHTTP — stateless mode) ────────────────────────────
app.post("/mcp", async (req: Request, res: Response) => {
  const transport = new StreamableHTTPServerTransport({
    sessionIdGenerator: () => randomUUID(),
    onsessioninitialized: () => {},
  });

  res.on("close", () => transport.close());

  try {
    await mcpServer.connect(transport);
    await transport.handleRequest(req, res, req.body);
  } catch (err) {
    if (!res.headersSent) {
      res.status(500).json({ error: "MCP transport error" });
    }
  }
});

// ── REST render endpoint (used by Python API) ─────────────────────────────────
app.post("/render", async (req: Request, res: Response) => {
  const { type, code, format = "svg" } = req.body ?? {};

  if (!type || !code) {
    res.status(400).json({ success: false, error: "Missing 'type' or 'code'" });
    return;
  }

  if (!["mermaid", "plantuml", "graphviz"].includes(type)) {
    res.status(400).json({ success: false, error: `Unknown type: ${type}` });
    return;
  }

  if (!["svg", "png"].includes(format)) {
    res.status(400).json({ success: false, error: `Unknown format: ${format}` });
    return;
  }

  const result = await renderDiagram(type as DiagramType, code, format as OutputFormat);
  res.json(result);
});

// ── Health check ──────────────────────────────────────────────────────────────
app.get("/health", (_req: Request, res: Response) => {
  res.json({
    status:    "ok",
    renderers: ["mermaid", "plantuml", "graphviz"],
    version:   "1.0.0",
  });
});

// ── Start ─────────────────────────────────────────────────────────────────────
app.listen(PORT, "0.0.0.0", () => {
  console.log(`[mcp-diagram] Server running on port ${PORT}`);
  console.log(`[mcp-diagram] MCP endpoint: POST http://0.0.0.0:${PORT}/mcp`);
  console.log(`[mcp-diagram] REST endpoint: POST http://0.0.0.0:${PORT}/render`);
});

process.on("SIGTERM", () => {
  console.log("[mcp-diagram] SIGTERM received — shutting down");
  process.exit(0);
});
