"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowLeft, ArrowRight, CheckCircle2, Download, Keyboard, Volume2 } from "lucide-react";

type Language = "en" | "hi";

const copy = {
  en: {
    eyebrow: "Voice setup", title: "Speak to your shop assistant",
    intro: "Wispr Flow is a separate desktop app. It places your spoken words into the text field you select. DukaanMitra does not record your microphone or connect to Flow directly.",
    steps: [
      ["Install Wispr Flow", "Download the Windows or Mac app from Wispr Flow. Open it, sign in, and finish its microphone and accessibility setup."],
      ["Choose your shortcut", "In Flow, open Shortcuts from its Windows system tray or Mac menu bar icon. Use the shortcut shown there for push-to-talk or hands-free dictation."],
      ["Focus the assistant input", "Open a shop's Business assistant, select the large message box, use your Flow shortcut, and speak in Hindi, English, or Hinglish."],
      ["Review, then send", "Check product names, quantities, and rupee amounts in the inserted text. Correct anything needed, then send. Review and approve any proposed business transaction."],
      ["Hear the reply", "Turn Voice on in the assistant. Your browser speaks new responses if speech synthesis is available. Stop or replay any time."],
    ],
    download: "Download Wispr Flow", guide: "Official setup guide", practice: "Try the text field",
    practiceHint: "Select this box and dictate with Flow, or type normally. The words stay on this page and are never submitted.",
    placeholder: "Try: I sold 2 kg rice for ₹120", ready: "Text field ready. Use your Flow shortcut or type. This site is not recording audio.",
    idle: "Select the box to get ready for dictation.", review: "Review what was inserted before sending it in the assistant.",
    clear: "Clear practice text", noText: "Your practice text will appear here.", back: "Home", open: "Open DukaanMitra",
    tip: "Normal typing always works, even if Flow is not installed. A Hindi voice may require an additional voice in your device's system settings.",
  },
  hi: {
    eyebrow: "बोलकर लिखने का सेटअप", title: "अपने व्यापार सहायक से बोलकर बात करें",
    intro: "Wispr Flow आपके कंप्यूटर पर अलग से चलता है। यह आपकी बोली हुई बात चुने हुए बॉक्स में लिखता है। DukaanMitra आपका माइक्रोफ़ोन रिकॉर्ड नहीं करता और Flow से सीधे नहीं जुड़ता।",
    steps: [
      ["Wispr Flow इंस्टॉल करें", "Wispr Flow से Windows या Mac ऐप डाउनलोड करें। ऐप खोलें, साइन इन करें और माइक्रोफ़ोन तथा आवश्यक अनुमति का सेटअप पूरा करें।"],
      ["शॉर्टकट चुनें", "Windows के सिस्टम ट्रे या Mac के मेनू बार में Flow का आइकन खोलें। वहाँ दिखाया गया बोलकर लिखने वाला शॉर्टकट इस्तेमाल करें।"],
      ["संदेश बॉक्स चुनें", "अपनी दुकान का व्यापार सहायक खोलें, बड़ा संदेश बॉक्स चुनें, Flow का शॉर्टकट दबाएँ और हिंदी, अंग्रेज़ी या हिंग्लिश में बोलें।"],
      ["जाँचकर भेजें", "लिखे हुए उत्पाद के नाम, मात्रा और रुपये की राशि जाँचें। ज़रूरत हो तो सुधारें, फिर भेजें। किसी भी व्यापार बदलाव को देखकर मंज़ूर करें।"],
      ["जवाब सुनें", "सहायक में आवाज़ चालू करें। यदि ब्राउज़र में सुविधा है तो जवाब सुनाई देगा। आप उसे रोक या फिर से चला सकते हैं।"],
    ],
    download: "Wispr Flow डाउनलोड करें", guide: "आधिकारिक सेटअप गाइड", practice: "लिखकर देखें",
    practiceHint: "यह बॉक्स चुनकर Flow से बोलें या सामान्य रूप से टाइप करें। यह अभ्यास टेक्स्ट कहीं भेजा नहीं जाता।",
    placeholder: "उदाहरण: मैंने 2 किलो चावल ₹120 में बेचा", ready: "लिखने के लिए तैयार। Flow का शॉर्टकट दबाएँ या टाइप करें। यह साइट ऑडियो रिकॉर्ड नहीं कर रही।",
    idle: "बोलकर लिखने के लिए बॉक्स चुनें।", review: "सहायक में भेजने से पहले लिखे हुए शब्द जाँचें।",
    clear: "अभ्यास टेक्स्ट हटाएँ", noText: "आपका अभ्यास टेक्स्ट यहाँ दिखेगा।", back: "मुख्य पृष्ठ", open: "DukaanMitra खोलें",
    tip: "Flow इंस्टॉल न हो तब भी आप टाइप कर सकते हैं। हिंदी आवाज़ के लिए डिवाइस सेटिंग में अतिरिक्त आवाज़ की ज़रूरत हो सकती है।",
  },
} as const;

