/* SetuHaul voice in / voice out (decision D18). Standalone, no dependencies.
 *
 * Voice is an input and output device only: a transcript fills the composer and goes through
 * POST /api/chat like typed text (never auto-sent); the speaker reads only reply text that passed
 * the D8 reply check, exactly as shown, in a voice that matches the reply's language or not at all.
 *
 * Browser: <script src="/static/js/voice.js"></script> defines window.SHVoice.
 * Node:    require("voice.js") returns the pure helpers, for tests (tests/js/voice.test.mjs).
 */
(function (root) {
  "use strict";

  var LANGS = [
    { code: "en-IN", label: "English" },
    { code: "hi-IN", label: "हिन्दी / Hinglish" },
  ];

  // Hinglish replies are Latin script. The demo-laptop check (2026-11-24, /voice-check) found the
  // Google हिन्दी voice reads Latin Hinglish well, and far better than an English voice does.
  var HINGLISH_TTS = "hi-IN";

  var SPEAKABLE_RESULTS = ["passed", "reworded", "template"]; // D8 outcomes that may be spoken
  var VOICES_WAIT_MS = 1500;

  var ERROR_TEXT = {
    "not-allowed": "Microphone blocked. Allow it in the address bar, or type instead.",
    "service-not-allowed": "Microphone blocked. Allow it in the address bar, or type instead.",
    "no-speech": "Didn't hear anything. Hold the mic and speak, or type instead.",
    "audio-capture": "No microphone found. Plug one in, or type instead.",
    network: "Voice needs an internet connection. Type instead.",
    aborted: "Listening stopped. Try again, or type instead.",
    "language-not-supported": "This language isn't available for voice here. Type instead.",
    unsupported: "Voice isn't available in this browser. Type instead.",
  };
  var ERROR_DEFAULT = "Voice didn't work. Type instead.";

  // ------------------------------------------------------------------ pure helpers

  /** Rule 3: speak only replies whose D8 reply check passed, was reworded, or fell back to the
   *  template. Missing trace, "not_worded", or anything unknown -> false. */
  function speakable(trace) {
    try {
      var rc = trace && trace.reply_check;
      return !!rc && SPEAKABLE_RESULTS.indexOf(rc.result) !== -1;
    } catch (e) {
      return false;
    }
  }

  /** DriverFacts.language -> BCP-47 tag for speech. The trace stores facts with defaults left out,
   *  so a missing language means the contract default "en". Anything unknown -> null (don't speak). */
  function replyLang(factsLanguage) {
    if (factsLanguage === undefined || factsLanguage === null || factsLanguage === "") {
      return "en-IN";
    }
    switch (String(factsLanguage).toLowerCase()) {
      case "en":
        return "en-IN";
      case "hi":
        return "hi-IN";
      case "hinglish":
        return HINGLISH_TTS;
      default:
        return null;
    }
  }

  function normTag(tag) {
    return String(tag || "")
      .replace(/_/g, "-")
      .toLowerCase();
  }

  /** Rule 4: a voice whose lang matches the full tag (hi-IN), else the primary subtag (hi), else
   *  null. Never another language. Ties go to localService voices, then to list order. */
  function pickVoice(voices, lang) {
    var want = normTag(lang);
    if (!want || !voices || !voices.length) return null;
    var primary = want.split("-")[0];
    var list = Array.prototype.slice.call(voices);
    function best(match) {
      var hits = list.filter(function (v) {
        return v && match(normTag(v.lang));
      });
      if (!hits.length) return null;
      var local = hits.filter(function (v) {
        return v.localService === true;
      });
      return (local.length ? local : hits)[0];
    }
    return (
      best(function (t) {
        return t === want;
      }) ||
      best(function (t) {
        return t.split("-")[0] === primary;
      })
    );
  }

  /** Driver-facing line for a SpeechRecognitionErrorEvent.error code (unknown -> default line). */
  function errorText(code) {
    return Object.prototype.hasOwnProperty.call(ERROR_TEXT, code) ? ERROR_TEXT[code] : ERROR_DEFAULT;
  }

  // Emoji (with variation selectors / ZWJ sequences / skin tones) and the symbols TTS reads aloud.
  var EMOJI_RE =
    /\p{Extended_Pictographic}(?:️|[\u{1F3FB}-\u{1F3FF}])*(?:‍\p{Extended_Pictographic}(?:️|[\u{1F3FB}-\u{1F3FF}])*)*/gu;
  var SYMBOL_RE = /[·→•*_️]/g;

  /** Strip emoji and the symbols · → • * _ ; collapse whitespace. Digits, HH:MM times, dock codes
   *  (D2) and words, in any script, are left exactly as they are. */
  function cleanForSpeech(text) {
    return String(text == null ? "" : text)
      .replace(EMOJI_RE, " ")
      .replace(SYMBOL_RE, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  var helpers = {
    LANGS: LANGS,
    HINGLISH_TTS: HINGLISH_TTS,
    speakable: speakable,
    replyLang: replyLang,
    pickVoice: pickVoice,
    errorText: errorText,
    cleanForSpeech: cleanForSpeech,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = helpers;
  }
  if (typeof root.window === "undefined" && typeof root.document === "undefined") {
    return; // Node: pure helpers only
  }

  // ------------------------------------------------------------------ browser wiring

  var win = root;

  function safe(fn) {
    if (typeof fn !== "function") return;
    try {
      fn.apply(null, Array.prototype.slice.call(arguments, 1));
    } catch (e) {
      // never throw out of a callback
      if (win.console && win.console.error) win.console.error("SHVoice callback failed", e);
    }
  }

  function Recognition() {
    return win.SpeechRecognition || win.webkitSpeechRecognition || null;
  }

  function synth() {
    return "speechSynthesis" in win && typeof win.SpeechSynthesisUtterance === "function"
      ? win.speechSynthesis
      : null;
  }

  function supported() {
    return {
      listen: !!win.isSecureContext && !!Recognition(),
      speak: !!synth(),
    };
  }

  function voicesNow() {
    var s = synth();
    try {
      return s ? s.getVoices() || [] : [];
    } catch (e) {
      return [];
    }
  }

  /** Voices for `lang`, waiting for `voiceschanged` (max 1.5 s) if none match yet. */
  function voiceFor(lang) {
    return new Promise(function (resolve) {
      var s = synth();
      if (!s) return resolve(null);
      var hit = pickVoice(voicesNow(), lang);
      if (hit) return resolve(hit);
      var done = false;
      function finish() {
        if (done) return;
        done = true;
        try {
          s.removeEventListener("voiceschanged", onChange);
        } catch (e) {
          /* old browsers */
        }
        resolve(pickVoice(voicesNow(), lang));
      }
      function onChange() {
        if (pickVoice(voicesNow(), lang)) finish();
      }
      try {
        s.addEventListener("voiceschanged", onChange);
      } catch (e) {
        /* old browsers: rely on the timeout */
      }
      setTimeout(finish, VOICES_WAIT_MS);
    });
  }

  function hasVoice(lang) {
    return voiceFor(lang).then(function (v) {
      return !!v;
    });
  }

  function stopSpeaking() {
    var s = synth();
    try {
      if (s) s.cancel();
    } catch (e) {
      /* ignore */
    }
  }

  /** Speak `text` exactly as shown (emoji and · → • * _ removed) in a voice for `lang`.
   *  Resolves true once handed to a matching voice; false if unsupported, no matching voice
   *  (never another language's voice), or nothing left to say. Cancels any current speech first. */
  function speak(text, lang) {
    stopSpeaking();
    var s = synth();
    var say = cleanForSpeech(text);
    if (!s || !say || !lang) return Promise.resolve(false);
    return voiceFor(lang).then(function (voice) {
      if (!voice) return false;
      try {
        var u = new win.SpeechSynthesisUtterance(say);
        u.voice = voice;
        u.lang = voice.lang || lang;
        s.cancel();
        s.speak(u);
        return true;
      } catch (e) {
        return false;
      }
    });
  }

  /** Hold-to-talk dictation. onText(finalText) is called at most once, when recognition ends with
   *  something heard. opts: {onInterim(text), onError(code, message), onEnd()}. Returns {stop()}. */
  function startListening(lang, onText, opts) {
    opts = opts || {};
    var ended = false;
    function end() {
      if (ended) return;
      ended = true;
      safe(opts.onEnd);
    }
    function fail(code) {
      safe(opts.onError, code, errorText(code));
    }

    var Rec = Recognition();
    if (!win.isSecureContext || !Rec) {
      fail("unsupported");
      end();
      return { stop: function () {} };
    }

    stopSpeaking(); // don't let the mic hear our own speaker
    var rec;
    var finalText = "";
    var lastInterim = "";
    var delivered = false;
    var blocked = false;

    try {
      rec = new Rec();
      rec.lang = lang;
      rec.interimResults = true;
      rec.continuous = false;
      rec.maxAlternatives = 1;
    } catch (e) {
      fail("unsupported");
      end();
      return { stop: function () {} };
    }

    rec.onresult = function (ev) {
      try {
        var fin = "";
        var interim = "";
        for (var i = 0; i < ev.results.length; i++) {
          var r = ev.results[i];
          var t = r && r[0] ? r[0].transcript : "";
          if (r.isFinal) fin += t;
          else interim += t;
        }
        finalText = fin;
        lastInterim = (fin + interim).trim();
        if (interim) safe(opts.onInterim, lastInterim);
      } catch (e) {
        /* ignore malformed events */
      }
    };
    rec.onerror = function (ev) {
      var code = (ev && ev.error) || "unknown";
      if (code === "not-allowed" || code === "service-not-allowed") blocked = true;
      fail(code);
    };
    rec.onend = function () {
      // A release before Chrome marks the result final still gives the driver what was heard:
      // it lands in the editable composer, never sent without the driver pressing Send.
      var heard = (finalText || lastInterim).trim();
      if (!delivered && !blocked && heard) {
        delivered = true;
        safe(onText, heard);
      }
      end();
    };

    try {
      rec.start();
    } catch (e) {
      fail((e && e.name === "NotAllowedError" && "not-allowed") || "unknown");
      end();
    }

    return {
      stop: function () {
        try {
          rec.stop();
        } catch (e) {
          end();
        }
      },
    };
  }

  win.SHVoice = {
    LANGS: LANGS,
    HINGLISH_TTS: HINGLISH_TTS,
    supported: supported,
    startListening: startListening,
    speak: speak,
    stopSpeaking: stopSpeaking,
    hasVoice: hasVoice,
    speakable: speakable,
    replyLang: replyLang,
    errorText: errorText,
    pickVoice: pickVoice,
    cleanForSpeech: cleanForSpeech,
  };
})(typeof window !== "undefined" ? window : globalThis);
