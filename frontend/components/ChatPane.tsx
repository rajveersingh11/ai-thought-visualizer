"use client";

import { useEffect, useRef, useState } from "react";
import { streamChat, getToken, ChatResponse } from "@/lib/api";
import { DiagramViewer } from "./DiagramViewer";

interface Message {
  id: string;
  role: "user" | "assistant";
  text: string;
  response?: ChatResponse;
  streaming?: boolean;
}

export function ChatPane() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    getToken().then(setToken);
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function send() {
    if (!input.trim() || !token || loading) return;

    const userMsg: Message = {
      id: crypto.randomUUID(),
      role: "user",
      text: input.trim(),
    };
    const assistantMsg: Message = {
      id: crypto.randomUUID(),
      role: "assistant",
      text: "",
      streaming: true,
    };

    setMessages((prev) => [...prev, userMsg, assistantMsg]);
    setInput("");
    setLoading(true);

    let streamedText = "";

    try {
      for await (const event of streamChat(userMsg.text, sessionId, token)) {
        if (event.error) {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsg.id
                ? { ...m, text: `Error: ${event.error}`, streaming: false }
                : m
            )
          );
          break;
        }

        if (event.token) {
          streamedText += event.token;
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsg.id
                ? { ...m, text: streamedText }
                : m
            )
          );
        }

        if (event.done && event.response) {
          setSessionId(event.response.session_id);
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsg.id
                ? {
                    ...m,
                    text: event.response!.explanation || streamedText,
                    response: event.response,
                    streaming: false,
                  }
                : m
            )
          );
        }
      }
    } finally {
      setLoading(false);
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsg.id ? { ...m, streaming: false } : m
        )
      );
    }
  }

  return (
    <div className="chat-pane">
      <div className="messages">
        {messages.length === 0 && (
          <div className="empty-state">
            <p>Describe a technical idea or system to design.</p>
            <p className="hint">
              Try: "Design a real-time notification system with WebSockets and Redis pub/sub"
            </p>
          </div>
        )}

        {messages.map((msg) => (
          <div key={msg.id} className={`message message--${msg.role}`}>
            <div className="message-bubble">
              {msg.streaming && !msg.text ? (
                <span className="thinking">Thinking…</span>
              ) : (
                <p className="message-text">{msg.text}</p>
              )}
            </div>

            {/* Diagrams */}
            {msg.response?.diagrams?.map((d, i) => (
              <DiagramViewer key={i} diagram={d} />
            ))}

            {/* Follow-up suggestions */}
            {msg.response?.follow_up_suggestions?.length ? (
              <div className="suggestions">
                {msg.response.follow_up_suggestions.map((s, i) => (
                  <button
                    key={i}
                    className="suggestion-chip"
                    onClick={() => setInput(s)}
                  >
                    {s}
                  </button>
                ))}
              </div>
            ) : null}
          </div>
        ))}
        <div ref={bottomRef} />
      </div>

      <div className="input-row">
        <textarea
          className="chat-input"
          value={input}
          placeholder="Describe your technical idea…"
          rows={3}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send();
            }
          }}
          disabled={loading}
        />
        <button
          className="send-btn"
          onClick={send}
          disabled={loading || !input.trim()}
        >
          {loading ? "…" : "Send"}
        </button>
      </div>
    </div>
  );
}
