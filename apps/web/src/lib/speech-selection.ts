export type ResponseLanguage = "en" | "hi" | "hinglish";

export type VoiceOption = { lang: string; default?: boolean };

export function responseLanguage(text: string, hint?: string): ResponseLanguage {
  if (hint === "hi" || /[\u0900-\u097f]/.test(text)) return "hi";
  if (hint === "hinglish") return "hinglish";
  return "en";
}

export function selectVoice<T extends VoiceOption>(voices: T[], language: ResponseLanguage):
  { voice: T | null; languageAvailable: boolean; locale: string } {
  const normalized = (voice: T) => voice.lang.toLowerCase().replace("_", "-");
  const target = language === "hi" ? "hi" : "en";
  const exact = voices.find(voice => normalized(voice) === `${target}-in`);
  const sameLanguage = exact ?? voices.find(voice => normalized(voice).startsWith(`${target}-`));
  if (sameLanguage) return { voice: sameLanguage, languageAvailable: true, locale: sameLanguage.lang };
  const fallback = voices.find(voice => normalized(voice) === "en-in")
    ?? voices.find(voice => normalized(voice).startsWith("en-"))
    ?? voices.find(voice => voice.default)
    ?? voices[0]
    ?? null;
  return { voice: fallback, languageAvailable: false, locale: fallback?.lang ?? (language === "hi" ? "hi-IN" : "en-IN") };
}
