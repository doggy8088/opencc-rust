#!/usr/bin/env python3
"""Generate identical Taiwan quality patches for every standalone implementation."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def validate_rules(rules):
    """Reject unsafe fallbacks and conflicting entries before emitting any files."""
    guarded = {group['source'] for group in rules['guarded']}
    singles = {'賬': '帳', '羣': '群'}
    seen = {}
    for key, value in rules['words']:
        if key in guarded:
            raise ValueError(f'Guarded word cannot have a global replacement: {key}')
        if len(key) == 1 and singles.get(key) != value:
            raise ValueError(f'Unreviewed single-character replacement: {key}')
    for group in rules['guarded']:
        for key, value in group['allow']:
            if group['source'] not in key or len(key) <= len(group['source']):
                raise ValueError(f'Whitelist needs an explicit longer context: {key}')
    pairs = list(rules['words']) + list(rules['phrases'])
    pairs += [(key, key) for key in rules['protected']]
    pairs += [pair for group in rules['guarded'] for pair in group['allow']]
    for key, value in pairs:
        if key in guarded and key != value:
            raise ValueError(f'Guarded word cannot have a global replacement: {key}')
        if len(key) == 1 and singles.get(key) != value:
            raise ValueError(f'Unreviewed single-character replacement: {key}')
        if key in seen and seen[key] != value:
            raise ValueError(f'Conflicting targets for {key}: {seen[key]} / {value}')
        seen[key] = value
    validate_source_cn(rules['source_cn'])
    for group in rules.get('source_cn_groups', []):
        validate_source_cn(group)
    # 余 is a surname as well as 餘. STCharacters picks 餘; these characters stay as they are instead.
    defaults = rules.get('source_cn_defaults', {'note': 'none', 'characters': []})
    if not defaults['note'].strip():
        raise ValueError('Source defaults need a note')
    if any(len(char) != 1 for char in defaults['characters']):
        raise ValueError(f"Source default must be one character: {defaults['characters']}")
    validate_boundaries(rules.get('source_cn_boundaries', []))
    validate_target_contexts(rules.get('target_contexts', []))
    validate_tw_spelling(rules.get('tw_spelling'))


def validate_tw_spelling(config):
    """Each entry needs one target, and each kept word must stop a change.

    A kept word either holds a word that would change (出發佈置) or ends with the
    start of one, so that the next word is not cut (龍巖|茶葉, 遍佈|施工).
    """
    if config is None:
        return
    if not config['note'].strip():
        raise ValueError('Taiwan spellings need a note')
    pairs = config['characters'] + config['words'] + [[word, word] for word in config['keep']]
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError('Taiwan spelling is listed twice')
    wrong = [key for key, value in config['characters'] if len(key) != 1 or len(value) != 1]
    wrong += [key for key, value in config['words'] if len(key) < 2 or key == value or len(key) != len(value)]
    if wrong:
        raise ValueError(f'Taiwan spelling is not a respelling: {wrong}')
    changing = dict(config['characters'] + config['words'])
    starts = {key[:size] for key in changing for size in range(1, len(key))}
    idle = [word for word in config['keep'] if replace(word, changing) == word
            and not any(word[at:] in starts for at in range(1, len(word)))]
    if idle:
        raise ValueError(f'Kept Taiwan spelling changes nothing: {idle}')
    # 宣布|林口 must not become 宣布爾口 on the way back from twp.
    if any(key.find('布林') < 1 or value not in (key, key.replace('布林', '布爾'))
           for key, value in config.get('twp_rev', [])):
        raise ValueError(f"Reverse entry needs a word before 布林: {config['twp_rev']}")
    if any(len(key) != len(value) or key == value for key, value in config.get('to_cn', [])):
        raise ValueError(f"Mainland spelling is not a respelling: {config['to_cn']}")


def tw_spelling(rules):
    """The spellings Taiwan uses most where TWVariants or the t standard picks another one."""
    config = rules.get('tw_spelling')
    if config is None:
        return {}
    return dict(config['characters'] + config['words'] + [[word, word] for word in config['keep']])


# Marks a whitelist entry: the group's word becomes its "to", the neighbour converts as usual.
SENSE = object()


def target_context_entries(group):
    """Yield (words, target) for one group; target None means: convert word by word."""
    for phrase in group.get('phrases', []):
        yield phrase.split('|'), None
    for head in group.get('heads', []):
        for tail in group['tails']:
            yield [head, tail], None
    for word in group.get('keep', []):
        yield [word], word
    for source, target in group.get('pairs', []):
        yield [source], target
    # Whitelist: the word itself stays, and only the listed neighbours select the other sense.
    if 'word' in group:
        yield [group['word']], group['word']
        for before in group.get('before', []):
            yield [before, group['word']], SENSE
        for after in group.get('after', []):
            yield [group['word'], after], SENSE


def validate_target_contexts(groups):
    """Target entries need a reason, a real word boundary, and one target per key."""
    seen = set()
    for group in groups:
        if not group['note'].strip():
            raise ValueError('Target context group needs a note')
        if not set(group.get('locales', ['tw2'])) <= {'tw2', 'twp', 'tw2g'}:
            raise ValueError(f"Unknown target locale: {group['locales']}")
        if 'word' in group:
            if not group.get('to') or not (group.get('before') or group.get('after')):
                raise ValueError(f"Whitelist needs a target and neighbours: {group['word']}")
            for neighbour in group.get('before', []) + group.get('after', []):
                # 子|項目 also matches inside 電子項目. Spell such a phrase out in "pairs".
                if len(neighbour.strip()) < 2:
                    raise ValueError(f"Whitelist neighbour is too short: {group['word']} {neighbour}")
        for words, target in target_context_entries(group):
            key = ''.join(words)
            if not all(words) or (target is None and len(words) < 2):
                raise ValueError(f'Boundary phrase needs a word boundary: {"|".join(words)}')
            if len(key) < 2:
                raise ValueError(f'Target context needs a longer phrase: {key}')
            # Each locale may choose its own target for the same phrase.
            places = {(key, locale) for locale in group.get('locales', ['tw2'])}
            if places & seen:
                raise ValueError(f'Duplicate target context: {key}')
            seen |= places


def validate_boundaries(groups):
    """Word-boundary entries: whole phrases, one reviewed target each, nothing generic."""
    seen = set()
    for group in groups:
        if not group['note'].strip():
            raise ValueError('Boundary group needs a note')
        for key, value in group['phrases'] + group.get('units', []):
            if len(key) < 2:
                raise ValueError(f'Boundary phrase needs context: {key}')
            if len(key) != len(value):
                raise ValueError(f'Boundary phrase must convert character by character: {key}')
            if key in seen:
                raise ValueError(f'Duplicate boundary phrase: {key}')
            seen.add(key)
        for join in group.get('joins', []):
            for part in join['heads'] + join['tails']:
                pair = [part, part] if isinstance(part, str) else part
                if len(pair) != 2 or not pair[0] or len(pair[0]) != len(pair[1]):
                    raise ValueError(f'Join part must convert character by character: {part}')
        for crossing in group.get('crossings', []):
            for head in crossing['heads']:
                for tail in crossing['tails']:
                    # "*几" stands for every two-character upstream word that ends in 几.
                    if len(head) < 2 or len(tail) < 2 or head[-1] != tail[0]:
                        raise ValueError(f'Crossing words must share one character: {head} / {tail}')
                for word in crossing.get('except', []):
                    if not any((head[-1] + word).startswith(tail) and head[-1] + word != tail
                               for tail in crossing['tails']):
                        raise ValueError(f'Crossing exception must extend a tail: {word}')


def validate_source_cn(config):
    """Source patches must stay narrow: explicit context around one reviewed character."""
    char = config['char']
    if len(char) != 1:
        raise ValueError(f'Source patch needs exactly one character: {char}')
    ending = config.get('protect_previous_ending')
    if ending is not None and (len(ending) != 1 or ending == char):
        raise ValueError(f'Expected one distinct preceding character before {char}')
    for tail in config['guard_tails']:
        if len(tail) != 1:
            raise ValueError(f'Guard tail must be one character: {tail}')
    for prefix in config['guard_prefixes']:
        if not prefix or char in prefix:
            raise ValueError(f'Guard prefix must precede {char}: {prefix}')
    seen = {}
    for key, value in config['phrases']:
        if len(key) < 2 or char not in key:
            raise ValueError(f'Source phrase needs {char} with explicit context: {key}')
        if len(key) != len(value):
            raise ValueError(f'Source phrase must convert character by character: {key}')
        if key in seen and seen[key] != value:
            raise ValueError(f'Conflicting targets for {key}: {seen[key]} / {value}')
        seen[key] = value


def source_cn_patch(config, constants):
    """Patch the shared cn source group for characters valid in both scripts.

    干 is both a Simplified and a Traditional character, but STCharacters maps
    it to 幹. Without these entries, already-Traditional input such as 干擾
    misses the Simplified-only key 干扰, and keys ending in 干 (府干, 被干)
    swallow the 干 of a following 干擾/干預/干涉.
    """
    char = config['char']
    first = lambda value: value.split(' ')[0]
    upstream = {key: first(value) for key, value in entries(constants['STPhrases'])}
    s2t = {key: first(value) for key, value in entries(constants['STCharacters'])}
    s2t.update(upstream)
    variants = dict(entries(constants['TWVariants']))
    patch = {}
    # Keep the full preceding word on the next pass (選手表明, 本傑明).
    # Do not consume 了 here: 本傑明了解 needs the following 了解 intact.
    ending = config.get('protect_previous_ending')
    if ending:
        collision = ending + char
        if collision not in upstream or upstream[collision].endswith(char):
            raise ValueError(f'Expected an upstream boundary collision: {collision}')
        for value in upstream.values():
            if len(value) > 1 and value.endswith(ending):
                for form in (value, replace(value, variants)):
                    if form not in upstream:
                        patch[form] = form
    # Upstream verb keys such as 府干/被干 swallow the 干 of 干擾/干預/干涉.
    # Only reviewed adverb/function-word prefixes are guarded: after a noun
    # (餅干, 骨干) the tail may start another word, e.g. 餅乾預計.
    for prefix in config['guard_prefixes']:
        key = prefix + char
        value = upstream.get(key, '')
        if len(value) != len(key) or value.endswith(char):
            raise ValueError(f'Guard prefix needs an upstream {char} key: {key}')
        for tail in config['guard_tails']:
            if key + tail not in upstream:
                patch[key + tail] = value[:-1] + char + replace(tail, s2t)
    patch.update(config['phrases'])
    # Traditional input is already final: keep every Traditional form as-is
    # (輪流干擾 would otherwise hit the upstream key 流干).
    for key, value in list(upstream.items()) + list(patch.items()):
        if char in value and value != key:
            for form in (value, replace(value, variants)):
                if form not in upstream:
                    patch.setdefault(form, form)
    convert = {**s2t, **patch}
    index = index_rules(convert)
    for key, value in patch.items():
        if apply_index(key, index) != value or apply_index(value, index) != value:
            raise ValueError(f'Source patch is not stable: {key} -> {value}')
    return patch


def boundary_patch(rules, constants, cn_patch):
    """Fix words that a shorter upstream key steals across a word boundary.

    Upstream has two-character keys such as 是只 (是隻) and 被发 (被髮). Longest
    match applies them inside 不是只有 and 被发明 too. Each group lists reviewed
    phrases, which override those keys or give them more context.

    The output of one conversion is often converted again. So every Traditional
    target of an upstream phrase that would change on the next pass also gets an
    identity entry (托爾斯泰, 游擊隊, 萬里). Only targets with a character that
    Simplified text never uses are added, so Simplified input is not affected.
    """
    first = lambda value: value.split(' ')[0]
    upstream = {key: first(value) for key, value in entries(constants['STPhrases'])}
    base = {key: first(value) for key, value in entries(constants['STCharacters'])}
    base.update(upstream)
    tw = dict(entries(constants['TWVariants']))
    # The spellings each target locale can output; tw2 also writes 臺 as 台.
    locales = [{}, tw, {**tw, '臺': '台'}, dict(entries(constants['HKVariants']))]
    reverse = {key: value.split(' ') for key, value in entries(constants['TSCharacters'])}
    simplified = {char for values in reverse.values() for char in values}
    traditional_only = {key for key, values in reverse.items()
                        if key not in values and key not in simplified}
    # TSCharacters has no entry for these (抬 -> 擡); Simplified text never uses them.
    traditional_only |= set('伕幷揹擡暱牴醯')
    patch = dict(rules.get('source_cn_characters', []))
    targets = set(''.join(base.values()))
    known = [key for key, value in patch.items()
             if len(key) != 1 or len(value) != 1 or key in base or key in targets or value in base or value in patch]
    if known:
        raise ValueError(f'Character already has a mapping or its target is not final: {known}')
    defaults = {char: char for char in rules.get('source_cn_defaults', {}).get('characters', [])}
    useless = [char for char in defaults if base.get(char, char) == char]
    if useless:
        raise ValueError(f'Source default changes nothing: {useless}')
    patch.update(defaults)
    before = index_rules({**base, **cn_patch, **defaults})
    units = {}
    for group in rules.get('source_cn_boundaries', []):
        for key, value in group['phrases']:
            if cn_patch.get(key, value) != value:
                raise ValueError(f'Conflicting source patches for {key}: {cn_patch[key]} / {value}')
            patch[key] = value
        # A unit converts the same without its entry, but must be taken whole before the next
        # word starts: 小涂 keeps 涂上 (塗上) out of 小涂上班. So it is never reported as unused.
        units.update(group.get('units', []))
    index = index_rules({**base, **cn_patch, **patch})
    changed = [key for key, value in units.items() if apply_index(key, index) != value]
    if changed:
        raise ValueError(f'Unit must already convert this way, use a phrase instead: {changed}')
    patch.update(units)
    index = index_rules({**base, **cn_patch, **patch})
    crossed = crossing_phrases(rules, index, upstream)
    # 电表示数 is needed only because the crossing 电表 / 表示 would cut it.
    unused = [key for key, value in patch.items() if apply_index(key, before) == value
              and key not in defaults and key not in units
              and not any(k != key and k in key for k in {**patch, **crossed} if k not in defaults)]
    if unused:
        raise ValueError(f'Boundary phrases change nothing: {unused}')
    for key, value in crossed.items():
        if key not in upstream and key not in cn_patch:
            patch.setdefault(key, value)
    patch.update(joined_phrases(rules, {**base, **cn_patch, **patch}, {**cn_patch, **patch}))
    # Traditional forms must also survive the crossings (上游行業 against 上游行).
    index = index_rules({**base, **cn_patch, **patch})
    excluded = set(rules.get('source_cn_unstable_targets', []))
    # An upstream target that a patch replaced (戰略伙伴, now 戰略夥伴) is not protected.
    targets = {**upstream, **cn_patch, **patch}
    for key, value in targets.items():
        for variants in locales:
            form = replace(value, variants)
            if (form == key or form in excluded or form in upstream or form in cn_patch
                    or form in patch or not traditional_only.intersection(form)):
                continue
            # Stable means the locale prints the same text again.
            if replace(apply_index(form, index), variants) != form:
                patch[form] = form if variants in (locales[0], tw) else value
    index = index_rules({**base, **cn_patch, **patch})
    for key, value in patch.items():
        if apply_index(key, index) != value or apply_index(value, index) != value:
            raise ValueError(f'Boundary patch is not stable: {key} -> {value}')
    return patch


def crossing_phrases(rules, index, upstream):
    """Combine words that overlap in one character: 看表 and 表演 give 看表演.

    The shared character belongs to the second word, so 看 and 表演 are converted
    separately. Combinations that already come out right are left out. Words in
    `except` start right after the first word instead: 手表 and 现在, not 表现.

    The head *几 means every two-character upstream word that ends in 几, so none of
    them can swallow the 几 of 几乎. Heads in `whole` are never cut: 茶几 stays one
    word in 茶几只有一张.
    """
    def expand(head, whole):
        if head[0] != '*':
            return [head]
        return sorted(key for key in upstream
                      if len(key) == 2 and key[1] == head[1] and key not in whole)

    phrases = {}
    for group in rules.get('source_cn_boundaries', []):
        for crossing in group.get('crossings', []):
            for pattern in crossing['heads']:
                for head in expand(pattern, crossing.get('whole', [])):
                    crossed = False
                    for tail in crossing['tails']:
                        target = apply_index(tail, index)
                        if pattern == head and apply_index(head, index)[-1] == target[0]:
                            raise ValueError(f'Crossing words do not conflict: {head} / {tail}')
                        key, value = head[:-1] + tail, apply_index(head[:-1], index) + target
                        if apply_index(key, index) != value:
                            phrases[key] = value
                            crossed = True
                    for word in crossing.get('except', []) if crossed else []:
                        phrases[head + word] = apply_index(head, index) + apply_index(word, index)
    return phrases


def joined_phrases(rules, words, reviewed):
    """Put every head before every tail: 0, 百万 and 余, 余里 give 0余, 0余里, 百万余, 百万余里.

    A part is a word that converts as usual, or a [source, target] pair. Combinations
    that already come out right are left out. An added one can break another, as
    一年余 does 一年余先生, so this repeats until every combination is right.
    """
    index = index_rules(words)
    pair = lambda part: (part, apply_index(part, index)) if isinstance(part, str) else tuple(part)
    wanted = {}
    for group in rules.get('source_cn_boundaries', []):
        for join in group.get('joins', []):
            for head, head_target in map(pair, join['heads']):
                for tail, tail_target in map(pair, join['tails']):
                    key, value = head + tail, head_target + tail_target
                    if wanted.get(key, value) != value or reviewed.get(key, value) != value:
                        raise ValueError(f'Conflicting joined phrases for {key}: {wanted.get(key, reviewed.get(key))} / {value}')
                    wanted[key] = value
    phrases = {}
    while True:
        index = index_rules({**words, **phrases})
        wrong = {key: value for key, value in wanted.items()
                 if key not in phrases and apply_index(key, index) != value}
        if not wrong:
            return phrases
        phrases.update(wrong)


def select_contexts(groups, locale):
    """The groups of one locale. tw2g also uses every tw2 group, but its own entries win."""
    own = [group for group in groups if locale in group.get('locales', ['tw2'])]
    if locale != 'tw2g':
        return own
    taken = {''.join(words) for group in own for words, _ in target_context_entries(group)}
    return own + [{'inherited': [
        (words, target, group) for words, target in target_context_entries(group)
        if ''.join(words) not in taken]} for group in select_contexts(groups, 'tw2') if group not in own]


def selected_entries(groups):
    """Yield (words, target, group) for the groups that select_contexts returned."""
    for group in groups:
        if 'inherited' in group:
            yield from group['inherited']
        else:
            for words, target in target_context_entries(group):
                yield words, target, group


def target_context_patch(groups, canonical, variants, locale, reviewed):
    """Fix target rules that match across a word boundary or in the wrong sense.

    Many tw2 rules come from a pipeline that segmented the text first. A Trie
    does not, so 界面 also matches inside 世界面臨. Each phrase marks the
    boundary (世界|面臨): its words are converted one by one and joined, so every
    locale gets its own correct target. Entries a locale does not need are left out.
    """
    variants = index_rules(variants)
    selected = list(selected_entries(select_contexts(groups, locale)))
    # A word listed with its own target (移動 stays 移動) replaces the upstream rule, so
    # the words of a boundary phrase must see it too.
    explicit = {words[0]: apply_index(target, variants) if target == words[0] else target
                for words, target, _ in selected if target not in (None, SENSE)}
    words_known = {**canonical, **explicit}
    index = index_rules(words_known)
    patch, following = {}, {}
    for words, target, group in selected:
        key = ''.join(words)
        if target is SENSE:
            word, sense = group['word'], group['to']
            known = words_known.get(key)
            target = ''.join(sense if part == word else apply_index(part, index) for part in words)
            if known is not None and known not in (key, target):
                raise ValueError(f'Whitelist splits a whole rule: {key} -> {known}')
            # 臨時|文件 must leave 臨時文件夾 alone, and 文件|格式 must not cut 格式化.
            # Rules that keep the word (項目清單) say nothing about this sense. After
            # the word every longer rule counts (登錄|日誌文件). Before it, one more
            # character is enough (not 臨時|文件旅遊), plus reviewed words (創建|項目文件)
            # and whatever a longer rule would cut in turn (臨時文件名 needs 臨時文件名稱).
            head = ''.join(sense if part == word else apply_index(part, index)
                           for part in words[:-1])
            tails = {source: converted for source, converted in words_known.items()
                     if source.startswith(words[-1]) and source != words[-1]
                     and not converted.startswith(word)}
            short = tuple(source for source in tails if words[-1] != word
                          or source in explicit or len(source) == len(word) + 1)
            for source, converted in tails.items():
                longer = ''.join(words[:-1]) + source
                if short and source.startswith(short) and longer not in words_known:
                    following.setdefault(longer, head + converted)
            patch[key] = target
            continue
        if target is None and words_known.get(key, key) != key:
            raise ValueError(f'Boundary phrase splits a whole rule: {key} -> {words_known[key]}')
        value = ''.join(apply_index(word, variants if target == key else index)
                        for word in words) if target in (None, key) else target
        if reviewed.get(key, value) != value:
            raise ValueError(f'Conflicting targets for {key}: {reviewed[key]} / {value}')
        patch[key] = value
        # 麪類的 prints 麵類的, which needs the same protection on the next pass.
        # Hand-written targets get no such help: an unstable one is a mistake.
        if target is None or target == key:
            patch.setdefault(value, value)
        # 溝通|信 must not swallow the first character of 信息. Convert every
        # two-character rule that starts with the last word as well; the pruning
        # below keeps only the combinations that would otherwise come out wrong.
        # Longer rules (翻動|圖瓦盧) would only add entries nobody writes.
        if target is None and not group.get('heads'):
            head = ''.join(apply_index(word, index) for word in words[:-1])
            for source, converted in words_known.items():
                if len(source) == 2 and source.startswith(words[-1]) and source != words[-1]:
                    longer = ''.join(words[:-1]) + source
                    if longer not in words_known:
                        following.setdefault(longer, head + converted)
    following = {key: value for key, value in following.items() if key not in patch}
    patch.update(following)
    # Drop what the other rules already get right. Longest first, so that a short
    # entry (在|線上) is kept and the longer one it covers (現在|線上) is not.
    for key in sorted(patch, key=len, reverse=True):
        rest = {k: v for k, v in patch.items() if k != key and k in key}
        if apply_context(key, canonical, rest) == patch[key]:
            del patch[key]
    # An upstream target can itself be unstable (點擊保存 -> 點擊儲存 -> 點選儲存). Do not
    # copy those; dropping one can expose another, so repeat until none is left.
    while True:
        index = index_rules({**canonical, **patch})
        drop = [key for key, value in patch.items()
                if key in following and apply_index(value, index) != value]
        if not drop:
            break
        for key in drop:
            del patch[key]
    unstable = [f'{key} -> {value} -> {apply_index(value, index)}' for key, value in patch.items()
                if apply_index(value, index) != value]
    if unstable:
        raise ValueError(f'Target context is not stable: {unstable}')
    return patch


def general_patch(groups, words, tw2, common=()):
    """tw2g for general documents: the entries to load on top of the complete tw2 dictionary.

    Words such as 程序 and 對象 stay as they are unless a listed neighbour makes the
    software sense clear. The tw2 boundary phrases are computed again with those
    words, because 先進|程序 must not print 先進程式 here. `words` is tw2 without its
    target contexts, and `tw2` is the dictionary that is loaded underneath.
    `common` lists the words whose spelling changes even when their sense is kept.
    """
    spelling = {key: value for key, value in words.items() if len(key) == 1 or key in common}
    wanted = {**words, **target_context_patch(groups, words, spelling, 'tw2g', {})}
    index = index_rules(wanted)
    patch = {key: value for key, value in wanted.items() if tw2.get(key) != value}
    # A tw2 entry cannot be removed, only given the result that tw2g computes.
    patch.update((key, value) for key, value in
                 ((key, apply_index(key, index)) for key in tw2 if key not in wanted)
                 if value != tw2[key])
    index = index_rules({**tw2, **patch})
    unstable = [f'{key} -> {value} -> {apply_index(value, index)}' for key, value in patch.items()
                if apply_index(value, index) != value]
    if unstable:
        raise ValueError(f'General patch is not stable: {unstable}')
    return patch


def apply_context(text, canonical, extra):
    relevant = {k: v for k, v in canonical.items() if k in text}
    return replace(text, {**relevant, **extra})


# Every route a shared case can name. The fixture has one row per route, so a port
# converts each row with its own locale and cannot skip one by accident.
ROUTES = ('t', 'tw', 'hk', 'tw2', 'twp', 'tw2g')

# Simplified characters that upstream left in a Traditional phrase by mistake
# (出戏 -> 出戏). Every other character in those phrases is used in both scripts.
UPSTREAM_SLIPS = set('戏马剧丝荚软焕')


def leftover_characters(constants, common=()):
    """Per route, the Simplified characters that correct output never contains."""
    changed = {key for key, value in entries(constants['STCharacters'])
               if value.split(' ')[0] != key}
    shared = {char for _, value in entries(constants['STPhrases'])
              for char in value.split(' ')[0]} - UPSTREAM_SLIPS
    # 羣 is written 群 in Taiwan, and 戶 is written 户 in Hong Kong.
    spelled = {name: {char for _, value in entries(constants[name]) for char in value}
               for name in ('TWVariants', 'HKVariants')}
    leftovers = {route: changed - shared for route in ROUTES}
    for route in ('tw', 'tw2', 'twp', 'tw2g'):
        leftovers[route] -= spelled['TWVariants'] | set(''.join(common))
    leftovers['hk'] -= spelled['HKVariants']
    return leftovers


def check_spelling(patches, variants):
    """The Taiwan locales must not print a character that TWVariants replaces (審覈, 羣)."""
    variants = {key for key, value in variants.items() if value != key}
    wrong = [f'{locale}: {key} -> {value}' for locale, patch in patches.items() if locale != 'cn'
             for key, value in entries(patch) if variants.intersection(value)]
    if wrong:
        raise ValueError(f'Targets use characters that Taiwan does not: {wrong}')


def check_tw_spelling(dictionaries, common):
    """No entry of a Taiwan locale may print a spelling that tw_spelling replaces (污染 -> 汙染)."""
    index = index_rules(common)
    wrong = [f'{name}: {key} -> {value}' for name, routes, dictionary in dictionaries if name in routes
             for key, value in dictionary.items() if apply_index(value, index) != value]
    if wrong:
        raise ValueError(f'Targets use a spelling that Taiwan rarely does: {wrong}')


def check_quoting(patches):
    """The ports embed these texts in string literals, and C# cannot hold a bare quote."""
    wrong = [line for patch in patches.values() for line in patch.split('\n') if '"' in line or '\\' in line]
    if wrong:
        raise ValueError(f'Entries cannot hold a quote or a backslash: {wrong}')


