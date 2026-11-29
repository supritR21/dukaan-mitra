"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { responseLanguage, selectVoice, type ResponseLanguage } from "@/lib/speech-selection";

const STORAGE_KEY = "dukaan-mitra-voice-output";
type SpokenResponse = { text: string; language: ResponseLanguage };

export function useAssistantSpeech() {
  const [supported, setSupported] = useState(false);
  const [enabled, setEnabled] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [notice, setNotice] = useState("");
  const [lastResponse, setLastResponse] = useState<SpokenResponse | null>(null);
  const utteranceRef = useRef<SpeechSynthesisUtterance | null>(null);

  useEffect(() => {
    if (typeof window === "undefined" || !("speechSynthesis" in window) || !("SpeechSynthesisUtterance" in window)) return;
    const synthesis = window.speechSynthesis;
    const updateVoices = () => setVoices(synthesis.getVoices());
    const initialize = window.setTimeout(() => {
      setSupported(true);
      try { setEnabled(window.localStorage.getItem(STORAGE_KEY) === "true"); }
      catch { setEnabled(false); }
      updateVoices();
    }, 0);
    synthesis.addEventListener("voiceschanged", updateVoices);
    return () => {
      window.clearTimeout(initialize);
      synthesis.removeEventListener("voiceschanged", updateVoices);
      synthesis.cancel();
      utteranceRef.current = null;
    };
  }, []);

  const stop = useCallback(() => {
    if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
    utteranceRef.current = null;
    setSpeaking(false);
  }, []);

  const speak = useCallback((text: string, hint?: string, force = false) => {
    const clean = text.trim();
    if (!clean) return;
    const language = responseLanguage(clean, hint);
    setLastResponse({ text: clean, language });
    if (!supported) { setNotice("Voice playback is unavailable in this browser. You can read the response above."); return; }
    if (!enabled && !force) return;
    const synthesis = window.speechSynthesis;
    synthesis.cancel();
    const available = synthesis.getVoices();
    const selected = selectVoice(available.length ? available : voices, language);
    const utterance = new SpeechSynthesisUtterance(clean);
    if (selected.voice) utterance.voice = selected.voice;
    utterance.lang = selected.locale;
    utterance.rate = 0.95;
    utterance.onstart = () => { if (utteranceRef.current === utterance) setSpeaking(true); };
    utterance.onend = () => { if (utteranceRef.current === utterance) { setSpeaking(false); utteranceRef.current = null; } };
    utterance.onerror = event => {
      if (utteranceRef.current === utterance) {
        setSpeaking(false);
        utteranceRef.current = null;
        if (event.error !== "canceled" && event.error !== "interrupted") {
          setNotice("Playback could not start. Check your device sound and browser voice settings.");
        }
      }
    };
    utteranceRef.current = utterance;
    setNotice(language === "hi" && !selected.languageAvailable
      ? "No Hindi voice is available on this device. Using another available voice; pronunciation may vary."
      : "");
    synthesis.speak(utterance);
  }, [enabled, supported, voices]);

  const toggle = useCallback(() => {
    const next = !enabled;
    try { window.localStorage.setItem(STORAGE_KEY, String(next)); }
    catch { /* Playback still works for this page when storage is unavailable. */ }
    if (!next) stop();
    setEnabled(next);
    setNotice(next ? "Voice playback is on for new responses." : "Voice playback is off.");
  }, [enabled, stop]);

  const replay = useCallback(() => {
    if (lastResponse) speak(lastResponse.text, lastResponse.language, true);
  }, [lastResponse, speak]);

  return { supported, enabled, speaking, notice, lastResponse, toggle, stop, speak, replay };
}
