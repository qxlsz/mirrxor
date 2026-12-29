"""Generated sounds only. Run from the project root:

    python3 -m unittest discover -s experiments/voice_acoustic -t .
"""
import ast
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest

from experiments.voice_acoustic import acoustic, contract, verify, waves

HERE = Path(__file__).resolve().parent
TASKS = tuple(contract.TASKS)


def summarize(x, task):
    return contract.export(acoustic.describe(x, task), task, allowed=contract.TASKS)


def syllables(level=1.0, offset=0.0):
    part = waves.voice(130, 0.32, waves.VOWEL_I)[0]
    return [level * v + offset for v in waves.fit(waves.sequence([(part, 0.16)] * 124))]


class Extraction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.speech = syllables()
        cls.payload = summarize(cls.speech, "speech")

    def test_fresh_processes_give_the_same_bytes(self):
        code = ("import sys; from experiments.voice_acoustic import acoustic, contract, waves;"
                "x = waves.breaths([12] * 20)[0];"
                "sys.stdout.buffer.write(contract.export(acoustic.describe(x, 'quiet_breathing'), 'quiet_breathing'))")
        out = {subprocess.run([sys.executable, "-c", code], cwd=HERE.parents[1], check=True, capture_output=True,
                              env={**os.environ, "PYTHONHASHSEED": seed}).stdout for seed in ("1", "2")}
        self.assertEqual(out, {summarize(waves.breaths([12] * 20)[0], "quiet_breathing")})
        self.assertEqual(json.loads(out.pop())["descriptors"]["slow_cycles_per_min"], 12)

    def test_descriptors_are_single_numbers(self):
        for name, value in acoustic.measure(self.speech).items():
            self.assertIn(type(value), (int, float, type(None)), name)

    def test_recording_level_does_not_matter(self):
        self.assertEqual(summarize(syllables(level=0.5), "speech"), self.payload)

    def test_constant_offset_is_not_voice(self):
        # An offset in the silent gaps once correlated perfectly and read as 727 Hz.
        self.assertEqual(summarize(syllables(offset=0.05), "speech"), self.payload)
        self.assertEqual(json.loads(self.payload)["descriptors"]["pitch_median_hz"], 130)

    def test_unusable_sound_gives_nulls_and_a_reason(self):
        loud = [max(-1.0, min(1.0, v)) for v in waves.noise(60, 1.0)]
        cases = (("silence", [0.0] * 480000), ("clipped", loud), ("window_length", waves.noise(2)))
        for reason, x in cases:
            for task in TASKS:
                payload = contract.check(summarize(x, task), allowed=contract.TASKS)
                self.assertEqual(payload["reasons"], [reason])
                self.assertEqual(set(payload["descriptors"].values()), {None})
        steady = contract.check(summarize(waves.noise(60), "speech"), allowed=contract.TASKS)
        self.assertEqual(steady["reasons"], ["no_voicing", "no_slow_cycle", "no_fast_cycle"])
        self.assertIsNone(steady["descriptors"]["pitch_median_hz"])

    def test_voice_in_a_breathing_window_rejects_the_window(self):
        payload = contract.check(summarize(self.speech, "quiet_breathing"))
        self.assertEqual(payload["reasons"], ["voice_present"])
        self.assertEqual(set(payload["descriptors"].values()), {None})


