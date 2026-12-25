"""Policy regressions: unsafe fallbacks must fail before they reach any port."""
import copy
import json
import unittest
from pathlib import Path
from generate_taiwan_quality import (boundary_patch, source_cn_patch,
                                      target_context_patch, validate_target_contexts, validate_rules)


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
        with self.assertRaisesRegex(ValueError, 'change nothing'):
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

    CROSSING_CONSTANTS = dict(
        STCharacters='达 達|单 單|码 碼', STPhrases='看表 看錶|码表 碼錶|表 表',
        TWVariants='', HKVariants='', TSCharacters='達 达|單 单|碼 码|錶 表')

    def crossing(self, heads, tails, phrases=(), **options):
        group = dict(note='test', phrases=list(phrases),
                     crossings=[dict(heads=heads, tails=tails, **options)])
        return boundary_patch(dict(source_cn_boundaries=[group]), self.CROSSING_CONSTANTS, {})

    def test_crossing_words_share_one_character(self):
        self.assertEqual(self.crossing(['看表', '码表'], ['表演', '表达']),
                         {'看表演': '看表演', '看表达': '看表達', '看表達': '看表達',
                          '码表演': '碼表演', '码表达': '碼表達'})

    def test_crossing_exception_is_kept_although_it_changes_nothing_alone(self):
        patch = self.crossing(['看表'], ['表达'], [['看表达到', '看錶達到']])
        self.assertEqual(patch, {'看表达到': '看錶達到', '看表达': '看表達', '看表達': '看表達'})

    def test_crossing_exception_starts_after_the_first_word(self):
        patch = self.crossing(['看表', '码表'], ['表达'], **{'except': ['达到']})
        self.assertEqual({key: patch[key] for key in ('看表达', '看表达到', '码表达到')},
                         {'看表达': '看表達', '看表达到': '看錶達到', '码表达到': '碼錶達到'})

    def test_crossing_exception_must_extend_a_tail(self):
        for word in ('达', '到达'):
            with self.subTest(word=word):
                rules = copy.deepcopy(self.rules)
                rules['source_cn_boundaries'].append(dict(note='test', phrases=[], crossings=[
                    {'heads': ['看表'], 'tails': ['表达'], 'except': [word]}]))
                with self.assertRaisesRegex(ValueError, 'extend a tail'):
                    validate_rules(rules)

    def test_crossing_skips_combinations_that_are_already_right(self):
        patch = self.crossing(['看表'], ['表演'], [['看表演', '看表演']])
        self.assertEqual(patch, {'看表演': '看表演'})

    def test_crossing_words_without_a_conflict_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'do not conflict'):
            self.crossing(['单表'], ['表演'])

    def test_crossing_words_are_validated(self):
        for heads, tails in ((['看表'], ['演出']), (['表'], ['表演']), (['看表'], ['表'])):
            with self.subTest(heads=heads, tails=tails):
                rules = copy.deepcopy(self.rules)
                rules['source_cn_boundaries'].append(
                    dict(note='test', phrases=[], crossings=[dict(heads=heads, tails=tails)]))
                with self.assertRaisesRegex(ValueError, 'share one character'):
                    validate_rules(rules)

    CONTEXT_RULES = {'界面': '介面', '內存': '記憶體', '通信': '通訊', '信息': '資訊',
                     '人類': '人類', '類的': '類別的', '麪': '麵'}

    def context(self, *groups, rules=None):
        rules = rules or self.CONTEXT_RULES
        spelling = {key: value for key, value in rules.items() if len(key) == 1}
        return target_context_patch([dict(note='test', **group) for group in groups],
                                    rules, spelling, 'tw2', {})

    def test_target_boundary_stops_a_match_across_two_words(self):
        self.assertEqual(self.context(dict(phrases=['世界|面臨'])), {'世界面臨': '世界面臨'})

    def test_target_boundary_converts_each_word(self):
        self.assertEqual(self.context(dict(phrases=['體內|內存'])), {})
        self.assertEqual(self.context(dict(phrases=['國內|存', '的內存|在']),
                                      rules={**self.CONTEXT_RULES, '內存在': '內存在'}),
                         {'國內存': '國內存', '的內存在': '的記憶體在'})

    def test_target_boundary_does_not_cut_the_next_word(self):
        # 溝通|信 alone would leave 溝通信息 half converted.
        self.assertEqual(self.context(dict(phrases=['溝通|信'])),
                         {'溝通信': '溝通信', '溝通信息': '溝通資訊'})

    def test_target_context_keeps_only_entries_it_needs(self):
        self.assertEqual(self.context(dict(phrases=['世界|面臨', '全世界|面臨'])),
                         {'世界面臨': '世界面臨'})
        self.assertEqual(self.context(dict(phrases=['世界|和平'])), {})

    def test_target_context_can_replace_the_default_of_a_word(self):
        # 移動 now stays 移動. The phrases follow the new default, not the upstream rule.
        rules = {'移動': '行動', '動圖': '動畫', '移動端': '行動裝置端'}
        self.assertEqual(self.context(dict(keep=['移動', '移動到'], phrases=['移動|端口'],
                                           pairs=[['移動設備', '行動裝置']]), rules=rules),
                         {'移動': '移動', '移動端口': '移動端口', '移動設備': '行動裝置'})

    WHITELIST_RULES = {'項目': '專案', '文件夾': '資料夾', '文件名': '檔名', '文件名稱': '檔案名稱',
                       '文件旅遊': '文件旅遊', '創建': '建立', '格式化': '排版'}

    def test_whitelist_keeps_the_bare_word(self):
        self.assertEqual(self.context(dict(word='項目', to='專案', before=['創建'], after=['名稱']),
                                      rules=self.WHITELIST_RULES),
                         {'項目': '項目', '創建項目': '建立專案', '項目名稱': '專案名稱'})

    def test_whitelist_does_not_cut_a_longer_word(self):
        # 臨時文件 alone would turn 臨時文件夾 into 臨時檔案夾.
        self.assertEqual(self.context(dict(word='文件', to='檔案', before=['臨時'], after=['格式']),
                                      rules=self.WHITELIST_RULES),
                         {'臨時文件': '臨時檔案', '臨時文件夾': '臨時資料夾', '臨時文件名': '臨時檔名',
                          '臨時文件名稱': '臨時檔案名稱', '文件格式': '檔案格式',
                          '文件格式化': '檔案排版'})

    def test_whitelist_protects_every_longer_rule_after_the_word(self):
        self.assertEqual(self.context(dict(word='登錄', to='登入', after=['日誌']),
                                      rules={'日誌': '記錄', '日誌文件': '記錄檔'}),
                         {'登錄日誌': '登入記錄', '登錄日誌文件': '登入記錄檔'})

    def test_whitelist_uses_the_reviewed_words_of_its_group(self):
        self.assertEqual(self.context(dict(word='項目', to='專案', before=['創建'],
                                           pairs=[['項目文件', '專案檔案']]),
                                      rules={'創建': '建立'}),
                         {'創建項目': '建立專案', '項目文件': '專案檔案', '創建項目文件': '建立專案檔案'})

    def test_whitelist_cannot_split_a_whole_rule(self):
        with self.assertRaisesRegex(ValueError, 'splits a whole rule'):
            self.context(dict(word='文件', to='檔案', before=['鏡像']), rules={'鏡像文件': '映像檔'})

    def test_whitelist_neighbours_are_validated(self):
        for group in (dict(word='項目', to='專案', before=['子']), dict(word='項目', to='專案'),
                      dict(word='項目', before=['開源'])):
            with self.subTest(group=group), self.assertRaises(ValueError):
                validate_target_contexts([dict(note='test', **group)])

    def test_locales_can_choose_different_targets(self):
        groups = [dict(note='test', locales=[locale], pairs=[['來源文件', target]])
                  for locale, target in (('tw2', '來源文件'), ('twp', '來源檔案'))]
        validate_target_contexts(groups)
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            validate_target_contexts(groups + groups[:1])

    def test_target_context_protects_the_regional_spelling(self):
        rules = {'類的': '類別的', '麪': '麵'}
        self.assertEqual(self.context(dict(heads=['人類', '麪類'], tails=['的']), rules=rules),
                         {'人類的': '人類的', '麪類的': '麵類的', '麵類的': '麵類的'})

    def test_target_context_respects_its_locales(self):
        self.assertEqual(self.context(dict(phrases=['世界|面臨'], locales=['twp'])), {})

    def test_unstable_target_context_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'not stable'):
            self.context(dict(pairs=[['用戶接口', '用戶界面']]))

    def test_boundary_cannot_split_a_whole_rule(self):
        with self.assertRaisesRegex(ValueError, 'splits a whole rule'):
            self.context(dict(phrases=['界|面']))

    def test_target_contexts_are_validated(self):
        for group, message in ((dict(note=' ', keep=['人類']), 'needs a note'),
                               (dict(note='test', phrases=['世界面臨']), 'needs a word boundary'),
                               (dict(note='test', keep=['類']), 'longer phrase'),
                               (dict(note='test', keep=['人類'], pairs=[['人類', '人']]), 'Duplicate'),
                               (dict(note='test', keep=['人類'], locales=['cn']), 'Unknown target locale')):
            with self.subTest(group=group):
                rules = copy.deepcopy(self.rules)
                rules['target_contexts'].append(group)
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
