import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Send, Sparkles, Loader2, X, Mic, MicOff,
  Volume2, VolumeX, Globe, ChevronUp, ChevronDown,
  Check, Search, ChevronRight, ArrowLeft,
} from 'lucide-react';
import type { AccentOption, LanguageOption, Painting } from '../../types';
import { askQuestion, fetchPaintingInfo } from '../../services/api';
import { speak as speakSpeech, stopSpeaking, type SpeakHandle } from '../../services/speech';
import { useVoiceInput } from '../../hooks/useVoiceInput';
import { DEFAULT_ACCENT, DEFAULT_LANGUAGE, LANGUAGES } from '../../data/languages';

interface Props {
  painting: Painting;
  language?: LanguageOption;
  accent?: AccentOption;
  onLanguageChange?: (lang: LanguageOption, accent: AccentOption) => void;
  floorPanelVisible?: boolean;
}

const SUGGESTIONS: Record<string, string[]> = {
  starry: ["What do the sky swirls symbolize?", "What was Van Gogh's mental state while painting this?"],
  mona: ["Why does her enigmatic smile shift?", "Who was the real Mona Lisa?"],
  wave: ["What boats are battling the rogue wave?", "Why is Mount Fuji depicted so small?"],
  pearl: ["Is the famous pearl earring actually real?", 'What is a Dutch golden age "tronie"?'],
  card: ["Why did Cezanne paint card players?", "How did this work influence Cubism?"],
  inter: ["What makes Interchange so valuable?", "What technique did De Kooning use?"],
  vine: ["Was this really the only painting Van Gogh sold?", "Who bought The Red Vineyard?"],
  salv: ["Who authenticated Salvator Mundi?", "What does the crystal orb represent?"],
  roof: ["When did Van Gogh paint this?", "What technique did Van Gogh use here?"],
};
function getSuggestions(p: Painting): string[] {
  const t = (p.title || '').toLowerCase();
  if (t.includes('starry')) return SUGGESTIONS.starry;
  if (t.includes('mona')) return SUGGESTIONS.mona;
  if (t.includes('wave') || t.includes('kanagawa')) return SUGGESTIONS.wave;
  if (t.includes('pearl')) return SUGGESTIONS.pearl;
  if (t.includes('card')) return SUGGESTIONS.card;
  if (t.includes('interchange')) return SUGGESTIONS.inter;
  if (t.includes('vineyard')) return SUGGESTIONS.vine;
  if (t.includes('salvator')) return SUGGESTIONS.salv;
  if (t.includes('roof')) return SUGGESTIONS.roof;
  return ['What is the historical significance?', 'Tell me an interesting detail about this work'];
}

