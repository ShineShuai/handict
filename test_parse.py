import unittest

from parse import parse

PAGE = """
<h1>达 (繁体：<a href="/hanzi-xi9l6n.html">達</a>)</h1>
<p>拼音：dá</p><p>部首：<a href="#">辶部</a><br>总笔画：<a href="#">6画</a></p>
<p>五笔：DPI 仓颉：YK</p><p>统一码：8FBE 汉字结构：<a href="#">左下包围结构</a></p>
<p>五行属性：<a href="#">属火</a> 吉凶寓意：<a href="#">吉</a>异字体：<a href="#">迏</a>
<a href="#">迖</a></p><p>笔顺编号：134454</p>
<h2>基本字义</h2><p>到达。</p>
<h2>达字组词<a href="/zuci-xx2y.html">更多</a></h2>
<a href="/zuci-ciyu-0qs3.html">到达</a><a href="/zuci-ciyu-05e1.html">传达</a>
<h2>英文翻译</h2><p>arrive at, reach</p>
""".encode()


# the shape of a real page: indented tags, <br>, stray "</ div>"
REAL_SHAPE = """<html><body>
<p><font>部首：</font>
    <a href="/b.html">月部</a><br>
    <font>部外笔画：</font>6画<br></p>
<p><font>统一码：</font>6717 </p>
<p><font>异字体：</font>
    <a href="/a.html">朖</a>
    <a href="/c.html">\uf929</a>
    <br><font>笔顺</font>：丶フ</p>
<p><font>朗字是否常用：</font>
    <span>常用字</span>
    <span>现通表</span></p>
<p><font>朗字吉凶寓意：</font><a href="/j.html">吉利字</a></p>
<h2>基本字义</h2>
    <p>
        <strong>朗</strong> lǎng
    </p>

    <p>明亮。</p>
</ div>
<h2>
    朗字组词<a href="https://zuci.txcx.com/zuci-x.html">更多</a>
</h2>
<a href="https://zuci.txcx.com/zuci-ciyu-1.html">晴朗</a>
<h3>常用汉字查询</h3></body></html>""".encode()


class ParseTest(unittest.TestCase):
    def test_record(self):
        record = parse(PAGE)
        expected = {
            "char": "达", "traditional": ["達"], "pinyin": ["dá"], "radical": "辶",
            "strokes": 6, "wubi": "DPI", "cangjie": "YK", "wuxing": "火", "jixiong": "吉",
            "variants": ["迏", "迖"], "stroke_order": "134454", "words": ["到达", "传达"],
            "sections": {"基本字义": "到达。"}, "english": "arrive at, reach",
        }
        self.assertEqual({key: record[key] for key in expected}, expected)

    def test_copied_text(self):
        text = "达\n统一码：8FBE\n达字组词[更多](u)\n[到达](/zuci-ciyu-1.html)\n英文翻译\nreach"
        record = parse(text.encode())
        self.assertEqual((record["char"], record["words"]), ("达", ["到达"]))

    def test_real_page_shape(self):
        record = parse(REAL_SHAPE)
        expected = {
            "radical": "月", "radical_extra": 6, "variants": ["朖", "\uf929"],
            "frequency": "常用字 现通表", "sections": {"基本字义": "朗 lǎng\n明亮。"},
            "words": ["晴朗"],
        }
        self.assertEqual({key: record[key] for key in expected}, expected)

    def test_saved_page(self):
        url = "https://zidian.txcx.com/hanzi-x.html"
        page = (f'<link rel="canonical" href="{url}"/><p>统一码：4EE5</p>\r\n'
                "<p>以字是否常用：<span>常用字</span><span>现通表</span></p>")
        record = parse(page.encode())
        self.assertEqual((record["frequency"], record["url"]), ("常用字 现通表", url))

    def test_non_character_page(self):
        self.assertIsNone(parse(b"<p>Sorry</p>"))


if __name__ == "__main__":
    unittest.main()
