"use client";

import { useEffect, useRef, useState } from "react";
import type { Diagram } from "@/lib/api";

interface Props {
  diagram: Diagram;
}

export function DiagramViewer({ diagram }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [rendered, setRendered] = useState(false);

  useEffect(() => {
    if (diagram.type !== "mermaid") return;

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
          fontSize: 14,
        });

        const id = `mermaid-${Math.random().toString(36).slice(2)}`;
        const { svg } = await mermaid.render(id, diagram.code);

        if (!cancelled && ref.current) {
          ref.current.innerHTML = svg;
          setRendered(true);
        }
      } catch (err) {
        if (!cancelled) {
          setError(String(err));
        }
      }
    }

    render();
    return () => { cancelled = true; };
  }, [diagram.code, diagram.type]);

  return (
    <div className="diagram-viewer">
      <div className="diagram-title">{diagram.title}</div>

      {/* Rendered SVG */}
      {!error && <div ref={ref} className="diagram-svg" />}

      {/* Fallback: show raw code if render fails */}
      {error && (
        <div className="diagram-fallback">
          <div className="fallback-notice">
            Could not render diagram — showing source:
          </div>
          <pre className="diagram-code">{diagram.code}</pre>
        </div>
      )}

      {/* Always show raw code in a collapsible for copying */}
      {rendered && (
        <details className="diagram-source">
          <summary>Source</summary>
          <pre className="diagram-code">{diagram.code}</pre>
        </details>
      )}
    </div>
  );
}
