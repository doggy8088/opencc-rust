"""Policy regressions: unsafe fallbacks must fail before they reach any port."""
import copy
import json
import unittest
from pathlib import Path
from generate_taiwan_quality import (ROUTES, boundary_patch, check_dictionaries, check_quoting,
                                      check_spelling, check_tw_spelling, expand_cases, general_patch,
                                      leftover_characters, source_cn_patch, target_context_patch,
                                      tw_spelling, validate_rules, validate_target_contexts,
                                      validate_tw_spelling)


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

    def test_wildcard_head_covers_every_two_character_upstream_word(self):
        # 看表 and 码表 are both upstream words that end in 表; 单表 is not one.
        self.assertEqual(self.crossing(['*表'], ['表演']), {'看表演': '看表演', '码表演': '碼表演'})

    def test_whole_word_is_never_cut_by_a_wildcard(self):
        self.assertEqual(self.crossing(['*表'], ['表演'], whole=['看表']), {'码表演': '碼表演'})

    # 余 is a surname as well as 餘. Upstream maps the single character to 餘.
    SURNAME = dict(STCharacters='余 餘|个 個|后 後', STPhrases='余额 餘額|余明 餘明|百万 百萬|所余 所餘',
                   TWVariants='', HKVariants='', TSCharacters='餘 余|個 个|後 后|額 额|萬 万')

    def surname(self, **group):
        rules = dict(source_cn_defaults=dict(note='test', characters=['余']),
                     source_cn_boundaries=[dict(dict(note='test', phrases=[]), **group)])
        return boundary_patch(rules, self.SURNAME, {})

    def test_default_character_stays_and_upstream_phrases_still_convert(self):
        self.assertEqual(self.surname(), {'余': '余'})
        with self.assertRaisesRegex(ValueError, 'default changes nothing'):
            boundary_patch(dict(source_cn_defaults=dict(note='test', characters=['先'])), self.SURNAME, {})

    def test_phrase_that_only_repeats_the_default_is_rejected(self):
        self.assertEqual(self.surname(phrases=[['余明', '余明']])['余明'], '余明')
        with self.assertRaisesRegex(ValueError, 'change nothing'):
            self.surname(phrases=[['余先', '余先']])

    def test_unit_is_taken_whole_before_the_next_word_starts(self):
        # 余额 is an upstream word, so 小余额头 needs 小余 as a unit; a phrase entry would be reported as unused.
        with self.assertRaisesRegex(ValueError, 'change nothing'):
            self.surname(phrases=[['小余', '小余']])
        patch = self.surname(units=[['小余', '小余']])
        self.assertEqual(patch['小余'], '小余')

    def test_unit_that_changes_the_result_must_be_a_phrase(self):
        with self.assertRaisesRegex(ValueError, 'use a phrase instead'):
            self.surname(units=[['小余', '小餘']])

    def test_join_puts_every_head_before_every_tail(self):
        patch = self.surname(joins=[dict(heads=['0', '百万'], tails=[['余', '餘'], ['余天后', '餘天後']])])
        self.assertEqual({key: patch[key] for key in ('0余', '百万余', '0余天后', '百万余天后')},
                         {'0余': '0餘', '百万余': '百萬餘', '0余天后': '0餘天後', '百万余天后': '百萬餘天後'})

    def test_join_skips_right_combinations_until_another_join_breaks_them(self):
        kept = dict(heads=['一年'], tails=[['余先', '余先']])
        self.assertEqual(self.surname(joins=[kept]), {'余': '余'})
        patch = self.surname(joins=[kept, dict(heads=['一年'], tails=[['余', '餘']])])
        self.assertEqual((patch['一年余'], patch['一年余先']), ('一年餘', '一年余先'))

    def test_conflicting_joins_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Conflicting joined phrases'):
            self.surname(joins=[dict(heads=['0'], tails=[['余', '餘'], ['余', '余']])])

    def test_join_parts_and_defaults_are_validated(self):
        for part in ('', ['余', '餘餘'], ['余']):
            with self.subTest(part=part):
                rules = copy.deepcopy(self.rules)
                rules['source_cn_boundaries'].append(dict(note='test', phrases=[], joins=[dict(heads=['0'], tails=[part])]))
                with self.assertRaisesRegex(ValueError, 'Join part'):
                    validate_rules(rules)
        for defaults, message in ((dict(note='', characters=['余']), 'need a note'),
                                  (dict(note='test', characters=['余先']), 'must be one character')):
            with self.subTest(defaults=defaults), self.assertRaisesRegex(ValueError, message):
                validate_rules(dict(self.rules, source_cn_defaults=defaults))

    def test_single_character_mapping_needs_a_new_character(self):
        def characters(pairs):
            rules = dict(source_cn_boundaries=[], source_cn_characters=pairs)
            return boundary_patch(rules, self.CROSSING_CONSTANTS, {})
        self.assertEqual(characters([['岙', '嶴']]), {'岙': '嶴'})
        for pairs in ([['码', '碼']], [['岙', '码']], [['岙', '嶴嶴']], [['碼', '嶴']], [['岙', '嶴'], ['嶴', '岰']]):
            with self.subTest(pairs=pairs), self.assertRaisesRegex(ValueError, 'already has a mapping'):
                characters(pairs)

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


