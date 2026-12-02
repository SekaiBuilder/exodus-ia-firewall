import threading

from exodus.classify.sensitivity import Sensitivity
from exodus.transform.local_pass import BLOCK_MARK, DecisionCache, minimize_text


class CountingRuntime:
    model = "fake-7b"

    def __init__(self, tier="HIGH", abstraction="[minimized]", raises=False):
        self.tier, self.abstraction, self.raises = tier, abstraction, raises
        self.calls = 0
        self._lock = threading.Lock()

    def available(self):
        return True

    def generate(self, system, prompt):
        with self._lock:
            self.calls += 1
        if self.raises:
            raise RuntimeError("down")
        return self.tier if "classif" in system.lower() else self.abstraction


def test_repeated_text_hits_cache_and_is_identical():
    rt, c = CountingRuntime(), DecisionCache(16)
    a = minimize_text("Ana vive en Calle Mayor 3", rt, cache=c)
    calls = rt.calls
    b = minimize_text("Ana vive en Calle Mayor 3", rt, cache=c)
    assert a == b == ("[minimized]", "abstracted:high")
    assert rt.calls == calls and c.hits == 1


def test_forwarded_cached_failures_not_cached():
    c = DecisionCache(16)
    pub = CountingRuntime(tier="PUBLIC")
    minimize_text("código genérico", pub, cache=c)
    minimize_text("código genérico", pub, cache=c)
    assert pub.calls == 1
    bad = CountingRuntime(raises=True)
    assert minimize_text("x", bad, cache=c) == (BLOCK_MARK, "blocked:inv4")
    minimize_text("x", bad, cache=c)
    assert bad.calls == 2  # retried, not cached


def test_key_depends_on_model_and_tier_and_stores_no_plaintext():
    c = DecisionCache(16)
    rt = CountingRuntime()
    k1 = c.key("secreto", rt, Sensitivity.MEDIUM)
    k2 = c.key("secreto", rt, Sensitivity.HIGH)
    rt2 = CountingRuntime(); rt2.model = "otro"
    assert len({k1, k2, c.key("secreto", rt2, Sensitivity.MEDIUM)}) == 3
    minimize_text("secreto de Ana", rt, cache=c)
    assert all("secreto" not in k for k in c._d)


def test_lru_bound_and_disable():
    c = DecisionCache(2)
    rt = CountingRuntime(tier="PUBLIC")
    for t in ("a", "b", "c"):
        minimize_text(t, rt, cache=c)
    assert len(c._d) == 2
    off = DecisionCache(0)
    minimize_text("a", rt, cache=off); minimize_text("a", rt, cache=off)
    assert len(off._d) == 0