export default function VoiceSetupPage() {
  const [language, setLanguage] = useState<Language>("en");
  const [practice, setPractice] = useState("");
  const [focused, setFocused] = useState(false);
  const t = copy[language];
  return <main className="min-h-screen bg-[#f8f8f3] px-4 py-8 text-slate-900 md:py-12">
    <div className="mx-auto max-w-5xl">
      <nav className="flex items-center justify-between gap-3"><Link href="/" className="inline-flex items-center gap-2 rounded-xl px-3 py-2 font-semibold text-teal-900 hover:bg-teal-50"><ArrowLeft size={18} />{t.back}</Link><div className="flex gap-1 rounded-xl border border-teal-200 bg-white p-1" aria-label="Page language"><button onClick={() => setLanguage("en")} aria-pressed={language === "en"} className={`rounded-lg px-3 py-2 text-sm font-semibold ${language === "en" ? "bg-teal-800 text-white" : "text-teal-900"}`}>English</button><button onClick={() => setLanguage("hi")} aria-pressed={language === "hi"} className={`rounded-lg px-3 py-2 text-sm font-semibold ${language === "hi" ? "bg-teal-800 text-white" : "text-teal-900"}`}>हिन्दी</button></div></nav>
      <header className="mt-10 max-w-3xl"><p className="text-sm font-bold uppercase tracking-widest text-teal-700">{t.eyebrow}</p><h1 className="mt-3 text-4xl font-bold leading-tight md:text-5xl">{t.title}</h1><p className="mt-5 text-lg leading-8 text-slate-600">{t.intro}</p><div className="mt-6 flex flex-wrap gap-3"><a href="https://wisprflow.ai/downloads" target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-2 rounded-xl bg-teal-800 px-5 py-3 font-semibold text-white hover:bg-teal-900"><Download size={18} />{t.download}</a><a href="https://docs.wisprflow.ai/articles/3152211871-setup-guide" target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-2 rounded-xl border border-teal-200 bg-white px-5 py-3 font-semibold text-teal-900 hover:bg-teal-50">{t.guide}<ArrowRight size={17} /></a></div></header>
      <section className="mt-12 grid gap-4 md:grid-cols-2" aria-label={language === "hi" ? "सेटअप के चरण" : "Setup steps"}>{t.steps.map(([title, description], index) => <article key={title} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"><div className="flex items-start gap-3"><span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-teal-800 font-bold text-white">{index + 1}</span><div><h2 className="text-lg font-bold">{title}</h2><p className="mt-2 leading-7 text-slate-600">{description}</p></div></div></article>)}</section>
      <section className="mt-8 rounded-2xl border border-amber-200 bg-amber-50 p-5 md:p-7"><div className="flex items-center gap-2 text-xl font-bold text-amber-950"><Keyboard size={22} />{t.practice}</div><p className="mt-2 text-sm leading-6 text-amber-900">{t.practiceHint}</p><label htmlFor="voice-practice" className="mt-5 block font-semibold">{t.practice}</label><textarea id="voice-practice" data-testid="voice-practice" value={practice} onChange={event => setPractice(event.target.value)} onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} rows={4} maxLength={2000} placeholder={t.placeholder} className="mt-2 w-full rounded-xl border border-amber-300 bg-white p-4 text-lg leading-8 text-slate-900" /><p role="status" className={`mt-2 rounded-lg px-3 py-2 text-sm ${focused ? "bg-emerald-100 text-emerald-900" : "bg-white/70 text-amber-900"}`}>{focused ? t.ready : t.idle}</p><div className="mt-4 flex items-center justify-between gap-3"><div className="min-w-0"><p className="text-sm font-semibold">{t.review}</p><p className="mt-1 break-words text-lg">{practice || t.noText}</p></div><button type="button" disabled={!practice} onClick={() => setPractice("")} className="shrink-0 rounded-xl border border-amber-300 bg-white px-3 py-2 text-sm font-semibold disabled:opacity-50">{t.clear}</button></div></section>
      <aside className="mt-6 flex items-start gap-3 rounded-xl bg-teal-50 p-4 text-sm leading-6 text-teal-950"><CheckCircle2 size={22} className="shrink-0" />{t.tip}</aside>
      <div className="mt-8 flex flex-wrap gap-3"><Link href="/shops" className="inline-flex items-center gap-2 rounded-xl bg-teal-800 px-5 py-3 font-semibold text-white">{t.open}<ArrowRight size={18} /></Link><span className="inline-flex items-center gap-2 text-sm text-slate-600"><Volume2 size={18} />{language === "hi" ? "आवाज़ आपके ब्राउज़र और डिवाइस पर निर्भर है।" : "Playback depends on your browser and device voices."}</span></div>
    </div>
  </main>;
}
