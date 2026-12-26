"""usage: python3 tools/corpus/test_evaluate.py"""
import unittest
from evaluate import agreement, changed_spans, in_test_half, sentences, software_forms, word_verdict


class EvaluateTests(unittest.TestCase):
    def test_changed_span_counts_only_words_the_writer_used(self):
        self.assertEqual(list(changed_spans('審批程序', '審批程式', '審批程序')), [(3, 4)])
        self.assertEqual(list(changed_spans('核准規格', '核准規格', '核准規格')), [])
        # the round trip itself already lost the original character: not a word-level rewrite
        self.assertEqual(list(changed_spans('核準規格', '核准規格', '核准規格')), [])

    def test_taiwan_spelling_variants_are_not_rewrites(self):
        self.assertEqual(list(changed_spans('臺灣社區', '台灣社區', '臺灣社區')), [])

    def test_agreement_follows_the_human_translation(self):
        self.assertEqual(agreement('請設定鬧鐘', '請設置鬧鐘', '請設定鬧鐘'), (1, 0))
        self.assertEqual(agreement('鼓勵並支持他們', '鼓勵並支持他們', '鼓勵並支援他們'), (0, 1))
        self.assertEqual(agreement('完全不同的句子', '鼓勵並支持他們', '鼓勵並支援他們'), (0, 0))

    def test_word_verdict(self):
        self.assertEqual(word_verdict('建立物件', '對象', ['物件']), 0)
        self.assertEqual(word_verdict('安置對象', '對象', ['物件']), 1)
        self.assertEqual(word_verdict('目標', '對象', ['物件']), 2)

    def test_the_verdict_uses_the_form_that_was_printed(self):
        self.assertEqual(software_forms('組態檔', '配置', '組態|設定'), ['組態'])
        self.assertEqual(software_forms('人員配置', '配置', '組態|設定'), [])
        self.assertEqual(word_verdict('設定檔', '配置', ['組態']), 2)
        self.assertEqual(word_verdict('設定檔', '配置', ['設定']), 0)

    def test_sentences_drop_private_use_characters(self):
        self.assertEqual(list(sentences('這是一個完整句子。短句。含造字\ue000的句子不要用。')), ['這是一個完整句子。'])

    def test_split_is_stable(self):
        self.assertEqual([in_test_half('a.txt', n) for n in range(4)], [in_test_half('a.txt', n) for n in range(4)])


if __name__ == '__main__':
    unittest.main()
