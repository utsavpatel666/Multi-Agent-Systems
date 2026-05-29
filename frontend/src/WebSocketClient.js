class WebSocketClient {
  constructor(baseUrl = "ws://localhost:8010") {
    this.baseUrl = baseUrl;
    this.ws = null;
    this.token = null;
    this.messageHandlers = {};
  }

  connect(token) {
    return new Promise((resolve, reject) => {
      this.token = token;
      const wsUrl = `${this.baseUrl}/ws?token=${encodeURIComponent(token)}`;
      let opened = false;

      try {
        this.ws = new WebSocket(wsUrl);

        this.ws.onopen = (event) => {
          opened = true;
          console.log("WebSocket connected");
          resolve(event);
        };

        this.ws.onmessage = (event) => {
          let data;

          try {
            data = JSON.parse(event.data);
          } catch (error) {
            console.error("Invalid WebSocket message:", event.data);
            this.emit("message_error", { error, raw: event.data });
            return;
          }

          console.log("WebSocket received:", data);

          const handler = this.messageHandlers[data.type];
          if (handler) {
            handler(data);
          }
        };

        this.ws.onerror = (error) => {
          console.error("WebSocket error:", error);
          if (!opened) {
            reject(error);
          }
        };

        this.ws.onclose = (event) => {
          console.log("WebSocket disconnected");
          this.emit("disconnected", event);
        };
      } catch (error) {
        reject(error);
      }
    });
  }

  send(type, data = {}) {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      console.error("WebSocket not connected");
      return false;
    }

    this.ws.send(JSON.stringify({
      type,
      ...data,
      timestamp: new Date().toISOString(),
    }));

    return true;
  }

  on(messageType, handler) {
    this.messageHandlers[messageType] = handler;
  }

  off(messageType) {
    delete this.messageHandlers[messageType];
  }

  emit(eventType, data) {
    const event = new CustomEvent(eventType, { detail: data });
    window.dispatchEvent(event);
  }

  sendAgentRequest(query, sessionId) {
    return this.send("agent_request", {
      query,
      request: query,
      session_id: sessionId,
    });
  }

  sendRagQuery(query) {
    return this.send("rag_query", { query });
  }

  ping() {
    return this.send("ping");
  }

  sendCustom(message) {
    return this.send("custom", { message });
  }

  disconnect() {
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
  }

  isConnected() {
    return this.ws && this.ws.readyState === WebSocket.OPEN;
  }
}

export default WebSocketClient;
