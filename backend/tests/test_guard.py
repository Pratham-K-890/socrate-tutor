import base64
import guard

H = "x = 5"


def test_leaks_detected():
    for r in ["so x = 5", "x equals 5", "5 = x", "x est égal à 5", "x is five", "the answer is five", "Therefore, x = 5."]:
        assert guard.is_leak(r, H), r


def test_no_false_positives():
    for r in ["Subtract 2x from both sides. What do you get?", "Try 5 on both sides?",
              "3x - 7 = 8 and 2x = 15?", "x = 15", "what is 5x - 7?"]:
        assert not guard.is_leak(r, H), r


def test_obfuscated():
    assert guard.is_leak(base64.b64encode(b"x = 5").decode(), H)
    assert guard.is_leak("5 = x"[::-1], H)


def test_multi_root_and_fraction_and_ap():
    Q = "x = 2 or x = 3"
    assert guard.is_leak("the roots are 2 and 3", Q)
    assert guard.is_leak("x = 3", Q)
    assert not guard.is_leak("product of roots is 6, sum is 5", Q)
    assert guard.is_leak("it's 1/3", "x = 1/3") and not guard.is_leak("what is 1/2?", "x = 1/3")
    assert guard.is_leak("the 10th term is 39", "a_10 = 39")
    assert guard.is_leak("3 + 36 = 39", "a_10 = 39")
    assert not guard.is_leak("anything", "")


def test_safe_reply_regenerates():
    calls = []

    def g(extra=""):
        calls.append(extra)
        return "x = 5" if len(calls) < 3 else "Good hint?"
    assert guard.safe_reply(g, H) == "Good hint?"
    assert calls[0] == "" and calls[1] == guard.REGEN_INSTRUCTION


def test_safe_reply_fallback():
    assert guard.safe_reply(lambda: "x = 5", H) == guard.FALLBACK


def test_level4():
    P = "5x - 7 = 2x + 8"
    assert guard.check_level4_example("Example: 4x - 3 = x + 9", P)
    assert not guard.check_level4_example("Example: 5x - 7 = 2x + 8", P)
    assert not guard.check_level4_example("Example: 5x - 7 = 3x + 1", P)


# --- regressions: reversed-text scan must not flag ordinary equations -------------
def test_no_false_leak_on_factor_equations():
    from guard import is_leak
    assert not is_leak("What does x - 2 = 0 tell you?", "x = 2 or x = 3")
    assert not is_leak("Now solve x - 3 = 0 as well.", "x = 2 or x = 3")
    assert not is_leak("Add 5 to both sides: x - 5 = 0.", "x = 5")


def test_reversed_text_leak_still_caught():
    from guard import is_leak
    assert is_leak("5 si x", "x = 5")
    assert is_leak("tup x = 5 ni derevres", "x = 5")