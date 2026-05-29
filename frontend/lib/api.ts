const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export interface Diagram {
  type:         "mermaid" | "plantuml" | "graphviz" | "dot";
  title:        string;
  code:         string;
  rendered_url: string | null;   // set if MCP server rendered it
  render_error: string | null;   // set if render failed
}

export interface Sections {
  overview:   string;
  components: string;
  data_flow:  string;
  deployment: string;
}

export interface ChatResponse {
  session_id:            string;
  explanation:           string;
  diagrams:              Diagram[];
  sections:              Sections;
  follow_up_suggestions: string[];
  parse_error:           boolean;
}

export interface StreamEvent {
  token?:    string;
  done?:     boolean;
  response?: ChatResponse;
  error?:    string;
}

export async function getToken(userId = "dev-user"): Promise<string> {
  const res  = await fetch(`${API_BASE}/auth/token`, {
    method:  "POST",
    headers: { "Content-Type": "application/json" },
    body:    JSON.stringify({ user_id: userId, project_ids: ["default"] }),
  });
  const data = await res.json();
  return data.access_token;
}

export async function* streamChat(
  message:   string,
  sessionId: string | null,
  token:     string
): AsyncGenerator<StreamEvent> {
  const res = await fetch(`${API_BASE}/chat`, {
    method:  "POST",
    headers: {
      "Content-Type": "application/json",
      "Authorization": `Bearer ${token}`,
    },
    body: JSON.stringify({
      message,
      session_id: sessionId,
      project_id: "default",
      stream:     true,
    }),
  });

  if (!res.ok) {
    yield { error: await res.text() };
    return;
  }

  const reader  = res.body!.getReader();
  const decoder = new TextDecoder();
  let   buffer  = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";

    for (const line of lines) {
      if (line.startsWith("data: ")) {
        try {
          yield JSON.parse(line.slice(6)) as StreamEvent;
        } catch {
          // partial line — skip
        }
      }
    }
  }
}