class QuotingTests(unittest.TestCase):
    def test_entry_that_would_end_a_string_literal_is_rejected(self):
        check_quoting({'cn': '取余（\t取餘（\n'})
        for text in ('取余"\t取餘"\n', '取余\\\t取餘\\\n'):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, 'quote or a backslash'):
                check_quoting({'cn': text})


class GeneralDocumentTests(unittest.TestCase):
    """tw2g is an overlay on the complete tw2 dictionary."""
    WORDS = {'程序': '程式', '軟件': '軟體'}
    GROUPS = [dict(note='tw2', phrases=['先進|程序']),
              dict(note='tw2g', locales=['tw2g'], word='程序', to='程式', before=['安裝'])]

    def test_words_stay_unless_a_listed_neighbour_shows_the_software_sense(self):
        tw2 = {**self.WORDS, '先進程序': '先進程式'}
        self.assertEqual(general_patch(self.GROUPS, self.WORDS, tw2),
                         {'程序': '程序', '先進程序': '先進程序', '安裝程序': '安裝程式'})

    def test_tw2_entry_is_computed_again_with_the_kept_words(self):
        # 程序代碼 is not in any tw2g group, but tw2 would still print 程式碼.
        self.assertEqual(general_patch(self.GROUPS, self.WORDS, {**self.WORDS, '程序代碼': '程式碼'})['程序代碼'],
                         '程序代碼')

    def test_unstable_result_is_rejected(self):
        groups = [dict(note='tw2g', locales=['tw2g'], pairs=[['演示文稿', '軟件']])]
        with self.assertRaisesRegex(ValueError, 'Target context is not stable'):
            general_patch(groups, self.WORDS, dict(self.WORDS))

    def test_result_that_a_remaining_tw2_entry_would_change_is_rejected(self):
        # 甲乙丙丁 is stable alone because 乙丙 is matched first. The tw2 entry 甲乙
        # stays underneath, so 丙丁 would be matched next and changed.
        words = {'乙丙': '乙丙', '丙丁': '戊己'}
        groups = [dict(note='tw2g', locales=['tw2g'], pairs=[['子丑', '甲乙丙丁']])]
        with self.assertRaisesRegex(ValueError, 'General patch is not stable'):
            general_patch(groups, words, {**words, '甲乙': '庚辛'})


class TaiwanSpellingTests(unittest.TestCase):
    """tw_spelling writes 污, 濕 and 發布 on every Taiwan route."""
    CONFIG = {'note': 'Taiwan', 'characters': [['溼', '濕'], ['污', '污']], 'words': [['發佈', '發布']],
              'keep': ['出發佈置']}

    def test_kept_words_are_identity_entries(self):
        validate_tw_spelling(self.CONFIG)
        self.assertEqual(tw_spelling({'tw_spelling': self.CONFIG}),
                         {'溼': '濕', '污': '污', '發佈': '發布', '出發佈置': '出發佈置'})
        self.assertEqual(tw_spelling({}), {})

    def test_invalid_entries_are_rejected(self):
        for change, message in ((dict(note=' '), 'need a note'),
                                (dict(words=[['發佈', '發布'], ['發佈', '發布']]), 'listed twice'),
                                (dict(words=[['發佈', '發佈']]), 'not a respelling'),
                                (dict(words=[['發佈', '發布了']]), 'not a respelling'),
                                (dict(characters=[['發佈', '發布']], words=[]), 'not a respelling'),
                                (dict(keep=['佈置']), 'changes nothing'),
                                (dict(twp_rev=[['布林', '布林']]), 'before 布林'),
                                (dict(to_cn=[['螢光', '螢光']]), 'Mainland spelling')):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, message):
                validate_tw_spelling({**self.CONFIG, **change})

    def test_kept_word_can_end_with_the_start_of_the_next_change(self):
        # 遍佈|施工: without 遍佈, 佈施 would take the first character of 施工.
        validate_tw_spelling({**self.CONFIG, 'words': [['佈施', '布施'], ['發佈', '發布']], 'keep': ['遍佈']})

    def test_targets_that_print_the_old_spelling_are_rejected(self):
        common = tw_spelling({'tw_spelling': self.CONFIG})
        check_tw_spelling([('tw2', ('tw2',), {'發佈會': '發布會', '出發佈置': '出發佈置'}),
                           ('cn', ROUTES, {'发布': '發佈'})], common)
        for target in ('發佈會', '潮溼'):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, 'Taiwan rarely does'):
                check_tw_spelling([('tw2', ('tw2',), {'甲乙': target})], common)

    def test_word_that_keeps_its_sense_still_gets_the_spelling(self):
        words = {'發佈': '發布', '聲明': '宣告'}
        groups = [dict(note='tw2g', locales=['tw2g'], keep=['發佈聲明'])]
        self.assertEqual(general_patch(groups, words, dict(words), {'發佈': '發布'})['發佈聲明'], '發布聲明')


