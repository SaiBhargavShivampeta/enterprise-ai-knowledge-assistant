import { useEffect, useState } from "react";
import axios from "axios";
import ReactMarkdown from "react-markdown";
import { Send, Upload, FileText, Trash2 } from "lucide-react";
import "./index.css";

type Source = {
  source_file: string;
  page: number;
  chunk_id: number;
  score: number;
  preview: string;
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

const API_BASE_URL = "http://127.0.0.1:8000/api";

function App() {
  const [documents, setDocuments] = useState<DocumentFile[]>([]);
  const [messages, setMessages] = useState<Message[]>([
    {
      role: "assistant",
      content:
        "Hi, I’m your Enterprise AI Knowledge Assistant. Upload a PDF and ask me anything from your documents.",
    },
  ]);

  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);

  const fetchDocuments = async () => {
    try {
      const response = await axios.get(`${API_BASE_URL}/documents`);
      setDocuments(response.data.documents);
    } catch {
      setDocuments([]);
    }
  };

  useEffect(() => {
    fetchDocuments();
  }, []);

  const sendMessage = async () => {
    if (!question.trim()) return;

    const currentQuestion = question;

    setMessages((prev) => [
      ...prev,
      { role: "user", content: currentQuestion },
    ]);

    setQuestion("");
    setLoading(true);

    try {
      const history = messages.map((msg) => ({
  role: msg.role,
  content: msg.content,
}));

const response = await axios.post(`${API_BASE_URL}/chat`, {
  question: currentQuestion,
  history,
});

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: response.data.answer,
          sources: response.data.sources,
        },
      ]);
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content:
            "Something went wrong while contacting the backend. Make sure FastAPI is running.",
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const uploadFile = async (file: File) => {
    const formData = new FormData();
    formData.append("file", file);

    setUploading(true);

    try {
      await axios.post(`${API_BASE_URL}/upload`, formData);
      await fetchDocuments();

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: `Uploaded and indexed **${file.name}** successfully.`,
        },
      ]);
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content:
            "Upload failed. Make sure the backend is running and the file is a PDF.",
        },
      ]);
    } finally {
      setUploading(false);
    }
  };

  const deleteDocument = async (filename: string) => {
    try {
      await axios.delete(`${API_BASE_URL}/documents/${filename}`);
      await fetchDocuments();

      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: `Deleted **${filename}** and rebuilt the search index.`,
        },
      ]);
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: `Failed to delete **${filename}**.`,
        },
      ]);
    }
  };

  return (
    <div className="app">
      <aside className="sidebar">
        <div>
          <h1>Enterprise AI</h1>
          <p>Knowledge Assistant</p>
        </div>

        <label className="upload-box">
          <Upload size={22} />
          <span>{uploading ? "Indexing..." : "Upload PDF"}</span>
          <input
            type="file"
            accept="application/pdf"
            hidden
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) uploadFile(file);
            }}
          />
        </label>

        <div className="document-list">
          <h3>Indexed Documents</h3>

          {documents.length === 0 ? (
            <p className="empty-docs">No documents uploaded yet.</p>
          ) : (
            documents.map((doc) => (
              <div className="document-item" key={doc.filename}>
                <FileText size={16} />

                <div className="document-meta">
                  <strong>{doc.filename}</strong>
                  <p>{doc.size_kb} KB</p>
                </div>

                <button
                  className="delete-doc-btn"
                  onClick={() => deleteDocument(doc.filename)}
                  title="Delete document"
                >
                  <Trash2 size={14} />
                </button>
              </div>
            ))
          )}
        </div>

        <div className="info-card">
          <FileText size={18} />
          <div>
            <strong>RAG Pipeline</strong>
            <p>FAISS + Llama 3.2 + FastAPI</p>
          </div>
        </div>
      </aside>

      <main className="chat-panel">
        <header className="chat-header">
          <div>
            <h2>AI Document Chat</h2>
            <p>Ask questions grounded in uploaded documents</p>
          </div>
        </header>

        <section className="messages">
          {messages.map((message, index) => (
            <div key={index} className={`message ${message.role}`}>
              <div className="bubble">
                <ReactMarkdown>{message.content}</ReactMarkdown>

                {message.sources && message.sources.length > 0 && (
                  <div className="sources">
                    <strong>Sources</strong>

                    {message.sources.map((source, i) => (
                      <div key={i} className="source-card">
                        <p>
                          {source.source_file} • Page {Number(source.page) + 1}
                        </p>
                        <small>{source.preview}</small>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}

          {loading && (
            <div className="message assistant">
              <div className="bubble">Thinking...</div>
            </div>
          )}
        </section>

        <footer className="input-area">
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") sendMessage();
            }}
            placeholder="Ask anything from your documents..."
          />

          <button onClick={sendMessage} disabled={loading}>
            <Send size={18} />
          </button>
        </footer>
      </main>
    </div>
  );
}

export default App;