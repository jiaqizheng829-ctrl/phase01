import { API_BASE_URL } from "./api";

export type RealtimeEvent = {
  type: string;
  payload: unknown;
};

export type RealtimeStatus = "connected" | "connecting" | "down";

type EventListener = (event: RealtimeEvent) => void;
type StatusListener = (status: RealtimeStatus) => void;

const eventListeners = new Set<EventListener>();
const statusListeners = new Set<StatusListener>();

let socket: WebSocket | null = null;
let status: RealtimeStatus = "down";
let retryTimer: ReturnType<typeof setTimeout> | null = null;
let retryDelay = 1000;

function notify<T>(listener: (value: T) => void, value: T): void {
  try {
    listener(value);
  } catch (error) {
    console.error("Realtime listener failed:", error);
  }
}

function setStatus(next: RealtimeStatus): void {
  if (status === next) return;

  status = next;
  for (const listener of [...statusListeners]) {
    notify(listener, status);
  }
}

function hasListeners(): boolean {
  return eventListeners.size > 0 || statusListeners.size > 0;
}

function websocketUrl(): string {
  const url = new URL(API_BASE_URL, window.location.origin);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  url.pathname = `${url.pathname.replace(/\/+$/, "")}/api/ws`;
  url.search = "";
  url.hash = "";
  return url.toString();
}

function scheduleReconnect(): void {
  if (!hasListeners() || retryTimer !== null) return;

  retryTimer = setTimeout(() => {
    retryTimer = null;
    connect();
  }, retryDelay);

  retryDelay = Math.min(retryDelay * 2, 10000);
}

function connect(): void {
  if (!hasListeners() || socket !== null || retryTimer !== null) {
    return;
  }

  setStatus("connecting");

  let connection: WebSocket;

  try {
    connection = new WebSocket(websocketUrl());
    socket = connection;
  } catch (error) {
    console.error("WebSocket connection failed:", error);
    setStatus("down");
    scheduleReconnect();
    return;
  }

  connection.onopen = () => {
    if (socket !== connection) return;
    retryDelay = 1000;
    setStatus("connected");
  };

  connection.onmessage = (message: MessageEvent) => {
    if (socket !== connection || typeof message.data !== "string") {
      return;
    }

    let parsed: unknown;
    try {
      parsed = JSON.parse(message.data);
    } catch {
      console.warn("Ignored invalid WebSocket JSON.");
      return;
    }

    if (
      typeof parsed !== "object" ||
      parsed === null ||
      !("type" in parsed) ||
      typeof parsed.type !== "string" ||
      !("payload" in parsed)
    ) {
      return;
    }

    const event: RealtimeEvent = {
      type: parsed.type,
      payload: parsed.payload,
    };

    for (const listener of [...eventListeners]) {
      notify(listener, event);
    }
  };

  connection.onerror = () => {
    if (socket !== connection) return;
    setStatus("down");
    connection.close();
  };

  connection.onclose = () => {
    if (socket !== connection) return;
    socket = null;
    setStatus("down");
    scheduleReconnect();
  };
}

function stopIfUnused(): void {
  if (hasListeners()) return;

  if (retryTimer !== null) {
    clearTimeout(retryTimer);
    retryTimer = null;
  }

  const previous = socket;
  socket = null;

  if (previous !== null) {
    previous.close();
  }

  retryDelay = 1000;
  setStatus("down");
}

export function getRealtimeStatus(): RealtimeStatus {
  return status;
}

export function subscribeRealtime(
  onEvent: EventListener,
): () => void {
  eventListeners.add(onEvent);
  connect();

  return () => {
    eventListeners.delete(onEvent);
    stopIfUnused();
  };
}

export function subscribeRealtimeStatus(
  onStatus: StatusListener,
): () => void {
  statusListeners.add(onStatus);
  notify(onStatus, status);
  connect();

  return () => {
    statusListeners.delete(onStatus);
    stopIfUnused();
  };
}