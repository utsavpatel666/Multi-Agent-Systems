# 🚀 WebSocket Implementation - Getting Started

## ✅ What Was Added

### New Files Created:
1. **`backend/service/websocket_service.py`** - WebSocket connection manager
2. **`backend/api/routes/websocket_routes.py`** - WebSocket endpoints with JWT auth
3. **`frontend/src/WebSocketClient.js`** - Frontend WebSocket client utility
4. **`backend/test_websocket.py`** - Test script for WebSocket
5. **`WEBSOCKET_README.md`** - Complete WebSocket documentation

### Files Modified:
- **`backend/main.py`** - Added WebSocket routes import and router
- **`backend/requirements.txt`** - Added `websockets==12.0`

### ✅ Preserved:
- ✓ All authentication middleware
- ✓ All CORS middleware  
- ✓ All existing routes and endpoints
- ✓ Login/register/auth functionality

---

## 🎯 Quick Start

### Step 1: Install Dependencies
```bash
cd backend
pip install -r requirements.txt
```

### Step 2: Start Backend Server
```bash
# Terminal 1 - Backend Server
cd backend
python main.py
```
Expected output:
```
INFO:     Uvicorn running on http://127.0.0.1:8010 [press ENTER to quit]
```

### Step 3: Test WebSocket (Multiple Terminals)

**Terminal 2 - Get JWT Token:**
```bash
curl -X POST http://localhost:8010/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email_or_phone": "test@example.com", "password": "testpass123"}'
```

Expected response:
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer"
}
```

Copy the `access_token` value.

**Terminal 3 - Test WebSocket Connection:**
```bash
cd backend
python test_websocket.py <paste_your_access_token_here>
```

Example:
```bash
python test_websocket.py eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ0ZXN0dXNlciIsImV4cCI6MTcxNzI0NTAwMH0.abc123...
```

---

## 📡 WebSocket Endpoints

### Main WebSocket Endpoint
```
ws://localhost:8010/ws?token=<JWT_TOKEN>
```

### HTTP Management Endpoints
```
GET /ws/active-users (requires auth)
GET /ws/user-connections/{user_id} (requires auth)
```

---

## 💬 Message Types

### Server → Client
- `connection_established` - Initial welcome message
- `agent_status` - Agent processing status
- `agent_response` - Agent answer/response
- `rag_update` - Document search results
- `pong` - Response to ping
- `custom_echo` - Echo of custom message

### Client → Server
- `ping` - Keep-alive signal
- `agent_request` - Ask agent a question
- `rag_query` - Search documents
- `custom` - Send custom message

---

## 🧪 Testing Scenarios

### Test 1: Check Active Users
```bash
curl -H "Authorization: Bearer <TOKEN>" http://localhost:8010/ws/active-users
```

### Test 2: Manual WebSocket with WebSocket CLI Tool
```bash
# Install websocat if not present:
# brew install websocat (macOS)
# choco install websocat (Windows)

websocat "ws://localhost:8010/ws?token=<JWT_TOKEN>"
# Then type and send messages like:
# {"type": "ping"}
# {"type": "agent_request", "request": "Hello"}
```

---

## 🎨 Frontend Integration

In your React component:

```javascript
import WebSocketClient from './WebSocketClient';

function AgentChat() {
  const [ws, setWs] = useState(null);
  const [response, setResponse] = useState('');
  
  useEffect(() => {
    const wsClient = new WebSocketClient("ws://localhost:8010");
    
    wsClient.on("agent_response", (data) => {
      setResponse(data.data.response);
    });
    
    ws.connect(localStorage.getItem('access_token'))
      .then(() => setWs(wsClient));
    
    return () => wsClient.disconnect();
  }, []);
  
  const sendQuery = (query) => {
    ws?.sendAgentRequest(query);
  };
  
  return (
    <div>
      <input onChange={(e) => sendQuery(e.target.value)} />
      <div>{response}</div>
    </div>
  );
}
```

---

## 🔐 Security Notes

✅ **JWT Token Required** - All WebSocket connections require valid JWT  
✅ **Token Verification** - Tokens verified on connection  
✅ **User Isolation** - Each user only receives their own messages  
✅ **CORS Enabled** - Frontend can connect from different origins  
✅ **No Breaking Changes** - All existing auth preserved  

---

## 📊 Architecture

```
Frontend (WebSocketClient.js)
         ↓
    [ws://endpoint?token]
         ↓
FastAPI WebSocket Endpoint (/ws)
         ↓
    JWT Verification
         ↓
Connection Manager
  ├─ Manages active connections
  ├─ Routes messages by user_id
  └─ Broadcasts to all user connections
         ↓
Agent/RAG Services
  ├─ Process agent requests
  ├─ Query documents
  └─ Send updates back via WebSocket
```

---

## 🛠️ Troubleshooting

**Connection Refused:**
- Make sure backend server is running on port 8010
- Check: `http://127.0.0.1:8010/` loads successfully

**Invalid Token Error:**
- Get fresh JWT token using `/auth/login`
- Token might be expired (default access token lifetime: 30 minutes)

**Message Not Received:**
- Check token is still valid
- Ensure WebSocket is in OPEN state
- Check browser console for errors

**"Token verification failed":**
- The WebSocket endpoint uses the same `SECRET_KEY` and `ALGORITHM` as `/auth/login`
- Check `.env` if tokens work for HTTP routes but fail for WebSocket

---

## 📝 Files Location

```
project/
├── backend/
│   ├── main.py (MODIFIED - added websocket import)
│   ├── requirements.txt (MODIFIED - added websockets)
│   ├── service/
│   │   └── websocket_service.py (NEW)
│   ├── api/routes/
│   │   └── websocket_routes.py (NEW)
│   └── test_websocket.py (NEW - test script)
├── frontend/
│   └── src/
│       └── WebSocketClient.js (NEW - client utility)
├── WEBSOCKET_README.md (NEW - full documentation)
└── WEBSOCKET_QUICKSTART.md (THIS FILE)
```

---

## ✨ Next Steps

1. ✅ Install dependencies
2. ✅ Start backend server
3. ✅ Test WebSocket with test script
4. ✅ Integrate WebSocketClient in frontend
5. ✅ Connect agent logic to WebSocket messages
6. ✅ Deploy to production

---

## 🆘 Support

All WebSocket handling is in:
- **Backend Logic:** `backend/service/websocket_service.py`
- **Routes:** `backend/api/routes/websocket_routes.py`
- **Frontend Utility:** `frontend/src/WebSocketClient.js`

Check `WEBSOCKET_README.md` for detailed message examples and REST endpoints.
