#!/usr/bin/env python3
"""
WebSocket Connection Test Script
Tests WebSocket connectivity and message flow
"""

import asyncio
import websockets
import json
import sys
from datetime import datetime

async def test_websocket(token):
    """Test WebSocket connection with token"""
    
    ws_url = f"ws://localhost:8010/ws?token={token}"
    print(f"\n🔗 Connecting to: {ws_url}")
    
    try:
        async with websockets.connect(ws_url) as websocket:
            print("✅ Connected to WebSocket!\n")
            
            # Receive welcome message
            welcome = await websocket.recv()
            print(f"📨 Welcome: {json.dumps(json.loads(welcome), indent=2)}\n")
            
            # Test 1: Send ping
            print("🔄 Test 1: Sending PING...")
            await websocket.send(json.dumps({"type": "ping"}))
            pong = await websocket.recv()
            print(f"📨 Received PONG: {json.dumps(json.loads(pong), indent=2)}\n")
            
            # Test 2: Send agent request
            print("🤖 Test 2: Sending Agent Request...")
            await websocket.send(json.dumps({
                "type": "agent_request",
                "request": "What is Python?"
            }))
            response = await websocket.recv()
            print(f"📨 Agent Status: {json.dumps(json.loads(response), indent=2)}\n")
            
            # Test 3: Send RAG query
            print("📚 Test 3: Sending RAG Query...")
            await websocket.send(json.dumps({
                "type": "rag_query",
                "query": "Find documents about programming"
            }))
            response = await websocket.recv()
            print(f"📨 RAG Status: {json.dumps(json.loads(response), indent=2)}\n")
            
            # Test 4: Send custom message
            print("💬 Test 4: Sending Custom Message...")
            await websocket.send(json.dumps({
                "type": "custom",
                "message": "Hello WebSocket!"
            }))
            response = await websocket.recv()
            print(f"📨 Echo: {json.dumps(json.loads(response), indent=2)}\n")
            
            print("✅ All tests completed successfully!")
            
    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python test_websocket.py <JWT_TOKEN>")
        print("\nExample:")
        print("  python test_websocket.py eyJhbGc...")
        sys.exit(1)
    
    token = sys.argv[1]
    asyncio.run(test_websocket(token))
