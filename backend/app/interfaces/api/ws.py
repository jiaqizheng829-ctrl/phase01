from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.infrastructure.realtime import connection_manager


router = APIRouter()


@router.websocket("/api/ws")
async def dashboard_websocket(websocket: WebSocket) -> None:
    await connection_manager.connect(websocket)
    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break
    except WebSocketDisconnect:
        pass
    finally:
        connection_manager.disconnect(websocket)