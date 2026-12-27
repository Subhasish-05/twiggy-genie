"use client";

import { useRef, useState } from "react";

type RecognitionResult = {
  0: {
    transcript: string;
  };
  length: number;
};

type RecognitionEvent = {
  results: ArrayLike<RecognitionResult>;
};

type RecognitionLike = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;

  onresult: ((event: RecognitionEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;

  start(): void;
  stop(): void;
};

type RecognitionConstructor = new () => RecognitionLike;

declare global {
  interface Window {
    SpeechRecognition?: RecognitionConstructor;
    webkitSpeechRecognition?: RecognitionConstructor;
  }
}

export function useVoice(
  onTranscript: (text: string) => void
) {
  const recognitionRef = useRef<RecognitionLike | null>(null);

  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");

  const startListening = (
    language: "en-IN" | "hi-IN" = "en-IN"
  ) => {

    const Recognition =
      window.SpeechRecognition ??
      window.webkitSpeechRecognition;

    if (!Recognition) {
      setError("Voice input is not supported in this browser.");
      return;
    }

    const recognition = new Recognition();

    recognition.lang = language;
    recognition.continuous = false;
    recognition.interimResults = false;

    recognition.onresult = (event) => {

      const result =
        event.results[event.results.length - 1];

      const transcript =
        result?.[0]?.transcript?.trim();

      if (transcript) {
        onTranscript(transcript);
      }
    };

    recognition.onerror = (event) => {
      setError(event.error);
      setListening(false);
    };

    recognition.onend = () => {
      setListening(false);
    };

    recognitionRef.current = recognition;

    setError("");
    setListening(true);

    recognition.start();
  };

  const stopListening = () => {
    recognitionRef.current?.stop();
    setListening(false);
  };

  const speak = (
    text: string,
    language = "en-IN",
    onEnd?: () => void
  ) => {
    if (!window.speechSynthesis) return;

    window.speechSynthesis.cancel();

    const utterance = new SpeechSynthesisUtterance(text);

    utterance.lang = language;
    utterance.rate = 1;
    utterance.pitch = 1;

    utterance.onend = () => onEnd?.();
    utterance.onerror = () => onEnd?.();

    window.speechSynthesis.speak(utterance);
  };

  const stopSpeaking = () => {
    window.speechSynthesis?.cancel();
  };

  return {
    listening,
    error,
    startListening,
    stopListening,
    speak,
    stopSpeaking,
  };
}