# WebSocket Real-Time Agent API Documentation

## Overview
WebSocket endpoints allow real-time, bidirectional communication between your frontend and backend for agent responses, RAG queries, and status updates.

## Connection

### Connect with JWT Token
```javascript
ws://localhost:8010/ws?token=<JWT_TOKEN>
```

**Required:**
- `token` - Valid JWT token from `/auth/login`

### Example Connection (Frontend)
```javascript
import WebSocketClient from './WebSocketClient';

const ws = new WebSocketClient("ws://localhost:8010");

// Login first to get JWT token
const loginResponse = await fetch("/auth/login", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ email_or_phone: "user@example.com", password: "pass" })
});

const { access_token } = await loginResponse.json();

// Connect via WebSocket
await ws.connect(access_token);
```

---

## Message Types

### 1. **Connection Established** (Server → Client)
```json
{
  "type": "connection_established",
  "message": "Welcome user!",
  "timestamp": "2025-05-19T10:30:00.000Z",
  "user_id": "user123"
}
```

### 2. **Ping/Pong** (Client ↔ Server)

**Client sends:**
```json
{
  "type": "ping"
}
```

**Server responds:**
```json
{
  "type": "pong",
  "timestamp": "2025-05-19T10:30:00.000Z"
}
```

### 3. **Agent Request** (Client → Server)
```json
{
  "type": "agent_request",
  "request": "What is machine learning?"
}
```

**Server responds with status:**
```json
{
  "type": "agent_status",
  "timestamp": "2025-05-19T10:30:00.000Z",
  "status": "processing",
  "details": {
    "request": "What is machine learning?"
  }
}
```

### 4. **Agent Response** (Server → Client)
```json
{
  "type": "agent_response",
  "timestamp": "2025-05-19T10:30:02.000Z",
  "data": {
    "response": "Machine learning is...",
    "session_id": "session_123",
    "model": "groq"
  }
}
```

### 5. **RAG Query** (Client → Server)
```json
{
  "type": "rag_query",
  "query": "Find documents about AI"
}
```

**Server responds with status:**
```json
{
  "type": "agent_status",
  "timestamp": "2025-05-19T10:30:00.000Z",
  "status": "querying_rag",
  "details": {
    "query": "Find documents about AI"
  }
}
```

### 6. **RAG Update** (Server → Client)
```json
{
  "type": "rag_update",
  "timestamp": "2025-05-19T10:30:02.000Z",
  "data": {
    "documents": [
      {"id": "doc1", "content": "...", "score": 0.95},
      {"id": "doc2", "content": "...", "score": 0.87}
    ]
  }
}
```

### 7. **Custom Message** (Client → Server)
```json
{
  "type": "custom",
  "message": "Hello, server!"
}
```

**Server echoes back:**
```json
{
  "type": "custom_echo",
  "message": "Hello, server!",
  "timestamp": "2025-05-19T10:30:00.000Z"
}
```

---

## REST Endpoints (HTTP)

### Get Active Users (Protected)
```http
GET /ws/active-users
Authorization: Bearer <JWT_TOKEN>
```

**Response:**
```json
{
  "status": "success",
  "active_users": ["user1", "user2"],
  "count": 2
}
```

### Get User Connections (Protected)
```http
GET /ws/user-connections/{user_id}
Authorization: Bearer <JWT_TOKEN>
```

**Response:**
```json
{
  "status": "success",
  "user_id": "user123",
  "active_connections": 3
}
```

---

## Frontend Integration Example

```javascript
import WebSocketClient from './WebSocketClient';

function setupWebSocket(jwtToken) {
  const ws = new WebSocketClient("ws://localhost:8010");
  
  // Handle agent responses
  ws.on("agent_response", (data) => {
    console.log("Agent Response:", data.data.response);
    updateUI(data.data);
  });
  
  // Handle status updates
  ws.on("agent_status", (data) => {
    console.log("Status:", data.status);
    showLoadingState(data.status);
  });
  
  // Handle RAG updates
  ws.on("rag_update", (data) => {
    console.log("Documents:", data.data.documents);
    displayDocuments(data.data.documents);
  });
  
  // Handle disconnection
  window.addEventListener("disconnected", () => {
    console.log("Reconnecting...");
    reconnect(jwtToken);
  });
  
  // Connect
  ws.connect(jwtToken).then(() => {
    console.log("✅ WebSocket Connected");
    
    // Send agent request
    ws.sendAgentRequest("What is AI?");
    
    // Send RAG query
    ws.sendRagQuery("documents about artificial intelligence");
  });
  
  return ws;
}
```

---

## Security

✅ **Authentication:** All WebSocket connections require a valid JWT token  
✅ **CORS Middleware:** Configured to allow frontend connections  
✅ **Token Verification:** Tokens are verified before accepting connections  
✅ **User Isolation:** Messages are only sent to the authenticated user  

---

## Files Created

- `backend/service/websocket_service.py` - WebSocket connection manager
- `backend/api/routes/websocket_routes.py` - WebSocket endpoints
- `frontend/src/WebSocketClient.js` - Frontend WebSocket client utility
- `WEBSOCKET_README.md` - This documentation

---

## Notes

- **No middleware changes:** All existing auth and CORS middleware remains intact
- **Backward compatible:** All existing REST endpoints work as before
- **Scalable:** Connection manager supports multiple connections per user
- **Error handling:** Automatic reconnection support for frontend