/* ── Inline Language Picker (opens upward) ── */
const LanguagePicker: React.FC<{
  currentLanguage: LanguageOption;
  currentAccent: AccentOption;
  onSelect: (l: LanguageOption, a: AccentOption) => void;
  onClose: () => void;
}> = ({ currentLanguage, currentAccent, onSelect, onClose }) => {
  const [activeLang, setActiveLang] = useState<LanguageOption | null>(null);
  const [search, setSearch] = useState('');
  const searchRef = useRef<HTMLInputElement>(null);
  useEffect(() => { setTimeout(() => searchRef.current?.focus(), 40); }, []);

  const filtered = search.trim()
    ? LANGUAGES.filter((l) =>
      l.name.toLowerCase().includes(search.toLowerCase()) ||
      l.nativeName.toLowerCase().includes(search.toLowerCase()) ||
      l.id.toLowerCase().includes(search.toLowerCase())
    )
    : LANGUAGES;

  return (
    <div
      className="absolute bottom-full mb-2 left-0 z-[200] w-80 rounded-2xl overflow-hidden flex flex-col shadow-2xl"
      style={{
        background: 'linear-gradient(180deg,rgba(18,14,10,0.99) 0%,rgba(8,6,4,1) 100%)',
        border: '1px solid rgba(212,175,55,0.35)',
        boxShadow: '0 -20px 60px rgba(0,0,0,0.85),0 0 30px rgba(212,175,55,0.1)',
        backdropFilter: 'blur(24px)',
        maxHeight: '430px',
      }}
      onClick={(e) => e.stopPropagation()}
    >
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-white/[0.08]" style={{ background: 'rgba(255,255,255,0.025)' }}>
        {activeLang ? (
          <button onClick={() => setActiveLang(null)} className="flex items-center gap-1.5 text-xs text-amber-300 hover:text-amber-200 transition-colors px-2 py-1 rounded-lg bg-amber-500/10 border border-amber-500/20 font-medium">
            <ArrowLeft className="w-3.5 h-3.5" /> Languages
          </button>
        ) : (
          <span className="text-amber-400 text-xs font-semibold uppercase tracking-wider">Language & Accent</span>
        )}
        <button onClick={onClose} className="p-1 text-stone-400 hover:text-stone-200 transition-colors rounded-full hover:bg-white/[0.06]"><X className="w-4 h-4" /></button>
      </div>

      {!activeLang ? (
        <div className="flex flex-col overflow-hidden">
          <div className="p-3 border-b border-white/[0.06] bg-black/20">
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-stone-400 pointer-events-none" />
              <input ref={searchRef} type="text" placeholder="Search language..." value={search} onChange={(e) => setSearch(e.target.value)}
                className="w-full pl-9 pr-3 py-1.5 text-xs bg-black/50 border border-white/[0.1] focus:border-amber-500/50 rounded-xl text-stone-100 placeholder:text-stone-500 outline-none transition-all" />
            </div>
          </div>
          <div className="overflow-y-auto p-2 space-y-0.5" style={{ maxHeight: '290px' }}>
            {filtered.length === 0 ? (
              <div className="py-5 text-center text-xs text-stone-500">No languages found</div>
            ) : filtered.map((lang) => {
              const isSel = currentLanguage.id === lang.id;
              return (
                <button key={lang.id}
                  onClick={() => lang.accents.length > 1 ? setActiveLang(lang) : (onSelect(lang, lang.accents[0]), onClose())}
                  className={`w-full flex items-center justify-between px-3 py-2 rounded-xl transition-all text-left group ${isSel ? 'bg-amber-500/15 border border-amber-500/30' : 'hover:bg-white/[0.05] border border-transparent'}`}
                >
                  <div className="flex items-center gap-2.5">
                    <span className="text-lg">{lang.flag}</span>
                    <div>
                      <div className="flex items-center gap-1.5">
                        <span className="text-xs font-medium text-stone-100 font-serif">{lang.nativeName}</span>
                        {lang.nativeName !== lang.name && <span className="text-[10px] text-stone-400">({lang.name})</span>}
                      </div>
                      <p className="text-[10px] text-stone-500">{lang.accents.length > 1 ? `${lang.accents.length} accents` : lang.accents[0].name}</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-1">
                    {isSel && <Check className="w-3 h-3 text-amber-400" />}
                    {lang.accents.length > 1 && <ChevronRight className="w-3 h-3 text-stone-500 group-hover:text-amber-300 transition-colors" />}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="flex flex-col overflow-hidden">
          <div className="px-4 py-2.5 bg-white/[0.02] border-b border-white/[0.06] flex items-center gap-2">
            <span className="text-xl">{activeLang.flag}</span>
            <div>
              <div className="text-xs font-medium text-amber-200 font-serif">{activeLang.nativeName}</div>
              <div className="text-[10px] text-stone-400">Choose regional accent:</div>
            </div>
          </div>
          <div className="overflow-y-auto p-2 space-y-0.5" style={{ maxHeight: '290px' }}>
            {activeLang.accents.map((acc) => {
              const isSel = currentLanguage.id === activeLang.id && currentAccent.code === acc.code;
              return (
                <button key={acc.code} onClick={() => { onSelect(activeLang, acc); onClose(); }}
                  className={`w-full flex items-center justify-between px-3 py-2.5 rounded-xl transition-all text-left ${isSel ? 'bg-amber-500/20 border border-amber-500/40' : 'hover:bg-white/[0.05] border border-white/[0.04]'}`}
                >
                  <div className="flex items-center gap-2.5">
                    <span className="text-xl">{acc.flag}</span>
                    <div>
                      <div className="text-xs font-medium text-stone-100">{acc.name}</div>
                      <div className="text-[10px] font-mono text-stone-400">{acc.code}</div>
                    </div>
                  </div>
                  {isSel && <div className="flex items-center gap-1 text-[11px] text-amber-300 font-medium"><Check className="w-3 h-3" /> Active</div>}
                </button>
              );
            })}
          </div>
        </div>
      )}

      <div className="px-3.5 py-2 border-t border-white/[0.06] flex items-center justify-between text-[10px] text-stone-500" style={{ background: 'rgba(0,0,0,0.3)' }}>
        <span>{currentAccent.flag} {currentLanguage.nativeName} {currentAccent.code}</span>
        <span className="text-amber-500/70">Google Translate + Gemini</span>
      </div>
    </div>
  );
};

/* ═══ Main PaintingAskBar ═══════════════════════════════════ */
export const PaintingAskBar: React.FC<Props> = ({
  painting,
  language = DEFAULT_LANGUAGE,
  accent = DEFAULT_ACCENT,
  onLanguageChange,
  floorPanelVisible = false,
}) => {
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [lastQ, setLastQ] = useState('');
  const [answer, setAnswer] = useState('');
  const [showAnswer, setShowAnswer] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [isNarrating, setIsNarrating] = useState(false);
  const [narration, setNarration] = useState('');
  const [narrationLoading, setNarrationLoading] = useState(true);
  const [showLangPicker, setShowLangPicker] = useState(false);
  const [panelExpanded, setPanelExpanded] = useState(false);
  const speakHandleRef = useRef<SpeakHandle | null>(null);
  const langBtnRef = useRef<HTMLDivElement>(null);
  const suggestions = getSuggestions(painting);

  const stopSpeech = useCallback(() => {
    speakHandleRef.current?.cancel();
    speakHandleRef.current = null;
    stopSpeaking();
    setIsSpeaking(false);
    setIsNarrating(false);
  }, []);

  const speak = useCallback((text: string, onDone?: () => void) => {
    speakHandleRef.current?.cancel();
    speakHandleRef.current = null;
    if (!text?.trim()) return;
    const handle = speakSpeech(text, { lang: accent.code });
    speakHandleRef.current = handle;
    handle.done.then(() => {
      if (speakHandleRef.current === handle) {
        speakHandleRef.current = null;
        setIsSpeaking(false);
        setIsNarrating(false);
        onDone?.();
      }
    });
  }, [accent.code]);

  useEffect(() => {
    let cancelled = false;
    setNarrationLoading(true);
    setNarration('');
    setAnswer('');
    setLastQ('');
    setShowAnswer(false);
    stopSpeech();

    fetchPaintingInfo(painting.id, accent.code)
      .then((res) => {
        if (cancelled) return;
        setNarration(res.narration);
        setNarrationLoading(false);
        setTimeout(() => {
          if (cancelled) return;
          setIsNarrating(true);
          setIsSpeaking(true);
          speak(res.narration, () => { setIsNarrating(false); setIsSpeaking(false); });
        }, 350);
      })
      .catch(() => {
        if (cancelled) return;
        const fb = `Before you stands "${painting.title}" by ${painting.artist}, created in ${painting.year}. ${painting.facts_text}`;
        setNarration(fb);
        setNarrationLoading(false);
        setTimeout(() => {
          if (cancelled) return;
          setIsNarrating(true);
          setIsSpeaking(true);
          speak(fb, () => { setIsNarrating(false); setIsSpeaking(false); });
        }, 350);
      });

    return () => {
      cancelled = true;
      stopSpeech();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [painting.id, accent.code]);

  const handleSend = useCallback(async (questionText?: string) => {
    const q = (questionText ?? input).trim();
    if (!q || loading) return;
    stopSpeech();
    setInput('');
    setLastQ(q);
    setLoading(true);
    setShowAnswer(true);
    setAnswer('');
    setPanelExpanded(true);
    try {
      const res = await askQuestion('painting', painting.id, q, accent.code);
      setAnswer(res.answer);
      setIsSpeaking(true);
      speak(res.answer, () => setIsSpeaking(false));
    } catch {
      setAnswer('I could not retrieve an answer. Please try again.');
    } finally {
      setLoading(false);
    }
  }, [input, loading, painting.id, accent.code, stopSpeech, speak]);

  const voice = useVoiceInput(
    useCallback((transcript: string) => {
      handleSend(transcript);
    }, [handleSend]),
    accent.code,
  );
  const isListening = voice.listening;

  const toggleNarration = () => {
    if (isSpeaking) { stopSpeech(); return; }
    if (!narration) return;
    setIsNarrating(true);
    setIsSpeaking(true);
    speak(narration, () => { setIsNarrating(false); setIsSpeaking(false); });
  };

  const toggleAnswerSpeech = () => {
    if (isSpeaking && !isNarrating) { stopSpeech(); return; }
    if (!answer) return;
    setIsSpeaking(true);
    speak(answer, () => setIsSpeaking(false));
  };

  const toggleMic = () => {
    voice.toggle();
  };

  useEffect(() => {
    if (!showLangPicker) return;
    const handler = (e: MouseEvent) => {
      if (langBtnRef.current && !langBtnRef.current.contains(e.target as Node)) {
        setShowLangPicker(false);
      }
    };
    const keyHandler = (e: KeyboardEvent) => { if (e.key === 'Escape') setShowLangPicker(false); };
    document.addEventListener('mousedown', handler);
    document.addEventListener('keydown', keyHandler);
    return () => { document.removeEventListener('mousedown', handler); document.removeEventListener('keydown', keyHandler); };
  }, [showLangPicker]);

  const positionClass = floorPanelVisible
    ? 'left-[220px] right-24'
    : 'left-1/2 -translate-x-1/2 w-full max-w-2xl';

  return (
    <div className={`absolute bottom-[72px] ${positionClass} px-4 z-30 flex flex-col gap-2 items-center pointer-events-none`}>

      {/* Answer Panel */}
      {showAnswer && panelExpanded && (
        <div className="pointer-events-auto w-full rounded-2xl p-4 flex flex-col gap-2.5 shadow-2xl"
          style={{ background: 'rgba(10,8,6,0.97)', border: '1px solid rgba(212,175,55,0.28)', backdropFilter: 'blur(24px)', boxShadow: '0 -8px 40px rgba(0,0,0,0.75)' }}>
          <div className="flex items-center justify-between border-b border-white/[0.07] pb-2">
            <div className="flex items-center gap-2">
              <Sparkles className="w-3.5 h-3.5 text-amber-400" />
              <span className="text-[11px] font-mono uppercase tracking-wider text-amber-300">Curator Insight</span>
            </div>
            <div className="flex items-center gap-1.5">
              {answer && (
                <button onClick={toggleAnswerSpeech} className="p-1 rounded-full text-stone-400 hover:text-amber-300 transition-colors" title={isSpeaking && !isNarrating ? 'Stop' : 'Listen'}>
                  {isSpeaking && !isNarrating ? <VolumeX className="w-3.5 h-3.5 text-amber-400" /> : <Volume2 className="w-3.5 h-3.5" />}
                </button>
              )}
              <button onClick={() => { setShowAnswer(false); stopSpeech(); }} className="p-1 rounded-full text-stone-400 hover:text-white transition-colors"><X className="w-3.5 h-3.5" /></button>
            </div>
          </div>
          {lastQ && <p className="text-[11px] text-stone-400 italic">"{lastQ}"</p>}
          {loading ? (
            <div className="flex items-center gap-2 py-1 text-xs text-amber-300/80">
              <Loader2 className="w-3.5 h-3.5 animate-spin text-amber-400" /><span>Consulting AI curator archives...</span>
            </div>
          ) : (
            <p className="text-xs text-stone-200 font-light leading-relaxed max-h-32 overflow-y-auto pr-1">{answer}</p>
          )}
        </div>
      )}

      {/* Suggestion Chips */}
      {!showAnswer && !isListening && (
        <div className="pointer-events-auto flex items-center justify-center gap-1.5 flex-wrap max-w-full">
          {suggestions.slice(0, 2).map((sugg, i) => (
            <button key={i} onClick={() => handleSend(sugg)}
              className="text-[11px] text-stone-300 hover:text-amber-200 px-3 py-1 rounded-full transition-all border border-white/10 hover:border-amber-500/40"
              style={{ background: 'rgba(16,12,8,0.88)', backdropFilter: 'blur(12px)' }}>
              ✦ {sugg}
            </button>
          ))}
        </div>
      )}

      {/* Voice error feedback */}
      {voice.message && !isListening && (
        <button
          onClick={voice.dismiss}
          className="pointer-events-auto px-3 py-1 rounded-full text-[11px] text-rose-300/90"
          style={{ background: 'rgba(127,29,29,0.28)', border: '1px solid rgba(244,63,94,0.3)' }}
        >
          {voice.message}
        </button>
      )}

      {/* Listening Indicator */}
      {isListening && (
        <div className="pointer-events-auto flex items-center gap-2 px-4 py-2 rounded-full text-xs text-red-300"
          style={{ background: 'rgba(239,68,68,0.12)', border: '1px solid rgba(239,68,68,0.3)' }}>
          <span className="w-2 h-2 rounded-full bg-red-500 animate-pulse" />
          Listening in {accent.name}... speak your question
        </div>
      )}

      {/* Main Control Row */}
      <div className="pointer-events-auto w-full flex items-center gap-2">

        {/* Language picker */}
        <div ref={langBtnRef} className="relative shrink-0">
          <button id="lang-picker-btn"
            onClick={() => setShowLangPicker((v) => !v)}
            className={`flex items-center gap-1.5 px-2.5 py-2 rounded-full text-xs font-medium transition-all border ${showLangPicker ? 'text-amber-100 border-amber-500/50' : 'text-amber-200 hover:text-amber-100 border-amber-500/30'}`}
            style={{ backdropFilter: 'blur(16px)', background: showLangPicker ? 'rgba(212,175,55,0.22)' : 'rgba(14,11,8,0.90)' }}
            title="Change language & accent"
          >
            <Globe className="w-3.5 h-3.5 text-amber-400" />
            <span className="text-base leading-none">{accent.flag}</span>
            <span className="hidden sm:inline font-serif max-w-[80px] truncate">{language.nativeName}</span>
          </button>
          {showLangPicker && (
            <LanguagePicker
              currentLanguage={language}
              currentAccent={accent}
              onSelect={(l, a) => { onLanguageChange?.(l, a); setShowLangPicker(false); }}
              onClose={() => setShowLangPicker(false)}
            />
          )}
        </div>

        {/* Narrate button */}
        <button onClick={toggleNarration} disabled={narrationLoading}
          className={`shrink-0 flex items-center gap-1.5 px-2.5 py-2 rounded-full text-xs font-medium transition-all border disabled:opacity-40 ${isNarrating ? 'text-amber-100 border-amber-500/50' : 'text-stone-300 hover:text-amber-200 border-white/10 hover:border-amber-500/30'}`}
          style={{ background: isNarrating ? 'rgba(212,175,55,0.18)' : 'rgba(14,11,8,0.90)', backdropFilter: 'blur(16px)' }}
          title={isNarrating ? 'Stop narration' : 'Hear artwork narration'}>
          {narrationLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin text-amber-400" /> : isNarrating ? <VolumeX className="w-3.5 h-3.5 text-amber-400" /> : <Volume2 className="w-3.5 h-3.5 text-amber-300" />}
          <span className="hidden sm:inline">{isNarrating ? 'Stop' : 'Narrate'}</span>
        </button>

        {/* Ask input form */}
        <form onSubmit={(e) => { e.preventDefault(); handleSend(); }}
          className="flex-1 flex items-center gap-2 px-3 py-1.5 rounded-full"
          style={{ background: 'rgba(14,11,8,0.92)', border: '1px solid rgba(212,175,55,0.32)', backdropFilter: 'blur(20px)', boxShadow: '0 4px 20px rgba(0,0,0,0.55)' }}>
          <Sparkles className="w-3.5 h-3.5 text-amber-400/80 ml-0.5 shrink-0" />
          <input
            type="text"
            value={isListening ? '🎙️ Listening... speak your question...' : input}
            onChange={(e) => setInput(e.target.value)}
            disabled={isListening}
            placeholder={`Ask about ${painting.title} or any other artwork...`}
            className="flex-1 bg-transparent text-xs text-stone-100 placeholder-stone-500 focus:outline-none py-1.5 font-light min-w-0 disabled:text-amber-300"
          />
          <button type="button" onClick={toggleMic}
            className={`p-1.5 rounded-full transition-all shrink-0 ${isListening ? 'bg-red-500/30 text-red-300 animate-pulse' : 'text-stone-400 hover:text-amber-300'}`}
            title={isListening ? 'Stop listening' : 'Ask by voice'}>
            {isListening ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
          </button>
          <button type="submit" disabled={!input.trim() || loading}
            className="p-1.5 rounded-full bg-amber-500/20 text-amber-300 hover:bg-amber-500/30 disabled:opacity-40 transition-all border border-amber-500/30 shrink-0" title="Send">
            {loading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
          </button>
        </form>

        {/* Collapse/expand answer */}
        {showAnswer && (
          <button onClick={() => setPanelExpanded((v) => !v)}
            className="shrink-0 p-2 rounded-full text-stone-400 hover:text-amber-300 transition-colors"
            style={{ background: 'rgba(14,11,8,0.90)', border: '1px solid rgba(255,255,255,0.08)', backdropFilter: 'blur(12px)' }}
            title={panelExpanded ? 'Collapse' : 'Expand answer'}>
            {panelExpanded ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronUp className="w-3.5 h-3.5" />}
          </button>
        )}
      </div>
    </div>
  );
};