def check_dictionaries(dictionaries, leftovers):
    """No entry on a route to Traditional text may print a Simplified character.

    Conversion copies dictionary targets, and every Simplified character has an entry
    of its own. So once no target holds one, no input can leave one in the output.
    """
    for name, routes, dictionary in dictionaries:
        wrong = set.intersection(*(leftovers[route] for route in routes))
        bad = [f'{key} -> {value}' for key, value in dictionary.items() if wrong.intersection(value)]
        if bad:
            raise ValueError(f'Simplified characters in {name}: {bad}')


def expand_cases(cases, semantic, gaps, leftovers):
    """Return one (route, source, expected) row per route, grouped by route.

    `both` means tw2 and twp. Other scopes list their routes: t,tw,hk. Every source
    needs an expected value on every route; a missing one must be listed in `gaps`
    with a reason, and a gap that has been filled must be removed.
    """
    rows = []
    for line in cases.splitlines():
        scope, source, expected = line.split('\t')
        rows.append((('tw2', 'twp') if scope == 'both' else scope.split(','), source, expected))
    for case in semantic:
        rows.append((('tw2',), case['source'], case['expected']))
        rows.append((('twp',), case['source'], case.get('expected_twp', case['expected'])))
        rows.append((('tw2g',), case['source'], case.get('expected_tw2g', case['expected'])))
    table = {}
    for routes, source, expected in rows:
        for route in routes:
            if route not in ROUTES:
                raise ValueError(f'Unknown route in quality case: {route}: {source}')
            if table.setdefault((route, source), expected) != expected:
                raise ValueError(f'Conflicting quality cases for {route}: {source}')
            left = leftovers[route].intersection(expected)
            if left:
                raise ValueError(f'Simplified {"".join(sorted(left))} left in {route}: {expected}')
    listed = set()
    for line in gaps.splitlines():
        route, source, reason = line.split('\t')
        if route not in ROUTES or not reason.strip() or (route, source) in listed:
            raise ValueError(f'Coverage gap needs one route and a reason: {line}')
        listed.add((route, source))
    wanted = {(route, source) for route in ROUTES for _, source in table}
    missing = sorted(wanted - set(table) - listed)
    if missing:
        raise ValueError(f'Quality cases without an expected value: {missing}')
    stale = sorted(listed - (wanted - set(table)))
    if stale:
        raise ValueError(f'Coverage gaps that are not gaps: {stale}')
    return [(route, source, expected) for route in ROUTES
            for (name, source), expected in table.items() if name == route]


