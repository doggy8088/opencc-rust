"""usage: python3 tools/corpus/test_scan_boundaries.py"""
import unittest
from scan_boundaries import by_first_character, cut_words, matches


class ScanTests(unittest.TestCase):
    def test_longest_match_from_the_left(self):
        index = by_first_character({'算法': '演算法', '預算': '預算', '預算法': '預算法'})
        self.assertEqual(list(matches('依預算法與算法', index)), [(1, '預算法'), (5, '算法')])

    def test_a_match_inside_a_word_is_reported_with_its_neighbours(self):
        self.assertEqual(cut_words(['依', '预算法', '规定'], 2, 4), '预算法')
        self.assertEqual(cut_words(['世界', '面包'], 1, 3), '世界|面包')

    def test_whole_words_are_not_reported(self):
        self.assertIsNone(cut_words(['依', '预算', '法'], 1, 3))
        self.assertIsNone(cut_words(['应用', '程序'], 0, 4))


if __name__ == '__main__':
    unittest.main()
