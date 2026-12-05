import React, { useEffect, useRef, useState } from "react";
import { Mic, MicOff, Paperclip, Sparkles, Upload } from "lucide-react";

interface VoiceCaptureCardProps {
  schemaId: string;
  loading: boolean;
  onExtract: (payload: {
    transcript: string;
    referenceContext: string;
    mediaFile?: File;
  }) => Promise<void>;
}

const PRESETS_BY_SCHEMA: Record<
  string,
  Array<{ label: string; context: string; transcript: string }>
> = {
  vehicle_road_test: [
    {
      label: "Hinglish Door Rattle (65 km/h)",
      context: "TEST-UNIT-04, dry tarmac, 29C",
      transcript:
        "Test unit 04 pe 65 kmph pe rough asphalt aate hi front left door se khad-khad rattle aa raha hai, severity 4, har baar repeat ho raha hai.",
    },
    {
      label: "Sunroof Squeak on Speed Breaker",
      context: "PROTOTYPE-B, city loop",
      transcript:
        "Prototype B, 30 kmph over speed breaker, slight chu-chu squeak from sunroof headliner, severity 2, intermittent.",
    },
    {
      label: "Highway Wind Noise (110 km/h)",
      context: "TEST-UNIT-09, expressway run",
      transcript:
        "At 110 kmph on smooth highway, clear wind whistle near left A-pillar, severity 3, happens every time above 100.",
    },
  ],
  facility_maintenance: [
    {
      label: "Rooftop AHU Water Leak (Hazard)",
      context: "Building B walkthrough, Shift 1",
      transcript:
        "AHU-03 in rooftop HVAC has urgent water leak dripping near electrical panel, immediate safety hazard!",
    },
    {
      label: "Basement Pump Vibration",
      context: "Utility inspection",
      transcript:
        "PUMP-11 in basement utilities showing abnormal bearing vibration and overheating, high priority.",
    },
  ],
  manufacturing_qa: [
    {
      label: "Paint Booth Bubble Hold (6 units)",
      context: "Shift B QA Patrol",
      transcript:
        "Line-02 paint booth pe 6 units mein paint run bubble mila hai, severity 4, quarantine hold karo.",
    },
    {
      label: "Weld Cell Spatter Rework",
      context: "Body-in-white audit",
      transcript:
        "Lot-408 at weld cell has weld spatter on 3 parts, severity 3, send for rework.",
    },
  ],
};

interface SpeechRecognitionEventLike {
  results: {
    length: number;
    [index: number]: {
      [index: number]: { transcript: string };
    };
  };
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((ev: SpeechRecognitionEventLike) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export const VoiceCaptureCard: React.FC<VoiceCaptureCardProps> = ({
  schemaId,
  loading,
  onExtract,
}) => {
  const presets = PRESETS_BY_SCHEMA[schemaId] ?? PRESETS_BY_SCHEMA.vehicle_road_test;
  const [transcript, setTranscript] = useState(presets[0].transcript);
  const [referenceContext, setReferenceContext] = useState(presets[0].context);

  useEffect(() => {
    const next = PRESETS_BY_SCHEMA[schemaId] ?? PRESETS_BY_SCHEMA.vehicle_road_test;
    setTranscript(next[0].transcript);
    setReferenceContext(next[0].context);
  }, [schemaId]);
  const [recording, setRecording] = useState(false);
  const [mediaFile, setMediaFile] = useState<File | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);

  const toggleVoiceCapture = () => {
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionLike;
      webkitSpeechRecognition?: new () => SpeechRecognitionLike;
    };
    const SpeechRec = win.SpeechRecognition || win.webkitSpeechRecognition;

    if (!SpeechRec) {
      alert(
        "Web Speech API is not supported in this browser. Type/edit the transcript or pick a demo preset."
      );
      return;
    }

    if (recording && recognitionRef.current) {
      recognitionRef.current.stop();
      setRecording(false);
      return;
    }

    const rec = new SpeechRec();
    rec.lang = "en-IN";
    rec.interimResults = false;
    rec.continuous = true;
    rec.onresult = (event) => {
      const parts: string[] = [];
      for (let i = 0; i < event.results.length; i += 1) {
        parts.push(event.results[i][0].transcript);
      }
      setTranscript(parts.join(" ").trim());
    };
    rec.onerror = () => setRecording(false);
    rec.onend = () => setRecording(false);

    recognitionRef.current = rec;
    setRecording(true);
    rec.start();
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0] ?? null;
    setMediaFile(file);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!transcript.trim() && !mediaFile) return;
    await onExtract({
      transcript: transcript.trim(),
      referenceContext: referenceContext.trim(),
      mediaFile: mediaFile ?? undefined,
    });
  };

  return (
    <section className="card">
      <div className="card-header">
        <h2 className="card-title">
          <Mic size={18} /> 1. Voice Narration & Clip Capture
        </h2>
        <button
          type="button"
          className={recording ? "btn-recording" : ""}
          onClick={toggleVoiceCapture}
        >
          {recording ? <MicOff size={15} /> : <Mic size={15} />}
          {recording ? "Stop Mic" : "Speak (en-IN)"}
        </button>
      </div>

      <div className="field">
        <label>Quick Demo Presets (Indian English / Hinglish shorthand)</label>
        <div className="btn-row">
          {presets.map((preset) => (
            <button
              key={preset.label}
              type="button"
              className="preset-chip"
              onClick={() => {
                setTranscript(preset.transcript);
                setReferenceContext(preset.context);
              }}
            >
              {preset.label}
            </button>
          ))}
        </div>
      </div>

      <form onSubmit={handleSubmit}>
        <div className="field">
          <label htmlFor="ref-context">Reference Context (Optional)</label>
          <input
            id="ref-context"
            value={referenceContext}
            onChange={(e) => setReferenceContext(e.target.value)}
            placeholder="e.g., TEST-UNIT-04, dry tarmac, 29C"
          />
        </div>

        <div className="field">
          <label htmlFor="voice-transcript">
            10–20s Voice Transcript (Optional when a video/audio clip is attached)
          </label>
          <textarea
            id="voice-transcript"
            rows={4}
            value={transcript}
            onChange={(e) => setTranscript(e.target.value)}
            placeholder="Speak, paste a short observation, or leave blank and attach a video/audio clip..."
          />
        </div>

        <div className="field">
          <label htmlFor="media-clip">
            Video / Audio Clip (Multipart upload — supports large phone clips via Gemini Files API)
          </label>
          <div className="btn-row">
            <label
              htmlFor="media-clip"
              className="btn-link"
              style={{ marginBottom: 0, cursor: "pointer" }}
            >
              <Paperclip size={15} />
              {mediaFile ? `${mediaFile.name} (${(mediaFile.size / (1024 * 1024)).toFixed(1)} MB)` : "Attach Clip"}
            </label>
            <input
              id="media-clip"
              type="file"
              accept="video/*,audio/*,image/*"
              onChange={handleFileChange}
              style={{ display: "none" }}
            />
            {mediaFile && (
              <button
                type="button"
                onClick={() => setMediaFile(null)}
                className="preset-chip"
              >
                Clear
              </button>
            )}
          </div>
        </div>

        <button
          type="submit"
          className="btn-primary"
          disabled={loading || (!transcript.trim() && !mediaFile)}
          style={{ width: "100%" }}
        >
          {loading ? <Upload size={16} /> : <Sparkles size={16} />}
          {loading ? "Running ADK Pipeline..." : "Extract & Validate Draft"}
        </button>
      </form>
    </section>
  );
};
