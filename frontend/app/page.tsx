import { ChatPane } from "@/components/ChatPane";

export default function Home() {
  return (
    <main className="app-shell">
      <header className="app-header">
        <span className="app-logo">✦</span>
        <h1 className="app-title">AI Thought Visualizer</h1>
        <span className="app-subtitle">System design · Diagrams · Architecture</span>
      </header>
      <ChatPane />
    </main>
  );
}
