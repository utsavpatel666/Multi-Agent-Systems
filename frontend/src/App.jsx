import { useState, useRef, useEffect } from "react";
import axios from "axios";
import WebSocketClient from "./WebSocketClient";

const API = "http://127.0.0.1:8010";
const WS_API = "ws://127.0.0.1:8010";

export default function App() {
  const [authMode, setAuthMode] = useState("login");
  const [active, setActive] = useState(false);

  const [fullName, setFullName] = useState("");
  const [emailOrPhone, setEmailOrPhone] = useState("");
  const [email, setEmail] = useState("");
  const [phoneNumber, setPhoneNumber] = useState("");
  const [password, setPassword] = useState("");
  const [authLoading, setAuthLoading] = useState(false);

  const [sessionId, setSessionId] = useState("");
  const [sessions, setSessions] = useState([]);
  const [input, setInput] = useState("");
  const [deleteName, setDeleteName] = useState("");
  const [messages, setMessages] = useState([]);
  const [files, setFiles] = useState([]);
  const [showFiles, setShowFiles] = useState(false);
  const [loading, setLoading] = useState(false);
  const [wsConnected, setWsConnected] = useState(false);

  const inputRef = useRef(null);
  const fileRef = useRef(null);
  const chatEndRef = useRef(null);
  const wsRef = useRef(null);

  useEffect(() => {
    const token = localStorage.getItem("access_token");
    const savedSession = localStorage.getItem("session_id");

    if (token) {
      let sid = savedSession;

      if (!sid) {
        sid = crypto.randomUUID();
        localStorage.setItem("session_id", sid);
      }

      setSessionId(sid);
      setActive(true);
      connectWebSocket(token);
      loadHistory(sid);
      loadSessions(sid);
      loadFiles();
    }
  }, []);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    return () => {
      wsRef.current?.disconnect();
    };
  }, []);

  const updateLastPendingMessage = (updater) => {
    setMessages((prev) => {
      const pendingIndex = [...prev].reverse().findIndex((msg) => msg.pending);
      if (pendingIndex === -1) return prev;

      const index = prev.length - 1 - pendingIndex;
      return prev.map((msg, i) => (i === index ? updater(msg) : msg));
    });
  };

  const connectWebSocket = async (token) => {
    if (!token) return null;

    if (wsRef.current?.isConnected()) {
      return wsRef.current;
    }

    wsRef.current?.disconnect();
    setWsConnected(false);

    const wsClient = new WebSocketClient(WS_API);

    wsClient.on("connection_established", () => {
      setWsConnected(true);
    });

    wsClient.on("agent_status", (data) => {
      if (data.status === "processing") {
        updateLastPendingMessage((msg) => ({
          ...msg,
          ai_response: "Thinking...",
        }));
      }
    });

    wsClient.on("agent_response", async (data) => {
      const response = data.data || {};
      updateLastPendingMessage((msg) => ({
        ...msg,
        ai_response: response.output || "No response",
        pending: false,
      }));

      setLoading(false);
      await loadSessions(response.session_id || sessionId);
      setTimeout(() => inputRef.current?.focus(), 100);
    });

    wsClient.on("error", (data) => {
      updateLastPendingMessage((msg) => ({
        ...msg,
        ai_response: data.message || "WebSocket error",
        pending: false,
      }));
      setLoading(false);
      setTimeout(() => inputRef.current?.focus(), 100);
    });

    window.addEventListener("disconnected", () => {
      setWsConnected(false);
    }, { once: true });

    await wsClient.connect(token);
    wsRef.current = wsClient;
    setWsConnected(true);

    return wsClient;
  };

  const authHeaders = () => {
    const token = localStorage.getItem("access_token");
    if (!token) {
      console.warn("⚠️ No access token found in localStorage");
      throw new Error("Missing access token");
    }
    return {
      Authorization: `Bearer ${token}`,
    };
  };

  const refreshAccessToken = async () => {
    try {
      const refreshToken = localStorage.getItem("refresh_token");

      const res = await axios.post(
        `${API}/auth/refresh`,
        {},
        {
          headers: {
            Authorization: `Bearer ${refreshToken}`,
          },
        }
      );

      localStorage.setItem("access_token", res.data.access_token);
      localStorage.setItem("refresh_token", res.data.refresh_token);

      return res.data.access_token;
    } catch {
      localStorage.clear();
      setActive(false);
      return null;
    }
  };

  const requestWithAuth = async (config) => {
    try {
      return await axios({
        ...config,
        headers: {
          ...(config.headers || {}),
          ...authHeaders(),
        },
      });
    } catch (err) {
      if (err.response?.status !== 401) {
        throw err;
      }

      const newToken = await refreshAccessToken();

      if (!newToken) {
        throw new Error("Session expired. Please login again.");
      }

      return axios({
        ...config,
        headers: {
          ...(config.headers || {}),
          Authorization: `Bearer ${newToken}`,
        },
      });
    }
  };

  const login = async () => {
    if (!emailOrPhone.trim() || !password.trim() || authLoading) return;

    try {
      setAuthLoading(true);
      const res = await axios.post(`${API}/auth/login`, {
        email_or_phone: emailOrPhone.trim(),
        password: password.trim(),
      });

      localStorage.setItem("access_token", res.data.access_token);
      localStorage.setItem("refresh_token", res.data.refresh_token);

      const sid = crypto.randomUUID();
      localStorage.setItem("session_id", sid);

      setSessionId(sid);
      setActive(true);
      await connectWebSocket(res.data.access_token);

      await loadHistory(sid);
      await loadSessions(sid);
      await loadFiles();

      setTimeout(() => inputRef.current?.focus(), 100);
    } catch (err) {
      alert(err.response?.data?.detail || "Login failed");
    } finally {
      setAuthLoading(false);
    }
  };

  const register = async () => {
    if (
      !fullName.trim() ||
      !email.trim() ||
      !phoneNumber.trim() ||
      !password.trim() ||
      authLoading
    ) {
      return;
    }

    try {
      setAuthLoading(true);
      await axios.post(`${API}/auth/register`, {
        full_name: fullName.trim(),
        email: email.trim().toLowerCase(),
        phone_number: phoneNumber.trim(),
        password: password.trim(),
      });

      alert("Account created successfully. Now login.");
      setAuthMode("login");
      setEmailOrPhone(email);
      setPassword("");
    } catch (err) {
      alert(err.response?.data?.detail || "Register failed");
    } finally {
      setAuthLoading(false);
    }
  };

  const logout = () => {
    wsRef.current?.disconnect();
    wsRef.current = null;
    setWsConnected(false);
    localStorage.clear();
    setActive(false);
    setMessages([]);
    setSessions([]);
    setFiles([]);
    setSessionId("");
  };

  const newChat = async () => {
    const sid = crypto.randomUUID();
    localStorage.setItem("session_id", sid);
    setSessionId(sid);
    setMessages([]);
    setSessions((prev) => [
      { session_id: sid, preview: "New chat", total_messages: 0 },
      ...prev.filter((session) => session.session_id !== sid),
    ]);
    setTimeout(() => inputRef.current?.focus(), 100);
  };

  const normalizeSessions = (rawSessions) => {
    if (Array.isArray(rawSessions)) return rawSessions;

    return Object.entries(rawSessions || {}).map(([key, history]) => {
      const session_id = key.includes(":session:")
        ? key.split(":session:").pop()
        : key;
      const lastMessage = Array.isArray(history) ? history[history.length - 1] : {};

      return {
        session_id,
        preview: lastMessage?.user_query || lastMessage?.user || "New chat",
        total_messages: Array.isArray(history) ? history.length : 0,
        history: Array.isArray(history) ? history : [],
      };
    });
  };

  const loadSessions = async (activeSid = sessionId) => {
    try {
      const res = await requestWithAuth({
        method: "get",
        url: `${API}/agent/history`,
      });

      const loadedSessions = normalizeSessions(res.data.sessions);

      if (activeSid && !loadedSessions.some((session) => session.session_id === activeSid)) {
        loadedSessions.unshift({
          session_id: activeSid,
          preview: "New chat",
          total_messages: 0,
          history: [],
        });
      }

      setSessions(loadedSessions);
    } catch (error) {
      console.error("Error loading sessions:", error.response?.status, error.response?.data?.detail);
      if (activeSid) {
        setSessions([{ session_id: activeSid, preview: "Current chat", total_messages: 0 }]);
      }
    }
  };

  const switchSession = async (sid) => {
    if (!sid || sid === sessionId || loading) return;

    localStorage.setItem("session_id", sid);
    setSessionId(sid);
    await loadHistory(sid);
    setTimeout(() => inputRef.current?.focus(), 100);
  };

  const loadHistory = async (sid) => {
    try {
      const res = await requestWithAuth({
        method: "get",
        url: `${API}/agent/history/${sid}`,
      });

      setMessages(res.data.history || []);
    } catch (error) {
      console.error("Error loading history:", error.response?.status, error.response?.data?.detail);
      setMessages([]);
    }
  };

  const loadFiles = async () => {
    try {
      const res = await requestWithAuth({
        method: "get",
        url: `${API}/document/files`,
      });

      setFiles(res.data.files || []);
    } catch (error) {
      console.error("Error loading files:", error.response?.status, error.response?.data?.detail);
      setFiles([]);
    }
  };

  const sendMessage = async () => {
    const text = input.trim();
    if (!text || loading) return;

    let sid = sessionId;

    if (!sid) {
      sid = crypto.randomUUID();
      localStorage.setItem("session_id", sid);
      setSessionId(sid);
    }

    setInput("");
    setLoading(true);

    const newMsg = {
      user_query: text,
      ai_response: "Thinking...",
      pending: true,
    };

    setMessages((prev) => [...prev, newMsg]);

    try {
      const token = localStorage.getItem("access_token");
      const wsClient = wsRef.current?.isConnected()
        ? wsRef.current
        : await connectWebSocket(token);

      const sent = wsClient?.sendAgentRequest(text, sid);
      if (!sent) {
        throw new Error("WebSocket is not connected");
      }
    } catch (error) {
      updateLastPendingMessage((msg) => ({
        ...msg,
        ai_response: error.message || "WebSocket error",
        pending: false,
      }));
      setLoading(false);
      setTimeout(() => inputRef.current?.focus(), 100);
    }
  };

  const uploadFile = async (e) => {
    const file = e.target.files[0];
    if (!file) return;

    const token = localStorage.getItem("access_token");
    if (!token) {
      alert("Please login first to upload files");
      return;
    }

    const form = new FormData();
    form.append("file", file);

    try {
      await requestWithAuth({
        method: "post",
        url: `${API}/document/upload`,
        data: form,
      });

      await loadFiles();
    } catch (error) {
      console.error("File upload error:", error.response?.status, error.response?.data?.detail);
      alert("File upload failed: " + (error.response?.data?.detail || error.message));
    }

    e.target.value = "";
  };

  const deleteFile = async () => {
    if (!deleteName.trim()) return;

    const token = localStorage.getItem("access_token");
    if (!token) {
      alert("Please login first");
      return;
    }

    try {
      await requestWithAuth({
        method: "delete",
        url: `${API}/document/files/${deleteName.trim()}`,
      });

      setDeleteName("");
      await loadFiles();
    } catch (error) {
      console.error("File delete error:", error.response?.status, error.response?.data?.detail);
      alert("File delete failed: " + (error.response?.data?.detail || error.message));
    }
  };

  if (!active) {
    return (
      <div className="login-page">
        <div className="login-box">
          <h2>{authMode === "login" ? "Login" : "Create Account"}</h2>
          <p>Login first, then use AI chat.</p>

          {authMode === "register" && (
            <>
              <input
                value={fullName}
                placeholder="Full name"
                onChange={(e) => setFullName(e.target.value)}
              />

              <input
                value={email}
                placeholder="Email"
                onChange={(e) => setEmail(e.target.value)}
              />

              <input
                value={phoneNumber}
                placeholder="Phone number"
                onChange={(e) => setPhoneNumber(e.target.value)}
              />
            </>
          )}

          {authMode === "login" && (
            <input
              value={emailOrPhone}
              placeholder="Email or phone number"
              onChange={(e) => setEmailOrPhone(e.target.value)}
            />
          )}

          <input
            type="password"
            value={password}
            placeholder="Password"
            onChange={(e) => setPassword(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                authMode === "login" ? login() : register();
              }
            }}
          />

          <button
            onClick={authMode === "login" ? login : register}
            disabled={authLoading}
          >
            {authLoading ? "Please wait..." : authMode === "login" ? "Login" : "Register"}
          </button>

          <p
            style={{ cursor: "pointer", textAlign: "center" }}
            onClick={() => setAuthMode(authMode === "login" ? "register" : "login")}
          >
            {authMode === "login"
              ? "Create new account"
              : "Already have account? Login"}
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="app">
      <div className="topbar">
        <div className="session-row">
          <span>Session: {sessionId}</span>
          <span className={wsConnected ? "ws-status connected" : "ws-status disconnected"}>
            {wsConnected ? "WebSocket connected" : "WebSocket disconnected"}
          </span>

          <select
            value={sessionId}
            disabled={loading}
            onChange={(e) => switchSession(e.target.value)}
            aria-label="Switch chat session"
          >
            {sessions.map((session) => (
              <option key={session.session_id} value={session.session_id}>
                {session.preview?.slice(0, 48) || "New chat"}
              </option>
            ))}
          </select>
        </div>

        <div className="tools">
          <button onClick={newChat}>New Chat</button>

          <button onClick={() => fileRef.current.click()}>
            Upload File
          </button>

          <input
            type="file"
            ref={fileRef}
            className="hidden-file"
            onChange={uploadFile}
          />

          <input
            className="delete-input"
            value={deleteName}
            placeholder="filename to delete"
            onChange={(e) => setDeleteName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") deleteFile();
            }}
          />

          <button onClick={deleteFile}>Delete</button>

          <button onClick={() => setShowFiles(!showFiles)}>
            {showFiles ? "Hide Files ▲" : "Show Files ▼"}
          </button>

          <button onClick={logout}>Logout</button>
        </div>

        {showFiles && (
          <div className="file-popup">
            {files.length === 0 ? (
              <p>No files</p>
            ) : (
              files.map((f, i) => (
                <div key={i} className="file-name">
                  {f.filename}
                </div>
              ))
            )}
          </div>
        )}
      </div>

      <div className="chat-area">
        {messages.map((msg, i) => (
          <div key={i} className="message-block">
            <div className="user-msg">{msg.user_query || msg.user}</div>
            <div className="ai-msg">{msg.ai_response || msg.assistant}</div>
          </div>
        ))}

        <div ref={chatEndRef} />
      </div>

      <div className="bottom-input">
        <input
          ref={inputRef}
          value={input}
          disabled={loading}
          placeholder="Ask anything..."
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") sendMessage();
          }}
        />

        <button onClick={sendMessage} disabled={loading}>
          {loading ? "Wait..." : "Send"}
        </button>
      </div>
    </div>
  );
}
