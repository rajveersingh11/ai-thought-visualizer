"use client";

import { useEffect, useRef, useState } from "react";
import type { Diagram } from "@/lib/api";

interface Props {
  diagram: Diagram;
}

type RenderState = "server" | "client" | "source" | "error";

export function DiagramViewer({ diagram }: Props) {
  const clientRef     = useRef<HTMLDivElement>(null);
  const [state, setState]     = useState<RenderState>(
    // If the API already provided a server-rendered URL, start there
    diagram.rendered_url ? "server" : "client"
  );
  const [clientError, setClientError] = useState<string | null>(null);

  // ── Client-side Mermaid render (fallback when no server URL) ──────────────
  useEffect(() => {
    if (state !== "client") return;
    if (diagram.type !== "mermaid") {
      // Non-mermaid with no server render — show source
      setState("source");
      return;
    }

    let cancelled = false;

    async function render() {
      try {
        const mermaid = (await import("mermaid")).default;
        mermaid.initialize({
          startOnLoad: false,
          theme: window.matchMedia("(prefers-color-scheme: dark)").matches
            ? "dark"
            : "default",
          fontFamily: "inherit",
          fontSize:   14,
        });

        const id      = `mermaid-${Math.random().toString(36).slice(2)}`;
        const { svg } = await mermaid.render(id, diagram.code);

        if (!cancelled && clientRef.current) {
          clientRef.current.innerHTML = svg;
        }
      } catch (err) {
        if (!cancelled) {
          setClientError(String(err));
          setState("source");
        }
      }
    }

    render();
    return () => { cancelled = true; };
  }, [diagram.code, diagram.type, state]);

  return (
    <div className="diagram-viewer">
      {/* Header row */}
      <div className="diagram-header">
        <span className="diagram-title">{diagram.title}</span>
        <span className="diagram-badge">
          {diagram.rendered_url ? "server-rendered" : diagram.type}
        </span>
      </div>

      {/* ── Server-rendered SVG (from MCP diagram server) ── */}
      {state === "server" && diagram.rendered_url && (
        <div className="diagram-svg server-render">
          <img
            src={diagram.rendered_url}
            alt={diagram.title}
            style={{ maxWidth: "100%", height: "auto" }}
            onError={() => {
              // Server image failed to load — fall back to client-side
              setState(diagram.type === "mermaid" ? "client" : "source");
            }}
          />
        </div>
      )}

      {/* ── Client-side Mermaid render ── */}
      {state === "client" && (
        <div ref={clientRef} className="diagram-svg client-render" />
      )}

      {/* ── Raw source fallback ── */}
      {state === "source" && (
        <div className="diagram-fallback">
          {clientError && (
            <div className="fallback-notice">
              Render failed — showing source code:
            </div>
          )}
          <pre className="diagram-code">{diagram.code}</pre>
        </div>
      )}

      {/* ── Collapsible source (always available for copying) ── */}
      {state !== "source" && (
        <details className="diagram-source">
          <summary>Source ({diagram.type})</summary>
          <pre className="diagram-code">{diagram.code}</pre>
        </details>
      )}
    </div>
  );
}
