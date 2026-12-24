"""Policy regressions: unsafe fallbacks must fail before they reach any port."""
import copy
import json
import unittest
from pathlib import Path
from generate_taiwan_quality import boundary_patch, source_cn_patch, validate_rules


class PolicyValidationTests(unittest.TestCase):
    def setUp(self):
        self.rules = json.loads((Path(__file__).resolve().parents[1] / 'quality/taiwan-rules.json').read_text())

    def test_reviewed_policy_is_valid(self):
        validate_rules(self.rules)

    def test_guarded_fallback_is_rejected_in_both_rule_sections(self):
        for section in ('words', 'phrases'):
            with self.subTest(section=section):
                rules = copy.deepcopy(self.rules)
                rules[section].append(['質量', '品質'])
                with self.assertRaisesRegex(ValueError, 'Guarded word'):
                    validate_rules(rules)

    def test_single_character_expansion_is_rejected(self):
        for section in ('words', 'phrases'):
            with self.subTest(section=section):
                rules = copy.deepcopy(self.rules)
                rules[section].append(['雲', '雲端'])
                with self.assertRaisesRegex(ValueError, 'single-character'):
                    validate_rules(rules)

    def test_conflicting_whitelists_are_rejected(self):
        self.rules['phrases'].append(['影片質量', '影片重量'])
        with self.assertRaisesRegex(ValueError, 'Conflicting targets'):
            validate_rules(self.rules)

    def test_source_phrase_needs_context_around_the_character(self):
        for pair in (['干', '幹'], ['餅乾', '餅乾']):
            with self.subTest(pair=pair):
                rules = copy.deepcopy(self.rules)
                rules['source_cn']['phrases'].append(pair)
                with self.assertRaisesRegex(ValueError, 'explicit context'):
                    validate_rules(rules)

    def test_source_phrase_must_keep_length(self):
        self.rules['source_cn']['phrases'].append(['干拌面', '乾拌麵條'])
        with self.assertRaisesRegex(ValueError, 'character by character'):
            validate_rules(self.rules)

    def test_additional_source_group_is_valid(self):
        self.assertTrue(self.rules.get('source_cn_groups'))
        validate_rules(self.rules)

    def test_additional_source_phrase_needs_its_own_character(self):
        rules = copy.deepcopy(self.rules)
        rules['source_cn_groups'][0]['phrases'].append(['血壓', '血壓'])
        with self.assertRaisesRegex(ValueError, 'explicit context'):
            validate_rules(rules)

    def test_previous_word_guard_preserves_the_next_word(self):
        group = dict(char='了', guard_prefixes=[], guard_tails=[], phrases=[],
                     protect_previous_ending='明')
        constants = dict(STCharacters='', TWVariants='',
                         STPhrases='明了 明瞭|发明 發明|本杰明 本傑明|了解 瞭解')
        self.assertEqual(source_cn_patch(group, constants), {'發明': '發明', '本傑明': '本傑明'})
        group['protect_previous_ending'] = '白'
        with self.assertRaisesRegex(ValueError, 'boundary collision'):
            source_cn_patch(group, constants)

    BOUNDARY_CONSTANTS = dict(
        STCharacters='只 隻|个 個|发 發|头 頭|托 託|尔 爾',
        STPhrases='是只 是隻|头发 頭髮|托尔 托爾|一 一',
        TWVariants='', HKVariants='', TSCharacters='隻 只|個 个|發 发|髮 发|頭 头|託 托|爾 尔')

    def boundary(self, phrases, unstable=()):
        rules = dict(source_cn_boundaries=[dict(note='test', phrases=phrases)],
                     source_cn_unstable_targets=list(unstable))
        return boundary_patch(rules, self.BOUNDARY_CONSTANTS, {})

    def test_boundary_phrase_overrides_a_shorter_upstream_key(self):
        patch = self.boundary([['是只有', '是只有']])
        self.assertEqual(patch['是只有'], '是只有')

    def test_traditional_targets_survive_a_second_conversion(self):
        # 托爾 would become 託爾 on the next pass; 頭髮 is already stable.
        self.assertEqual(self.boundary([]), {'托爾': '托爾'})
        self.assertEqual(self.boundary([], ['托爾']), {})

    def test_replaced_upstream_target_is_not_protected(self):
        # Upstream says 托爾; the reviewed phrase replaces it with 託爾.
        self.assertEqual(self.boundary([['托尔', '託爾']]), {'托尔': '託爾'})

    def test_boundary_phrase_that_changes_nothing_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'changes nothing'):
            self.boundary([['头发', '頭髮']])

    def test_unstable_boundary_phrase_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'not stable'):
            self.boundary([['一个', '一头']])

    def test_boundary_phrases_are_validated(self):
        for phrases, message in ((['只', '只'], 'needs context'),
                                 (['是只有', '是只'], 'character by character'),
                                 (['是只', '是只'], 'Duplicate boundary phrase')):
            with self.subTest(phrases=phrases):
                rules = copy.deepcopy(self.rules)
                rules['source_cn_boundaries'].append(dict(note='test', phrases=[phrases]))
                with self.assertRaisesRegex(ValueError, message):
                    validate_rules(rules)

    def test_source_guard_prefix_cannot_contain_the_character(self):
        self.rules['source_cn']['guard_prefixes'].append('干')
        with self.assertRaisesRegex(ValueError, 'Guard prefix'):
            validate_rules(self.rules)

    def test_bare_word_cannot_be_disguised_as_whitelist(self):
        self.rules['guarded'][0]['allow'].append(['質量', '品質'])
        with self.assertRaisesRegex(ValueError, 'longer context'):
            validate_rules(self.rules)


if __name__ == '__main__':
    unittest.main()