def entries(text):
    for line in re.split(r'[|\n]', text):
        line = line.strip()
        if not line:
            continue
        pair = line.split('\t', 1) if '\t' in line else line.split(' ', 1)
        if len(pair) == 2:
            yield tuple(pair)


def index_rules(rules):
    by_first = {}
    for key in sorted(rules, key=len, reverse=True):
        by_first.setdefault(key[0], []).append((key, rules[key]))
    return by_first


def replace(text, rules):
    return apply_index(text, index_rules(rules))


def apply_index(text, by_first):
    # Longest prefix, one pass: replacements are never recursively processed.
    result = []
    i = 0
    while i < len(text):
        for key, target in by_first.get(text[i], []):
            if text.startswith(key, i):
                result.append(target)
                i += len(key)
                break
        else:
            result.append(text[i])
            i += 1
    return ''.join(result)


def main():
    rules = json.loads((ROOT / 'opencc-rust/quality/taiwan-rules.json').read_text())
    rare = (ROOT / 'opencc-rust/quality/rare-characters.tsv').read_text()
    rules['source_cn_characters'] = [line.split('\t') for line in rare.splitlines()]
    validate_rules(rules)
    guarded = {group['source'] for group in rules['guarded']}
    normal = dict(rules['words'])
    normal.update((word, word) for word in guarded)
    normal.update((word, word) for word in rules['protected'])
    phrases = dict(normal)
    for head, tails in rules['through'].items():
        for tail in tails:
            phrases['通過' + tail] = head + replace(tail, normal)
    for tail in rules['visit']:
        phrases['訪問' + tail] = '造訪' + replace(tail, normal)
    for context in rules['pricing']:
        phrases[context + '套餐'] = replace(context, normal) + '方案'
        phrases['套餐' + context] = '方案' + replace(context, normal)
    # Longer noun exceptions beat save actions; unknown ambiguous words are preserved.
    phrases['通過'] = '通過'
    phrases['套餐'] = '套餐'
    for noun in rules['save_nouns']:
        phrases['保存' + noun] = '保存' + noun
    for prefix in rules['save_prefixes']:
        phrases[prefix + '保存'] = prefix + '保存'
    for source, target in rules['phrases']:
        phrases[source] = target
    for group in rules['guarded']:
        phrases.update(group['allow'])
    for tool in rules['approval_tools']:
        for check in rules['approval_checks']:
            phrases['通過' + tool + check] = '通過' + replace(tool + check, normal)

    source = (ROOT / 'OpenCC/src/OpenCC/Internal/DictData.cs').read_text(encoding='utf-8-sig')
    constants = dict(re.findall(r'public const string (\w+) = """(.*?)""";', source, re.S))
    # The words above use the t spelling (審覈); what they print must not.
    common = tw_spelling(rules)
    # Taiwan spellings on the way back: 宣布林口 is not 布林, and the mainland writes 荧光, not 萤光.
    twp_rev = dict(rules.get('tw_spelling', {}).get('twp_rev', []))
    to_cn = dict(rules.get('tw_spelling', {}).get('to_cn', []))
    spelling_tw = {**dict(entries(constants['TWVariants'])), **common}
    clash = [key for key, value in common.items() if phrases.get(key, value) != value]
    if clash:
        raise ValueError(f'Conflicting Taiwan spellings: {clash}')
    phrases = {key: replace(value, spelling_tw) for key, value in {**phrases, **common}.items()}
    # Include every implementation's existing custom additions in the audit.
    additions = (ROOT / 'opencc-py/src/opencc_py/locale_data.py').read_text()
    additions = re.search(r'TW_PHRASES_CUSTOM_ADDITIONS = """(.*?)"""', additions, re.S)[1]
    cn_patch = source_cn_patch(rules['source_cn'], constants)
    for group in rules.get('source_cn_groups', []):
        for key, value in source_cn_patch(group, constants).items():
            if key in cn_patch and cn_patch[key] != value:
                raise ValueError(f'Conflicting source patches for {key}: {cn_patch[key]} / {value}')
            cn_patch[key] = value
    cn_patch.update(boundary_patch(rules, constants, cn_patch))
    patches = {name: '\n'.join(k + '\t' + v for k, v in sorted(patch.items())) + '\n'
               for name, patch in {'cn': cn_patch, 'tw': common, 'twp_rev': twp_rev, 'to_cn': to_cn}.items()}
    audit = {}
    disabled = {}
    dictionaries = [('cn', ROUTES, {**dict(entries(constants['STCharacters'])),
                                    **dict(entries(constants['STPhrases'])), **cn_patch})]
    for source, names in {
        'hk': ['HKVariantsRev', 'HKVariantsRevPhrases'],
        'tw': ['TWVariantsRev', 'TWVariantsRevPhrases'],
        'tw2': ['TWVariantsRev', 'TWPhrasesCustomRev', 'TW2TaiRev'],
        'twp': ['TWVariantsRev', 'TWVariantsRevPhrases', 'TWPhrasesRev'],
        'jp': ['JPVariantsRev', 'JPShinjitaiCharacters', 'JPShinjitaiPhrases'],
    }.items():
        dictionaries.append((f'{source} source', ROUTES,
                             dict(e for name in names for e in entries(constants[name]))))
    dictionaries.append(('tw', ('tw',), spelling_tw))
    used_contexts = set()
    for locale, names in {
        'tw2': ['TWVariants', 'TWPhrasesCustom', 'TW2Tai'],
        'twp': ['TWVariants', 'TWPhrasesIT', 'TWPhrasesName', 'TWPhrasesOther'],
    }.items():
        base = dict(e for name in names for e in entries(constants[name]))
        if locale == 'tw2':
            base.update(entries(additions))
        disabled[locale] = {}
        safe_base = {key: value for key, value in base.items()
                     if not any(word in key for word in guarded)}
        for key, value in list(base.items()):
            if (key not in phrases and key not in rules['retain_upstream']
                    and any(word in key for word in guarded)):
                safe = replace(key, {**safe_base, **normal})
                if safe != value:
                    disabled[locale][key] = {'before': value, 'after': safe}
                    base[key] = safe
        patch = {}
        patch.update((key, item['after']) for key, item in disabled[locale].items())
        # Repair targets of longer dictionary entries too, so a compound cannot
        # bypass a single-word rule or emit an obsolete character variant.
        for key, value in base.items():
            updated = replace(value, phrases)
            if updated != value:
                patch[key] = updated
        audit[locale] = {key: value for key, value in patch.items()
                         if key not in disabled[locale]}
        # Newly composed phrases must also convert their other words (e.g.
        # 軟件項目 -> 軟體專案), without recursively converting base targets.
        canonical = {**base, **patch, **phrases}
        spelling = {k: v for k, v in canonical.items() if len(k) == 1 or k in common}
        contexts = target_context_patch(rules.get('target_contexts', []), canonical, spelling,
                                        locale, phrases)
        canonical.update(contexts)
        patch.update((key, replace(value, canonical)) for key, value in phrases.items())
        words = {**base, **patch}
        patch.update(contexts)
        used_contexts.update(contexts)
        final = {**base, **patch}
        dictionaries.append((locale, (locale,), final))
        patches[locale] = '\n'.join(k + '\t' + v for k, v in sorted(patch.items())) + '\n'
        if locale == 'tw2':
            overlay = general_patch(rules.get('target_contexts', []), words, final, common)
            used_contexts.update(overlay)
            dictionaries.append(('tw2g', ('tw2g',), {**final, **overlay}))
            general = '\n'.join(k + '\t' + v for k, v in sorted(overlay.items())) + '\n'
    patches['tw2g'] = general
    check_quoting(patches)

    unused = [''.join(words) for group in rules.get('target_contexts', [])
              for words, _ in target_context_entries(group)
              if ''.join(words) not in used_contexts and not group.get('heads')
              and words != [group.get('word')]]
    if unused:
        raise ValueError(f'Target contexts change nothing: {unused}')

    def write(path, text):
        destination = ROOT / path
        if '--check' in sys.argv:
            if not destination.exists() or destination.read_text() != text:
                raise SystemExit(f'Stale generated file: {path}')
        else:
            destination.write_text(text)

    quality = ROOT / 'opencc-rust/quality'
    leftovers = leftover_characters(constants, common.values())
    # check_tw_spelling below covers the common characters, because it knows the kept words (舞孃).
    check_spelling(patches, {key: value for key, value in spelling_tw.items() if key not in common})
    check_tw_spelling(dictionaries, common)
    check_dictionaries(dictionaries, leftovers)
    rows = expand_cases((quality / 'cases.tsv').read_text(),
                        json.loads((quality / 'semantic-cases.json').read_text()),
                        (quality / 'coverage-gaps.tsv').read_text(),
                        leftovers)
    fixtures = ''.join('\t'.join(row) + '\n' for row in rows)
    for directory in ['opencc-rust/tests', 'opencc-cli/tests', 'opencc-js/test',
                      'opencc-py/tests', 'opencc-swift/Tests/OpenCCSwiftTests',
                      'OpenCC/tests/OpenCC.Tests']:
        write(directory + '/taiwan-quality.tsv', fixtures)

    header = '// Generated by opencc-rust/tools/generate_taiwan_quality.py; edit opencc-rust/quality/taiwan-rules.json.\n'
    write('opencc-rust/src/taiwan_quality.rs', header + '\n'.join(f'pub const {loc.upper()}: &str = r####"{value}"####;\n' for loc, value in patches.items()))
    write('opencc-py/src/opencc_py/taiwan_quality.py', '# Generated from opencc-rust/quality/taiwan-rules.json.\n' + '\n'.join(f'{loc.upper()} = """{value}"""\n' for loc, value in patches.items()))
    camel = lambda name: re.sub(r'_(.)', lambda match: match[1].upper(), name)
    write('opencc-swift/Sources/OpenCCSwift/TaiwanQuality.swift', header + 'enum TaiwanQuality {\n' + '\n'.join(f'    static let {camel(loc)} = """\n{value}"""\n' for loc, value in patches.items()) + '}\n')
    write('OpenCC/src/OpenCC/Internal/TaiwanQuality.cs', header + 'namespace OpenCC.Internal;\n\ninternal static class TaiwanQuality\n{\n' + '\n'.join(f'    internal const string {loc.upper()} = @"{value}";\n' for loc, value in patches.items()) + '}')
    write('opencc-js/src/custom/TaiwanQuality.js', header + '\n'.join(f'export const {camel(loc)} = {json.dumps(list(entries(value)), ensure_ascii=False)};\n' for loc, value in patches.items()))
    write('opencc-rust/quality/compound-repairs.json', json.dumps(audit, ensure_ascii=False, indent=2) + '\n')
    write('opencc-rust/quality/disabled-upstream.json', json.dumps(disabled, ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    main()