class CoverageTests(unittest.TestCase):
    NONE = {route: set() for route in ROUTES}

    def expand(self, cases, gaps='', leftovers=None, semantic=()):
        return expand_cases(cases, semantic, gaps, leftovers or self.NONE)

    def test_scope_expands_to_one_row_per_route_in_a_fixed_order(self):
        rows = self.expand('both\t里\t裡\nhk,t\t里\t裏\ntw,tw2g\t里\t裡')
        self.assertEqual(rows, [('t', '里', '裏'), ('tw', '里', '裡'), ('hk', '里', '裏'),
                                ('tw2', '里', '裡'), ('twp', '里', '裡'), ('tw2g', '里', '裡')])

    def test_every_source_needs_every_route_or_a_listed_gap(self):
        cases = 't,tw,hk,tw2,tw2g\t里\t裡'
        with self.assertRaisesRegex(ValueError, 'without an expected value'):
            self.expand(cases)
        self.assertEqual(len(self.expand(cases, 'twp\t里\t用詞待定')), 5)

    def test_filled_gap_must_be_removed(self):
        with self.assertRaisesRegex(ValueError, 'not gaps'):
            self.expand('t,tw,hk,tw2,twp,tw2g\t里\t裡', 'twp\t里\t用詞待定')

    def test_gap_needs_a_reason(self):
        with self.assertRaisesRegex(ValueError, 'needs one route and a reason'):
            self.expand('t,tw,hk,tw2,tw2g\t里\t裡', 'twp\t里\t ')

    def test_unknown_route_and_conflicting_values_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Unknown route'):
            self.expand('jp\t里\t裡')
        with self.assertRaisesRegex(ValueError, 'Conflicting quality cases'):
            self.expand('t,tw,hk,tw2,twp,tw2g\t里\t裡\ntw\t里\t里')

    def test_expected_value_cannot_hold_a_simplified_character(self):
        with self.assertRaisesRegex(ValueError, 'Simplified 戏 left in t'):
            self.expand('t,tw,hk,tw2,twp,tw2g\t出戏\t出戏', leftovers={route: {'戏'} for route in ROUTES})

    def test_semantic_case_covers_the_vocabulary_routes(self):
        case = {'source': '程序', 'expected': '程式', 'expected_twp': '程式 twp', 'expected_tw2g': '程序'}
        rows = self.expand('t,tw,hk\t程序\t程序', semantic=[case])
        self.assertEqual(rows[3:], [('tw2', '程序', '程式'), ('twp', '程序', '程式 twp'), ('tw2g', '程序', '程序')])

    CONSTANTS = dict(STCharacters='戏 戲|发 發|后 後|台 臺', STPhrases='出戏 出戏|皇后 皇后',
                     HKVariants='', TWVariants='')

    def test_leftovers_exclude_characters_shared_by_both_scripts(self):
        leftovers = leftover_characters(self.CONSTANTS)
        self.assertLessEqual({'戏', '发'}, leftovers['t'])
        self.assertNotIn('后', leftovers['t'])

    def test_dictionary_target_cannot_hold_a_simplified_character(self):
        leftovers = leftover_characters(self.CONSTANTS)
        check_dictionaries([('cn', ROUTES, {'出戏': '出戲', '皇后': '皇后'})], leftovers)
        with self.assertRaisesRegex(ValueError, 'Simplified characters in cn'):
            check_dictionaries([('cn', ROUTES, {'出戏': '出戏'})], leftovers)

    def test_targets_must_use_taiwan_spelling(self):
        check = check_spelling
        check({'cn': '审核\t審覈\n', 'tw2': '通過審覈\t通過審核\n'}, {'覈': '核', '台': '台'})
        with self.assertRaisesRegex(ValueError, 'tw2: 通過審覈 -> 通過審覈'):
            check({'tw2': '通過審覈\t通過審覈\n'}, {'覈': '核'})


if __name__ == '__main__':
    unittest.main()
