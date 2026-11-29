import assert from "node:assert/strict";
import test from "node:test";
import { responseLanguage, selectVoice } from "../src/lib/speech-selection";

const voices = [
  { name: "English US", lang: "en-US", default: true },
  { name: "Hindi India", lang: "hi-IN" },
  { name: "English India", lang: "en-IN" },
];

test("response language uses the API hint and Devanagari text", () => {
  assert.equal(responseLanguage("आज की बिक्री ₹500", "en"), "hi");
  assert.equal(responseLanguage("Recorded sale", "hinglish"), "hinglish");
  assert.equal(responseLanguage("Recorded sale"), "en");
});

test("Hindi and English responses prefer matching Indian voices", () => {
  assert.equal(selectVoice(voices, "hi").voice?.lang, "hi-IN");
  assert.equal(selectVoice(voices, "en").voice?.lang, "en-IN");
  assert.equal(selectVoice(voices, "hinglish").voice?.lang, "en-IN");
});

test("missing Hindi voice falls back without claiming language support", () => {
  const selected = selectVoice(voices.filter(voice => voice.lang !== "hi-IN"), "hi");
  assert.equal(selected.voice?.lang, "en-IN");
  assert.equal(selected.languageAvailable, false);
  assert.equal(selectVoice([], "hi").voice, null);
});