class Contract(unittest.TestCase):
    def refuse(self, data, code, allowed=contract.CLEARED):
        with self.assertRaises(contract.ContractError) as caught:
            contract.check(data, allowed=allowed)
        error = caught.exception
        self.assertEqual(error.args, (code,))
        # A chained parser error would carry the refused document with it.
        self.assertIsNone(error.__context__)
        self.assertIsNone(error.__cause__)

    def test_attacks_are_refused_without_repeating_them(self):
        contract.check(verify.reference("quiet_breathing"))
        self.refuse(verify.reference("speech"), "task_not_allowed")
        self.refuse(verify.reference("sustained_vowel"), "task_not_allowed")
        contract.check(verify.reference("speech"), allowed=contract.TASKS)
        for name, data in verify.attacks().items():
            with self.subTest(name):
                self.refuse(data, "not_in_grammar")
                self.refuse(data, "not_in_grammar", allowed=contract.TASKS)

    def test_only_bytes_are_accepted(self):
        good = verify.reference()
        for data in (good.decode(), json.loads(good), bytearray(good), memoryview(good), None):
            self.refuse(data, "not_bytes")

    def test_parsing_first_would_hide_a_message(self):
        attacks = verify.attacks()
        hidden = {name for name, data in attacks.items() if verify.parsed_allowlist(data)}
        self.assertIn("repeated key", hidden)
        self.assertIn("digits hiding ASCII", hidden)
        digits = str(json.loads(attacks["digits hiding ASCII"])["descriptors"]["pitch_median_hz"]).split(".")[1]
        self.assertEqual("".join(chr(int(digits[i:i + 3])) for i in range(0, 12, 3)), "help")

    def test_payloads_have_no_place_for_text(self):
        # Take away the fixed names. Only nulls, digits and punctuation may remain.
        fixed = {"schema", contract.SCHEMA, "source", "synthetic", "task", "window_s", "descriptors", "reasons",
                 *TASKS, *contract.REJECTED, *contract.PARTIAL, *contract.BREATH, *contract.VOICE}
        for task in TASKS:
            left = re.sub('"([^"]*)"', lambda m: "" if m.group(1) in fixed else m.group(0),
                          verify.reference(task).decode())
            self.assertRegex(left.replace("null", ""), r"^[0-9.,:{}\[\]]*$")

    def test_grammar_is_exactly_the_grid(self):
        fields = contract.TASKS["speech"]
        base = {name: contract._tokens(*spec)[1] for name, spec in fields.items()}
        base["unvoiced_fraction"] = "0.00"
        base["voiced_fraction"] = "0.00"

        def accepted(name, token):
            return verify.accepted(contract._render("speech", {**base, name: token}, "[]").encode(),
                                   allowed=contract.TASKS)

        for name, (low, high, step, decimals) in fields.items():
            tokens = contract._tokens(low, high, step, decimals)
            self.assertEqual(len(set(tokens)), len(tokens))
            for token in tokens:
                self.assertRegex(token, r"^\d+(\.\d+)?$")
                if (name, token) != ("pause_count", "0"):       # needs a null pause length
                    self.assertTrue(accepted(name, token), (name, token))
            beyond = "%.*f" % (decimals, high + step)
            between = tokens[1] + ("1" if decimals else ".5")
            for token in (beyond, between, "-" + tokens[1], " " + tokens[1], '"%s"' % tokens[1]):
                self.assertFalse(accepted(name, token), (name, token))

    def test_capacity_is_far_below_speech(self):
        for task in TASKS:
            self.assertLess(contract.capacity_bits(task), 128)
        # Speech carries about 39 bits per second (Coupé et al. 2019). A minute of breathing summary holds less.
        self.assertLess(contract.capacity_bits("quiet_breathing"), 39)

    def test_every_descriptor_is_exported_or_withheld(self):
        names = set(acoustic.measure(waves.voice(130, 2)[0]))
        exported = {*contract.BREATH, *contract.VOICE}
        self.assertEqual(names, exported | set(contract.WITHHELD))
        self.assertFalse(exported & set(contract.WITHHELD))
        self.assertFalse(set(contract.TASKS["quiet_breathing"]) & set(contract.VOICE))

    def test_nulls_and_reasons_must_agree(self):
        good = verify.reference().decode()
        for old, new in (('"reasons":[]', '"reasons":["no_voicing"]'), ('"reasons":[]', '"reasons":["silence"]'),
                         ('"pitch_median_hz":130', '"pitch_median_hz":null'), ('"pause_count":9', '"pause_count":0')):
            self.refuse(good.replace(old, new).encode(), "nulls_do_not_match_reasons", allowed=contract.TASKS)
        breath = verify.reference("quiet_breathing").decode()
        for old, new in (('"reasons":[]', '"reasons":["no_slow_cycle"]'), ('"reasons":[]', '"reasons":["silence"]'),
                         ('"slow_cycles_per_min":12.0', '"slow_cycles_per_min":null'), ('"pause_count":9', '"pause_count":0')):
            self.refuse(breath.replace(old, new).encode(), "nulls_do_not_match_reasons")

    def test_values_outside_the_range_become_null(self):
        for value in (1000.0, float("nan"), float("inf")):
            payload = contract.check(contract.export((dict(unvoiced_fraction=0.5, pause_count=0,
                                                           slow_cycles_per_min=value, slow_regularity=0.9), ()),
                                                     "quiet_breathing"))
            self.assertIsNone(payload["descriptors"]["slow_cycles_per_min"])
            self.assertEqual(payload["reasons"], ["out_of_range"])

    def test_recomputing_exposes_a_changed_number(self):
        # Numbers on the grid can still carry a message on purpose. Whoever holds the sound can tell.
        x = waves.breaths([12] * 20)[0]
        payload = summarize(x, "quiet_breathing")
        changed = payload.replace(b'"slow_cycles_per_min":12.0', b'"slow_cycles_per_min":12.5')
        contract.check(changed)
        self.assertNotEqual(changed, payload)
        self.assertEqual(summarize(x, "quiet_breathing"), payload)


