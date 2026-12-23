"""✂ Slice on texts, effects and renders: the pieces together look exactly like the whole one did.
The page part is skipped when neither Edge nor Chrome is installed. Set SFS_SMOKE_OUT to a folder to keep pictures."""
import copy
import os
import sys
import unittest
from pathlib import Path

import numpy as np
import clips
import test_lab_browser as base
from test_transitions_browser import frame

sys.path.insert(0, str(base.fixture.APP / "scripts"))
import cut  # noqa: E402
import effects  # noqa: E402
import graphics  # noqa: E402
import lab  # noqa: E402

TITLE = {"type": "hook", "lines": [{"text": "THREE", "word": 0}, {"text": "HOURS", "word": 5}], "until": 7}


def cut_at(x, at, first):
    one, two = copy.deepcopy(x), copy.deepcopy(x)
    for p in (one, two):
        p["part"] = [first, x["until"]]
    one["until"] = at - 1
    if "lines" in two:
        for l in two["lines"]:
            l["word"] = max(l["word"], at)
    else:
        two["word"] = at
    return [one, two]


class Pieces(unittest.TestCase):
    def setUp(self):
        self.words, self.edit = cut.load(base.fixture.add_broll_project("pieces"))
        self.edit.update(preciseCuts=False, captions=False)
        self.segs = cut.build_segments(self.words, self.edit)

    def test_text(self):
        def on(gs):
            ev = graphics.build_events(self.words, {**self.edit, "graphics": gs}, self.segs)
            return ev, [sorted((i["text"], i["x"], i["y"]) for i in ev if i["a"] <= t < i["b"]) for t in np.arange(0, 6, .02)]
        whole, pieces = on([TITLE]), on(cut_at(TITLE, 3, 0))
        self.assertEqual(whole[1], pieces[1])
        self.assertEqual([i.get("still", False) for i in pieces[0]], [False, True, False])      # only the line already up skips its entrance
        moved = cut_at(TITLE, 3, 0)[1]
        moved["lines"][0]["word"], moved["until"] = 9, 12          # taken elsewhere: a title of its own again
        self.assertFalse(any(i.get("still") for i in on([moved])[0]))

    def test_effect(self):
        fx = {"fx": "film_grain", "word": 0, "until": 7, "amount": .8, "seed": 4}
        fx["fx"] = next(k for k, v in effects.KIND.items() if v != "pulse")
        spans = lambda es: effects.spans(self.words, {**self.edit, "effects": es}, self.segs)
        (w,), (a, b) = spans([fx]), spans(cut_at(fx, 4, 0))
        self.assertEqual((a[0], a[1], b[1]), (w[0], b[0], w[1]))
        img = np.random.default_rng(1).integers(0, 255, (160, 90, 3), np.uint8)
        for n in range(int(w[0] * 30) + 1, int(w[1] * 30), 9):
            self.assertTrue(np.array_equal(effects.apply(img.copy(), n / 30, n, 30, [w]), effects.apply(img.copy(), n / 30, n, 30, [a, b])), n)


class Page(base.Phone.__base__):
    PORT = int(os.environ.get("SFS_TEST_PORT", 8786))

    def test_button_menu_and_render(self):
        import json
        js = self.b.js
        clip = {"id": None, "v": 2, "clip": lab.save(clips.clip(), clips.PIC)["id"], "title": "Card", "at": 7.0, "secs": 3, "skip": 0, "box": {"x": .5, "y": .5, "scale": 1}, "volume": 1, "enabled": True}
        js(f"""edit.preciseCuts = false; edit.captions = false; edit.graphics = [{json.dumps(TITLE)}]; edit.visuals = [{json.dumps(clip)}]; await loadFx();
            edit.effects = [{{ fx: FX.groups.flatMap(g => g.items).find(i => i.id === 'duotone').id, word: 8, until: 12, amount: .8 }}]; changed(); await flushSave(); setStep(3); await until(() => P.visuals.length); 0""")
        whole, *_ = self.render("preview")
        keep = [int(n) for n in js("[P.visuals[0].f0 + 5, P.visuals[0].f1 - 20, P.visuals[0].f1 - 6]")] + [60, 120, 135]
        was = {n: frame(whole, n) for n in keep}
        js("setView('live'); const put = outTime(P.words[11].start) + .05; seekOut(put); await until(() => Math.abs(headT - put) < .1); document.activeElement?.blur(); 0")
        js("$('#sliceBtn').click(); 0")
        self.assertEqual(js("[...document.querySelectorAll('#sliceMenu button')].length"), 4)     # the clip, the render, the effect, everything
        if base.KEEP:
            self.b.picture(Path(base.KEEP) / "slice-menu.png")
        js("document.querySelector('#sliceMenu [data-s=all]').click(); await flushSave(); 0")
        e = self.saved()
        one, two = e["visuals"]
        self.assertEqual((one["at"], one["skip"], two["skip"]), (7.0, 0, one["secs"]))
        self.assertAlmostEqual(one["secs"] + two["secs"], 3, delta=.002)
        self.assertAlmostEqual(two["at"], 7 + one["secs"], delta=.002)
        self.assertEqual([[x["word"], x["until"]] for x in e["effects"]], [[8, 10], [11, 12]])
        self.assertNotEqual(e["visuals"][0]["id"], e["visuals"][1]["id"])
        self.assertEqual(len(e["splits"]), 1)
        js("undo(); await flushSave(); 0")
        self.assertEqual([len(self.saved()[k]) for k in ("visuals", "effects", "splits")], [1, 1, 0])
        js("redo(); await flushSave(); 0")
        # with a title selected, the button cuts that and nothing else
        js("const t3 = outTime(P.words[3].start) + .02; seekOut(t3); await until(() => Math.abs(headT - t3) < .1); picked = new Set(['t0']); showPicked(); $('#sliceBtn').click(); await flushSave(); 0")
        e = self.saved()
        self.assertEqual(([g["until"] for g in e["graphics"]], [l["word"] for l in e["graphics"][1]["lines"]], len(e["splits"]), e["graphics"][1]["sound"]), ([2, 7], [3, 5], 1, "none"))
        self.assertIsNone(js("$('#sliceMenu')"))
        # nothing but the clip there: it's cut right away
        js("const t4 = outTime(P.words[17].start) + .2; seekOut(t4); await until(() => Math.abs(headT - t4) < .1); $('#sliceBtn').click(); await flushSave(); 0")
        self.assertEqual(len(self.saved()["splits"]), 2)
        if base.KEEP:
            self.b.picture(Path(base.KEEP) / "sliced.png")
        sliced, *_ = self.render("preview")
        for n, pic in was.items():
            self.assertLess(np.abs(frame(sliced, n) - pic).mean(), 3, f"frame {n}")
        js("setView('live'); picked = new Set(['b1']); deletePicked(); await flushSave(); 0")       # drop the second half
        self.assertEqual(len(self.saved()["visuals"]), 1)
        self.assertEqual(js("ERR"), [])


if __name__ == "__main__":
    unittest.main()
