
import { useEffect, useRef, useState } from "react";
import axios from "axios";
import ReactMarkdown from "react-markdown";
import {
  Send,
  Upload,
  FileText,
  Trash2,
} from "lucide-react";
import "./index.css";

// ==========================================
// TYPES
// ==========================================

type Source = {
  source_file: string;
  page: number;
  chunk_id: number | string | null;
  score: number;
  preview: string;
  source_id?: string;
  hybrid_score?: number;
};

type DocumentFile = {
  filename: string;
  size_kb: number;
};

type Message = {
  role: "user" | "assistant";
  content: string;
  sources?: Source[];
};

type StreamResult = {
  answer: string;
  sources: Source[];
  retrieval_time_seconds: number;
  generation_time_seconds: number;
  total_time_seconds: number;
};

const API_BASE_URL = "http://127.0.0.1:8000/api";

const WELCOME_MESSAGE: Message = {
  role: "assistant",
  content:
    "Hi, I’m your Enterprise AI Knowledge Assistant. Upload a PDF and ask me anything from your documents.",
};

// ==========================================
// APPLICATION
// ==========================================

function App() {
  const [documents, setDocuments] = useState<
    DocumentFile[]
  >([]);

  const [messages, setMessages] = useState<Message[]>([
    WELCOME_MESSAGE,
  ]);

  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);

  // Shows the current streaming stage.
  const [streamStatus, setStreamStatus] = useState("");

  // Prevent concurrent chat requests.
  const requestActiveRef = useRef(false);

  // Allows cancellation on unmount.
  const abortControllerRef = useRef<
    AbortController | null
  >(null);

  // Tracks chat messages synchronously for history.
  const messagesRef = useRef<Message[]>([
    WELCOME_MESSAGE,
  ]);

  // ==========================================
  // DOCUMENT MANAGEMENT
  // ==========================================

  const fetchDocuments = async () => {
    try {
      const response = await axios.get(
        `${API_BASE_URL}/documents`
      );

      setDocuments(response.data.documents);
    } catch (error) {
      console.error(
        "Failed to fetch documents:",
        error
      );

      setDocuments([]);
    }
  };

  useEffect(() => {
    const timer = window.setTimeout(() => void fetchDocuments(), 0);

    return () => {
      window.clearTimeout(timer);
      abortControllerRef.current?.abort();
    };
  }, []);

  // ==========================================
  // MESSAGE HELPERS
  // ==========================================

  const appendMessage = (message: Message) => {
    setMessages((prev) => {
      const updated = [...prev, message];
      messagesRef.current = updated;
      return updated;
    });
  };

  const updateLastAssistantMessage = (
    updater: (message: Message) => Message
  ) => {
    setMessages((prev) => {
      if (prev.length === 0) return prev;

      const updated = [...prev];
      const lastIndex = updated.length - 1;
      const lastMessage = updated[lastIndex];

      if (lastMessage.role !== "assistant") {
        return prev;
      }

      updated[lastIndex] = updater(lastMessage);
      messagesRef.current = updated;

      return updated;
    });
  };

  // ==========================================
  // PROCESS STREAM EVENTS
  // ==========================================

  const processStreamEvent = (
    rawEvent: string,
    onDone: (result: StreamResult) => void
  ) => {
    let eventName = "message";
    const dataLines: string[] = [];

    for (const line of rawEvent.split("\n")) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      }

      if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trimStart());
      }
    }

    if (dataLines.length === 0) return;

    const data = JSON.parse(
      dataLines.join("\n")
    );

    if (eventName === "retrieval") {
      setStreamStatus("Generating answer...");
    }

    if (eventName === "token") {
      const token = String(data.text ?? "");

      if (token) {
        updateLastAssistantMessage(
          (message) => ({
            ...message,
            content: message.content + token,
          })
        );
      }
    }

    if (eventName === "done") {
      onDone(data as StreamResult);
    }

    if (eventName === "error") {
      throw new Error(
        data.message || "AI streaming failed."
      );
    }
  };

  // ==========================================
  // SEND MESSAGE WITH LIVE STREAMING
  // ==========================================

  const sendMessage = async () => {
    const currentQuestion = question.trim();

    if (
      !currentQuestion ||
      requestActiveRef.current
    ) {
      return;
    }

    requestActiveRef.current = true;
    setLoading(true);
    setStreamStatus("Searching documents...");

    // Capture history before adding new messages.
    // Exclude the welcome message and messages
    // associated with uploads or deletions.
    const history = messagesRef.current
      .filter(
        (message, index) =>
          index !== 0 &&
          (
            message.role === "user" ||
            (
              message.role === "assistant" &&
              Boolean(message.sources)
            )
          )
      )
      .map((message) => ({
        role: message.role,
        content: message.content,
      }));

    appendMessage({
      role: "user",
      content: currentQuestion,
    });

    appendMessage({
      role: "assistant",
      content: "",
      sources: [],
    });

    setQuestion("");

    const controller = new AbortController();
    abortControllerRef.current = controller;

    let streamCompleted = false;

    try {
      const response = await fetch(
        `${API_BASE_URL}/chat/stream`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "text/event-stream",
          },
          body: JSON.stringify({
            question: currentQuestion,
            history,
          }),
          signal: controller.signal,
        }
      );

      if (!response.ok) {
        throw new Error(
          `Backend returned HTTP ${response.status}`
        );
      }

      if (!response.body) {
        throw new Error(
          "Streaming is not supported by this browser."
        );
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();

      let buffer = "";

      const handleEvent = (rawEvent: string) => {
        processStreamEvent(
          rawEvent,
          (result) => {
            streamCompleted = true;

            // Replace incremental text with the
            // final authoritative backend response.
            updateLastAssistantMessage(
              (message) => ({
                ...message,
                content: result.answer,
                sources: result.sources || [],
              })
            );

            setStreamStatus("");
          }
        );
      };

      // Read streamed HTTP response chunks.
      while (true) {
        const { value, done } =
          await reader.read();

        if (done) break;

        buffer += decoder
          .decode(value, { stream: true })
          .replace(/\r\n/g, "\n");

        // Each SSE event ends with a blank line.
        let separator = buffer.indexOf("\n\n");

        while (separator !== -1) {
          const rawEvent = buffer.slice(
            0,
            separator
          );

          buffer = buffer.slice(
            separator + 2
          );

          handleEvent(rawEvent);

          separator = buffer.indexOf("\n\n");
        }
      }

      buffer += decoder.decode();

      if (buffer.trim()) {
        handleEvent(buffer);
      }

      if (!streamCompleted) {
        throw new Error(
          "The stream ended before completion."
        );
      }
    } catch (error) {
      if (controller.signal.aborted) {
        return;
      }

      console.error(
        "Streaming error:",
        error
      );

      const errorMessage =
        error instanceof Error
          ? error.message
          : "Unknown error";

      updateLastAssistantMessage(
        (message) => ({
          ...message,
          content:
            message.content +
            (
              message.content
                ? "\n\n"
                : ""
            ) +
            `**Error:** ${errorMessage}`,
        })
      );
    } finally {
      if (
        abortControllerRef.current === controller
      ) {
        abortControllerRef.current = null;
      }

      requestActiveRef.current = false;
      setLoading(false);
      setStreamStatus("");
    }
  };

  // ==========================================
  // UPLOAD PDF
  // ==========================================

  const uploadFile = async (file: File) => {
    if (uploading) return;

    const formData = new FormData();
    formData.append("file", file);

    setUploading(true);

    try {
      await axios.post(
        `${API_BASE_URL}/upload`,
        formData
      );

      await fetchDocuments();

      appendMessage({
        role: "assistant",
        content:
          `Uploaded and indexed **${file.name}** successfully.`,
      });
    } catch (error) {
      console.error("Upload error:", error);

      appendMessage({
        role: "assistant",
        content:
          "Upload failed. Make sure the backend is running and the file is a PDF.",
      });
    } finally {
      setUploading(false);
    }
  };

  // ==========================================
  // DELETE PDF
  // ==========================================

  const deleteDocument = async (
    filename: string
  ) => {
    try {
      await axios.delete(
        `${API_BASE_URL}/documents/${encodeURIComponent(filename)}`
      );

      await fetchDocuments();

      appendMessage({
        role: "assistant",
        content:
          `Deleted **${filename}** and rebuilt the search index.`,
      });
    } catch (error) {
      console.error("Delete error:", error);

      appendMessage({
        role: "assistant",
        content:
          `Failed to delete **${filename}**.`,
      });
    }
  };

  // ==========================================
  // USER INTERFACE
  // ==========================================

  return (
    <div className="app">
      {/* SIDEBAR */}
      <aside className="sidebar">
        <div>
          <h1>Enterprise AI</h1>
          <p>Knowledge Assistant</p>
        </div>

        {/* PDF UPLOAD */}
        <label className="upload-box">
          <Upload size={22} />

          <span>
            {uploading
              ? "Indexing..."
              : "Upload PDF"}
          </span>

          <input
            type="file"
            accept="application/pdf"
            hidden
            disabled={uploading}
            onChange={(e) => {
              const file =
                e.target.files?.[0];

              if (file) {
                void uploadFile(file);
              }

              e.target.value = "";
            }}
          />
        </label>

        {/* DOCUMENT LIST */}
        <div className="document-list">
          <h3>Indexed Documents</h3>

          {documents.length === 0 ? (
            <p className="empty-docs">
              No documents uploaded yet.
            </p>
          ) : (
            documents.map((doc) => (
              <div
                className="document-item"
                key={doc.filename}
              >
                <FileText size={16} />

                <div className="document-meta">
                  <strong>
                    {doc.filename}
                  </strong>

                  <p>
                    {doc.size_kb} KB
                  </p>
                </div>

                <button
                  className="delete-doc-btn"
                  onClick={() =>
                    void deleteDocument(
                      doc.filename
                    )
                  }
                  title="Delete document"
                  disabled={uploading || loading}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))
          )}
        </div>

        {/* RAG INFORMATION */}
        <div className="info-card">
          <FileText size={18} />

          <div>
            <strong>RAG Pipeline</strong>

            <p>
              FAISS + Llama 3.2 + FastAPI
            </p>
          </div>
        </div>
      </aside>

      {/* CHAT PANEL */}
      <main className="chat-panel">
        <header className="chat-header">
          <div>
            <h2>AI Document Chat</h2>

            <p>
              Ask questions grounded in
              uploaded documents
            </p>
          </div>
        </header>

        {/* MESSAGES */}
        <section className="messages">
          {messages.map(
            (message, index) => (
              <div
                key={index}
                className={
                  `message ${message.role}`
                }
              >
                <div className="bubble">
                  <ReactMarkdown>
                    {message.content}
                  </ReactMarkdown>

                  {/* Show thinking status inside
                      the streaming message */}
                  {loading &&
                    index ===
                      messages.length - 1 &&
                    message.role ===
                      "assistant" &&
                    !message.content && (
                      <div className="thinking-status">
                        {streamStatus ||
                          "Thinking..."}
                      </div>
                    )}

                  {/* SOURCES */}
                  {message.sources &&
                    message.sources.length > 0 && (
                      <div className="sources">
                        <strong>
                          Sources
                        </strong>

                        {message.sources.map(
                          (source, i) => (
                            <div
                              key={i}
                              className="source-card"
                            >
                              <p>
                                {source.source_file}
                                {" • Page "}
                                {Number(source.page) + 1}
                              </p>

                              <small>
                                {source.preview}
                              </small>
                            </div>
                          )
                        )}
                      </div>
                    )}
                </div>
              </div>
            )
          )}
        </section>

        {/* CHAT INPUT */}
        <footer className="input-area">
          <input
            value={question}
            onChange={(e) =>
              setQuestion(e.target.value)
            }
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !loading
              ) {
                void sendMessage();
              }
            }}
            placeholder={
              loading
                ? "AI is generating..."
                : "Ask anything from your documents..."
            }
            disabled={loading}
          />

          <button
            onClick={() =>
              void sendMessage()
            }
            disabled={
              loading ||
              !question.trim()
            }
            title={
              loading
                ? "Generating response"
                : "Send message"
            }
          >
            <Send size={18} />
          </button>
        </footer>
      </main>
    </div>
  );
}

export default App;
