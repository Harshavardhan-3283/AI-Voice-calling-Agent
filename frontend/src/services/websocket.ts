import { LiveCallState } from '../types';

type MessageHandler = (event: {
  type: string;
  stage?: string;
  message?: any;
  data?: any;
  call_state?: LiveCallState;
  duration?: number;
  ai_time?: number;
  customer_time?: number;
  outcome?: string;
  [key: string]: any;
}) => void;

class WebSocketClient {
  private ws: WebSocket | null = null;
  private listeners: Set<MessageHandler> = new Set();
  private reconnectTimeout: any = null;

  connect() {
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }

    // The server requires a login token; browsers cannot send headers on WebSocket, so use ?token=
    let token: string | null = null;
    try {
      token =
        sessionStorage.getItem('admin_access_token') ||
        sessionStorage.getItem('client_access_token') ||
        null;
      // Purge legacy durable tokens
      localStorage.removeItem('admin_access_token');
      localStorage.removeItem('client_access_token');
    } catch {
      token = null;
    }
    if (!token) {
      this.reconnectTimeout = setTimeout(() => this.connect(), 3000);
      return;
    }

    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const host = window.location.host;
    const wsUrl = `${protocol}//${host}/ws/live-calls?token=${encodeURIComponent(token)}`;

    try {
      this.ws = new WebSocket(wsUrl);

      this.ws.onopen = () => {
        console.log('[WebSocket] Connected to Voice Agent Telemetry Stream');
      };

      this.ws.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data);
          this.listeners.forEach((listener) => listener(payload));
        } catch (e) {
          console.error('[WebSocket] Error parsing message', e);
        }
      };

      this.ws.onclose = () => {
        console.log('[WebSocket] Disconnected. Reconnecting in 3s...');
        this.reconnectTimeout = setTimeout(() => this.connect(), 3000);
      };

      this.ws.onerror = (err) => {
        console.warn('[WebSocket] Connection error:', err);
        this.ws?.close();
      };
    } catch (err) {
      console.warn('[WebSocket] Initial connection failed:', err);
      this.reconnectTimeout = setTimeout(() => this.connect(), 3000);
    }
  }

  subscribe(handler: MessageHandler) {
    this.listeners.add(handler);
    return () => {
      this.listeners.delete(handler);
    };
  }

  send(data: object) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(data));
    }
  }

  startCallSimulation(leadName: string, phone: string, scenario: string) {
    this.send({
      action: 'START_SIMULATED_CALL',
      lead_name: leadName,
      phone: phone,
      scenario: scenario,
    });
  }

  endCall() {
    this.send({
      action: 'END_SIMULATED_CALL',
    });
  }
}

export const wsClient = new WebSocketClient();