class Gates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = verify.run()

    def close(self, got, want, path="results"):
        if isinstance(want, dict):
            self.assertEqual(set(got), set(want), path)
            for key in want:
                self.close(got[key], want[key], path + "." + key)
        elif isinstance(want, list):
            self.assertEqual(len(got), len(want), path)
            for index, pair in enumerate(zip(got, want)):
                self.close(*pair, "%s[%d]" % (path, index))
        elif isinstance(want, float):
            self.assertAlmostEqual(got, want, places=2, msg=path)
        else:
            self.assertEqual(got, want, path)

    def test_results_match_the_committed_file(self):
        self.close(json.loads(json.dumps(self.result)), json.loads(verify.RESULTS.read_text(encoding="utf-8")))

    def test_a_descriptor_that_failed_is_withheld(self):
        failed = {name for name, row in self.result["accuracy"].items() if row["failed"]}
        self.assertTrue(failed)
        self.assertLessEqual(failed, set(contract.WITHHELD))

    def test_nothing_with_text_was_accepted(self):
        self.assertEqual(self.result["fuzz"], dict(total=20000, accepted=0))
        self.assertEqual(self.result["attacks"]["accepted_by_contract"], 0)
        self.assertGreater(self.result["attacks"]["accepted_by_parsed_allowlist"], 0)

    def test_syllable_order_does_not_change_the_payload(self):
        order = self.result["order"]
        self.assertEqual(order["shuffles_identical"], order["shuffles"])


class Isolation(unittest.TestCase):
    ALLOWED = {"__init__.py": set(), "waves.py": {"math", "operator", "random"},
               "acoustic.py": {"itertools", "math", "operator"}, "contract.py": {"itertools", "json", "math", "re"},
               "verify.py": {"concurrent.futures", "json", "math", "os", "pathlib", "random", "sys"},
               "test_voice_acoustic.py": {"ast", "json", "os", "pathlib", "re", "subprocess", "sys", "unittest"},
               "test_contract_audit.py": {"itertools", "json", "math", "random", "re", "subprocess", "sys", "time",
                                          "traceback", "unicodedata", "unittest"}}

    def test_standard_library_only_and_no_file_or_network_access(self):
        self.assertEqual({p.name for p in HERE.glob("*.py")}, set(self.ALLOWED))
        for name, allowed in self.ALLOWED.items():
            tree, found = ast.parse((HERE / name).read_text(encoding="utf-8")), set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    found |= {alias.name for alias in node.names}
                elif isinstance(node, ast.ImportFrom) and not node.level and node.module != "experiments.voice_acoustic":
                    found.add(node.module)
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, {"open", "eval", "exec", "__import__", "input"}, name)
            self.assertLessEqual(found, allowed, name)


if __name__ == "__main__":
    unittest.main()
