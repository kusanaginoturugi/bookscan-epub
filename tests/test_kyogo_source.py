import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
from bookscan.kyogo.source import Edit, apply, history, load, is_noted, misprints


class Manuscript(unittest.TestCase):
    def read(self, text, encoding="utf-8"):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.txt"
            raw = text.encode(encoding)
            path.write_bytes(raw)
            source = load(path)
        self.assertEqual(source.encoding, encoding)
        self.assertEqual(source.text, text)
        self.assertEqual(source.raw, raw)
        self.assertEqual(apply(source, []), raw)
        return source

    def test_encodings_and_metadata(self):
        for encoding, newline in [("cp932", "\r\n"), ("utf-8", "\n")]:
            with self.subTest(encoding=encoding):
                text = newline.join(["表題", "-----", "凡例", "-----", "　鳥 が飛ぶ。",
                                     "底本：架空本", "発行年"])
                source = self.read(text, encoding)
                self.assertEqual(source.plain, "鳥が飛ぶ。")
                edits = [Edit(2, 3, "飛", "跳"), Edit(0, 1, "鳥", "虫")]
                self.assertEqual(apply(source, edits),
                                 text.replace("鳥 が飛", "虫 が跳").encode(encoding))
                self.assertEqual(history(source, edits), "鳥が飛ぶ。　→　虫が飛ぶ。　【鳥】\n"
                                 "鳥が飛ぶ。　→　鳥が跳ぶ。　【飛】\n")

    def test_markup(self):
        source = self.read("｜あの子《あのこ》と山川《やまかわ》の空［＃「空」に傍点］。")
        self.assertEqual(source.plain, "あの子と山川の空。")
        self.assertEqual("".join(source.text[a:b] for a, b in source.spans), source.plain)
        for i in (0, 1, 2, 4, 5, 7):
            with self.assertRaises(ValueError):
                apply(source, [Edit(i, i + 1, source.plain[i], "")])
        for i in (1, 5):
            with self.assertRaises(ValueError):
                apply(source, [Edit(i, i, "", "小")])

    def test_gaiji(self):
        notes = ["※［＃第3水準1-14-1］", "※［＃第4水準2-1-1］",
                 "※［＃U+20BB7］", "※［＃読めない字］"]
        source = self.read("".join(notes), "cp932")
        self.assertEqual(source.plain, "俱𠂉𠮷〓")
        self.assertEqual([source.text[a:b] for a, b in source.spans], notes)
        self.assertEqual(apply(source, [Edit(3, 4, "〓", "字")]),
                         ("".join(notes[:3]) + "字").encode("cp932"))

    def test_errors(self):
        source = self.read("朝の空", "cp932")
        with self.assertRaises(ValueError):
            apply(source, [Edit(0, 2, "朝の", "青"), Edit(1, 2, "の", "")])
        with self.assertRaises(ValueError):
            apply(source, [Edit(0, 1, "夜", "昼")])
        with self.assertRaises(ValueError):
            apply(source, [Edit(0, 1, "朝", "𠮷")])

    def test_gaiji_error_names_the_code(self):
        source = self.read("立派な躯", "cp932")
        with self.assertRaisesRegex(ValueError, "軀 第3水準1-92-42"):
            apply(source, [Edit(3, 4, "躯", "軀")])

    def test_insert_delete(self):
        source = self.read("赤い花")
        self.assertEqual(apply(source, [Edit(0, 1, "赤", ""), Edit(2, 2, "", "小")]),
                         "い小花".encode())

    def test_history_context(self):
        long_line = self.read("あ" * 11 + "犬" + "い" * 11)
        context = "あ" * 10 + "犬" + "い" * 10
        self.assertEqual(history(long_line, [Edit(11, 12, "犬", "猫")]),
                         f"{context}　→　{context.replace('犬', '猫')}　【犬】\n")
        source = self.read("前行\r\n「鳴呼《ああ》」と声が漏れた。\r\n次行")
        self.assertEqual(history(source, [Edit(3, 4, "鳴", "嗚")]),
                         "「鳴呼」と声が漏れた。　→　「嗚呼」と声が漏れた。　【鳴】\n")
        source = self.read("子が来た。")
        self.assertEqual(history(source, [Edit(1, 1, "", "供")]),
                         "子が来た。　→　子供が来た。　【なし→供】\n")
        self.assertEqual(history(source, [Edit(5, 5, "", "終")]),
                         "子が来た。　→　子が来た。終　【なし→終】\n")

    def test_ruby_replacement(self):
        source = self.read("｜山川《やまかわ》と青空《あおぞら》")
        self.assertEqual(apply(source, [Edit(0, 2, "山川", "山河"), Edit(3, 4, "青", "蒼")]),
                         "｜山河《やまかわ》と蒼空《あおぞら》".encode())
        for after in ("山", "山かわ", "やま"):
            with self.assertRaisesRegex(ValueError, "親字"):
                apply(source, [Edit(0, 2, "山川", after)])

    def test_note_targets(self):
        source = self.read("空［＃改ページ］海［＃ここから２字下げ］風［＃ここで字下げ終わり］雲［＃「雲」に傍点］")
        edits = [Edit(i, i + 1, char, "雨") for i, char in enumerate("空海風")]
        self.assertEqual(apply(source, edits), source.text.translate(str.maketrans("空海風", "雨雨雨")).encode())
        with self.assertRaisesRegex(ValueError, "引用対象"):
            apply(source, [Edit(3, 4, "雲", "雪")])

    def test_all_errors(self):
        source = self.read("朝の空\r\n夜の月\r\n星の光", "cp932")
        edits = [Edit(1, 2, "が", "は"), Edit(4, 5, "の", "𠮷"), Edit(6, 7, "星", "①")]
        for function in (apply, history):
            with self.assertRaises(ValueError) as error:
                function(source, edits)
            rows = str(error.exception).splitlines()
            self.assertEqual(len(rows), 3)
            self.assertIn("1行目　朝〔の〕空　が→は　修正前", rows[0])
            self.assertIn("2行目　夜〔の〕月　の→𠮷", rows[1])
            self.assertIn("3行目　〔星〕の光　星→①", rows[2])

    def test_cp932_extensions(self):
        source = self.read("晴天", "cp932")
        for char in ("①", "髙", "﨑"):
            with self.assertRaisesRegex(ValueError, "外字注記が要る"):
                apply(source, [Edit(0, 1, "晴", char)])

    def test_inserted_closing_mark_joins_the_character_before(self):
        for text, after in (("胸にみちた　彼女は", "胸にみちた。彼女は"), ("胸にみちた彼女は", "胸にみちた。彼女は"),
                            ("胸にみちた\r\n　彼女は", "胸にみちた。\r\n　彼女は")):
            self.assertEqual(apply(self.read(text), [Edit(5, 5, "", "。")]), after.encode())
        self.assertEqual(apply(self.read("朝\n　夜"), [Edit(1, 1, "", "昼")]), "朝\n　昼夜".encode())

    def test_noted_misprints(self):
        source = self.read("彼女のすべて［＃「すべて」は底本では「すべで」］を足音がして［＃「足音がして」は底本では「足音がて」］、")
        notes = misprints(source)
        self.assertEqual(notes, [(3, 6, "すべで"), (7, 12, "足音がて")])
        self.assertTrue(is_noted(source, notes, 5, 6, "で"))
        self.assertTrue(is_noted(source, notes, 10, 11, ""))
        self.assertFalse(is_noted(source, notes, 5, 6, "と"))
        self.assertFalse(is_noted(source, notes, 6, 7, "お"))

    def test_replacement_with_note(self):
        source = self.read("絞附の羽織", "cp932")
        after = "紋附［＃「紋附」は底本では「絞附」］"
        self.assertEqual(apply(source, [Edit(0, 2, "絞附", after)]),
                         (after + "の羽織").encode("cp932"))
