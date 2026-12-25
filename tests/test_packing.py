"""Round trips for log dictionaries, field types, and fallback paths."""
import json
from pathlib import Path
import random
import runpy
import unittest

OPS = runpy.run_path(str(Path(__file__).resolve().parents[1]/"task-orchestrator/scripts/local_ops.py"))
P = OPS["PACK"]


def sample(seed, eol, trailing):
    rng = random.Random(seed)
    rows = []
    for i in range(250):
        stamp = f"2025-01-02T03:{i//60:02}:{i%60:02}Z"
        tag = rng.choice(["queued","delivered","retry","canceled"])
        detail = rng.choice(["client inactive","data refresh","scheduled run","готово"])
        rows.append(f"{stamp} event queue=notifications worker={i%3} kind={tag} | {detail}")
    return eol.join(rows)+(eol if trailing else "")


class PackingTests(unittest.TestCase):
    def test_roundtrip_preserves_every_original_character_and_source_position(self):
        for seed in range(12):
            text = sample(seed, "\n" if seed%2 else "\r\n", seed%3==0)
            value = P["pack_log"](text)
            self.assertTrue(value)
            self.assertEqual(P["unpack_log"](value), text)
            rows = value.split("\n")[1:]
            self.assertEqual([int(x.split()[0]) for x in rows], list(range(1,251)))
            self.assertIn("1-based", P["LOG_GUIDE"])
            src = {"name":"delivery.log","text":text}
            self.assertEqual(OPS["compact"]("Report affected line numbers",src)["text"],value)
            self.assertIs(OPS["compact"]("Return the raw text",src),src)

    def test_no_lossy_fallback_on_corrupt_or_unique_messages(self):
        text = sample(70,"\n",True)
        unique = "\n".join(f"{line} job={i}" for i,line in enumerate(text.splitlines()))
        for s in ("", "word"*3000, text.replace("Z ", "Z\t", 1), text.replace("\n","\r\n",1),
                  text.replace("-02T", "-03T", 1), unique, text+"odd line", text.replace(" | ", " ", 1)):
            self.assertIsNone(P["pack_log"](s))
        packed = P["pack_log"](text)
        with self.assertRaises(ValueError):
            P["unpack_log"](packed.replace("\n2 ", "\n3 ", 1))

    def test_table_roundtrip_preserves_string_ids_booleans_and_numeric_types(self):
        cols = ["channel","owner","event_id","open","count"]
        matrix = [["stable", "Alice & Bob",f"{i:04d}", i%3==0, i] for i in range(200)]
        obj = [dict(zip(cols,row)) for row in matrix]
        packed = P["pack_table"](cols,matrix)
        self.assertEqual(json.dumps(P["unpack_table"](packed)), json.dumps(obj))
        src = dict(name="records.json",text=json.dumps(obj))
        self.assertEqual(OPS["compact"]("Which records need attention?",src)["text"],packed)
        self.assertIs(OPS["compact"]("Locate original offsets",src),src)
        for bad in ("",None,0,False,"x\ny","x\t","x\ty"," leading","x\u2028y"):
            self.assertIsNone(P["pack_table"](cols,[*matrix,[bad,*matrix[0][1:]]]))
