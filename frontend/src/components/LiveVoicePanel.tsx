import React, { useEffect, useRef, useState } from "react";
import {
  Hand,
  Mic,
  MicOff,
  Play,
  Radio,
  Square,
  Wifi,
  WifiOff,
} from "lucide-react";
import { MicPcmStreamer, PcmAudioPlayer } from "../liveAudio";
import type { DraftSession } from "../types";

interface LiveVoicePanelProps {
  schemaId: string;
  onDraftReceived: (draft: DraftSession) => void;
}

interface LiveLogEntry {
  role: "system" | "user" | "assistant" | "barge-in";
  text: string;
}

const VAD_BARGE_IN_THRESHOLD = 0.08;

export const LiveVoicePanel: React.FC<LiveVoicePanelProps> = ({
  schemaId,
  onDraftReceived,
}) => {
  const [connected, setConnected] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const [mode, setMode] = useState<"dry-run" | "live">("dry-run");
  const [micLevel, setMicLevel] = useState(0);
  const [chunksSent, setChunksSent] = useState(0);
  const [logs, setLogs] = useState<LiveLogEntry[]>([]);

  const wsRef = useRef<WebSocket | null>(null);
  const streamerRef = useRef<MicPcmStreamer | null>(null);
  const playerRef = useRef<PcmAudioPlayer>(new PcmAudioPlayer());
  const lastBargeInRef = useRef<number>(0);

  const appendLog = (role: LiveLogEntry["role"], text: string) => {
    setLogs((prev) => [...prev.slice(-7), { role, text }]);
  };

  const disconnect = () => {
    streamerRef.current?.stop();
    streamerRef.current = null;
    playerRef.current.stop();
    wsRef.current?.close();
    wsRef.current = null;
    setStreaming(false);
    setConnected(false);
    setMicLevel(0);
  };

  useEffect(() => {
    return () => disconnect();
  }, []);

  const connect = () => {
    if (wsRef.current) return;
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${window.location.host}/ws/live`);

    ws.onopen = () => {
      setConnected(true);
      setChunksSent(0);
      ws.send(
        JSON.stringify({
          type: "start",
          schema_id: schemaId,
          reference_context: "Live PWA voice stream",
        })
      );
    };

    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      switch (msg.type) {
        case "ready":
          setMode(msg.mode);
          appendLog(
            "system",
            `Connected (${msg.mode.toUpperCase()} · ${msg.sample_rate} Hz PCM16)`
          );
          break;
        case "session_started":
          appendLog("system", `Live session ready for schema '${msg.schema_id}'.`);
          break;
        case "audio_ack":
          setChunksSent(msg.chunks);
          break;
        case "input_transcript":
          if (msg.is_final) {
            appendLog("user", msg.text);
          }
          break;
        case "assistant_transcript":
          appendLog("assistant", msg.text);
          break;
        case "assistant_audio":
          playerRef.current.enqueuePcm24k(msg.data);
          break;
        case "interrupted":
          playerRef.current.stop();
          appendLog("barge-in", msg.message || "Interrupted by barge-in.");
          break;
        case "draft":
          onDraftReceived(msg.payload as DraftSession);
          break;
        case "error":
          appendLog("system", `Error: ${msg.message}`);
          break;
        default:
          break;
      }
    };

    ws.onclose = () => {
      setConnected(false);
      setStreaming(false);
      wsRef.current = null;
    };

    wsRef.current = ws;
  };

  const startMicStream = async () => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
      connect();
      return;
    }
    const streamer = new MicPcmStreamer();
    try {
      await streamer.start({
        onRmsLevel: (rms) => setMicLevel(Math.min(1, rms * 6)),
        onChunk: (base64Pcm16, rms) => {
          const ws = wsRef.current;
          if (!ws || ws.readyState !== WebSocket.OPEN) return;

          // Automatic local VAD barge-in if user speaks while assistant audio is playing
          const now = Date.now();
          if (
            playerRef.current.isPlaying() &&
            rms > VAD_BARGE_IN_THRESHOLD &&
            now - lastBargeInRef.current > 800
          ) {
            lastBargeInRef.current = now;
            playerRef.current.stop();
            ws.send(JSON.stringify({ type: "barge_in", reason: "client_vad" }));
          }

          ws.send(
            JSON.stringify({
              type: "audio_chunk",
              data: base64Pcm16,
              mime_type: "audio/pcm;rate=16000",
            })
          );
        },
      });
      streamerRef.current = streamer;
      setStreaming(true);
      appendLog("system", "Streaming 16 kHz PCM16 mic audio...");
    } catch (err) {
      appendLog(
        "system",
        `Mic error: ${err instanceof Error ? err.message : String(err)}`
      );
    }
  };

  const endTurn = () => {
    streamerRef.current?.stop();
    streamerRef.current = null;
    setStreaming(false);
    setMicLevel(0);
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "audio_end" }));
    }
  };

  const triggerBargeIn = () => {
    playerRef.current.stop();
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(
        JSON.stringify({ type: "barge_in", reason: "manual_button" })
      );
    }
  };

  const simulateDryRunBargeIn = () => {
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    const dummyPcm = btoa("\x00\x01".repeat(640));
    ws.send(
      JSON.stringify({
        type: "audio_chunk",
        data: dummyPcm,
        mime_type: "audio/pcm;rate=16000",
      })
    );
    ws.send(
      JSON.stringify({
        type: "audio_end",
        fallback_transcript:
          "Test unit 07 pe 95 kmph pe highway expansion joint pe dashboard buzz aa raha hai, severity 3",
      })
    );
    setTimeout(() => {
      if (ws.readyState !== WebSocket.OPEN) return;
      ws.send(JSON.stringify({ type: "barge_in", reason: "demo_barge_in" }));
      ws.send(
        JSON.stringify({
          type: "audio_end",
          fallback_transcript: "Wait, speed 105 kmph tha and severity 4",
        })
      );
    }, 600);
  };

  return (
    <section className="card" style={{ marginBottom: 20 }}>
      <div className="card-header">
        <h2 className="card-title">
          <Radio size={18} /> Gemini Live Bidirectional Audio &amp; Barge-In (`/ws/live`)
        </h2>
        <div className="btn-row">
          <span className={`badge ${mode === "live" ? "live" : "dry-run"}`}>
            {connected ? <Wifi size={13} /> : <WifiOff size={13} />}
            {connected ? `WS Connected (${mode})` : "WS Disconnected"}
          </span>
          {connected ? (
            <button type="button" onClick={disconnect} className="preset-chip">
              Disconnect
            </button>
          ) : (
            <button type="button" onClick={connect} className="btn-primary">
              Connect Live WS
            </button>
          )}
        </div>
      </div>

      <div className="btn-row" style={{ marginBottom: 12 }}>
        <button
          type="button"
          className={streaming ? "btn-recording" : "btn-primary"}
          disabled={!connected}
          onClick={streaming ? endTurn : startMicStream}
        >
          {streaming ? <Square size={14} /> : <Mic size={14} />}
          {streaming ? "End Turn & Extract" : "Stream 16 kHz Mic PCM"}
        </button>

        <button
          type="button"
          disabled={!connected}
          onClick={triggerBargeIn}
        >
          <Hand size={14} /> Barge-In Interrupt
        </button>

        {mode === "dry-run" && (
          <button
            type="button"
            disabled={!connected}
            onClick={simulateDryRunBargeIn}
            className="preset-chip"
          >
            <Play size={13} /> Simulate PCM + Barge-In Demo
          </button>
        )}

        <span className="muted">
          {streaming ? `Mic RMS: ${Math.round(micLevel * 100)}%` : ""}
          {chunksSent > 0 ? ` · ${chunksSent} PCM chunk(s)` : ""}
        </span>
      </div>

      {logs.length > 0 && (
        <div className="trace-list">
          {logs.map((entry, idx) => (
            <div key={idx} className="trace-step">
              <strong style={{ textTransform: "uppercase", fontSize: "0.75rem" }}>
                [{entry.role}]
              </strong>{" "}
              {entry.text}
            </div>
          ))}
        </div>
      )}
    </section>
  );
};
