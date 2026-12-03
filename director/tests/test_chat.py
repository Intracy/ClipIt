from clipit.config import ChatCfg
from clipit.highlights import prompts
from clipit.models import Signal
from clipit.signals.chat import ChatMeter


def feed(m: ChatMeter, t: float, msgs: list[str]) -> list[Signal]:
    m.bucket.t = t
    for i, text in enumerate(msgs):
        m.add(text, user=f"u{i}")
    return m.flush(t + 5)


def test_classify_emotes_words_and_patterns():
    m = ChatMeter(ChatCfg())
    assert m.classify("KEKW KEKW")[0] == {"laugh"}
    assert m.classify("hahaha xD")[0] == {"laugh"}
    assert m.classify("WOW was ein Sprung")[0] == {"hype"}
    assert m.classify("monkaS")[0] == {"tension"}
    assert m.classify("das war 💀")[0] == {"laugh"}
    assert m.classify("", emote_names=["PogChamp"])[0] == {"hype"}
    assert m.classify("guten abend zusammen")[0] == set()
    assert m.classify("kekw")[0] == {"laugh"}  # Kleinschreibung zählt auch


def test_spike_after_calm_chat():
    m = ChatMeter(ChatCfg(delay_s=10))
    for i in range(12):  # eine Minute ruhiger Chat: 2 Nachrichten pro 5 s
        sigs = feed(m, 1000 + i * 5, ["hallo", "na wie gehts"])
        assert not any(s.kind == "chat_spike" for s in sigs)
    sigs = feed(m, 1060, ["KEKW"] * 10 + ["hahaha", "LUL LUL", "was ist da passiert"])
    kinds = {s.kind for s in sigs}
    assert {"chat_rate", "chat_laugh", "chat_spike"} <= kinds
    spike = next(s for s in sigs if s.kind == "chat_spike")
    assert spike.t == 1050 and "lacht" in spike.note and "KEKW" in spike.note
    # Sperrzeit: direkt danach kein zweiter Auslöser
    assert not any(s.kind == "chat_spike" for s in feed(m, 1065, ["KEKW"] * 14))


def test_reaction_wave_without_big_rate_jump():
    m = ChatMeter(ChatCfg())
    for i in range(12):
        feed(m, 1000 + i * 5, ["text"] * 6)
    sigs = feed(m, 1060, ["PogChamp"] * 5 + ["WOW", "OMG", "Pog", "text"])
    assert any(s.kind == "chat_spike" for s in sigs)
    assert any(s.kind == "chat_hype" for s in sigs)


def test_signal_lines_condense_chat_rate():
    sigs = [Signal(t=1021 + i * 4, kind="chat_rate", value=30 + i) for i in range(6)]
    sigs.append(Signal(t=1045, kind="chat_spike", value=3.2, note="13 Nachrichten · lacht 11 · KEKW×10"))
    text = prompts.signal_lines(sigs, 1000)
    assert text.count("Chat ") == 1 and "CHAT-AUSBRUCH" in text
