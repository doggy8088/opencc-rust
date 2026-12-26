"""Find dictionary matches that cut a word in two, on every development corpus. Never reads the sealed set.

usage: python3 scan_boundaries.py CORPORA_DIR CONVERT_LINES_BINARY [--to twp] [--list OUT.tsv] [--json OUT.json]

Word edges come from jieba (pip install jieba, HMM off) on the Simplified text. jieba is wrong
often enough (小组|件), so every pattern this prints needs a human decision.
"""
import argparse, collections, glob, json, os, random, re, sys
from multiprocessing import Pool

import evaluate as E

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '../../../opencc-py/src'))


def dictionary(group):
    """All entries of an opencc_py target group; later dictionaries win, as in the converter."""
    entries = (item.split('\t' if '\t' in item else ' ', 1)
               for part in group for item in re.split(r'[|\n]', part._raw) if item.strip())
    return {entry[0]: entry[1] for entry in entries if len(entry) == 2 and entry[0]}


def by_first_character(table):
    index = collections.defaultdict(list)
    for key in sorted(table, key=len, reverse=True):
        index[key[0]].append(key)
    return index


def matches(text, index):
    """Longest match from the left, the way the converter's Trie reads the text."""
    i = 0
    while i < len(text):
        key = next((k for k in index.get(text[i], ()) if text.startswith(k, i)), None)
        if key:
            yield i, key
        i += len(key) if key else 1


def cut_words(words, start, end):
    """The words around [start, end) joined with | when that span does not begin and end at word edges."""
    edges, position = [], 0
    for word in words:
        edges.append((position, position + len(word), word))
        position += len(word)
    if any(a == start for a, _, _ in edges) and any(b == end for _, b, _ in edges):
        return None
    return '|'.join(word for a, b, word in edges if a < end and b > start)


def corpora(e):
    """(name, Simplified sentences). Taiwan text goes through tw -> cn first."""
    for path in sorted(glob.glob(f'{e.root}/text/*/*.txt')):
        seen = sorted({s for line in open(path, encoding='utf-8', errors='replace') for s in E.sentences(line.rstrip('\n'))})
        if seen:
            pick = random.Random(7).sample(seen, min(900000, len(seen)))
            yield 'tw', [c for c, s in zip(e.run('tw', 'cn', pick), pick) if len(c) == len(s)]
    for name in ('law', 'med', 'fin', 'trial'):
        files = glob.glob(f'{e.root}/cn/{name}/**/*.md', recursive=True)
        yield 'cn', sorted({s for f in files for line in open(f, encoding='utf-8', errors='replace')
                            for s in E.sentences(line.strip(), 4, 300)})
    parallel = f'{e.root}/parallel/'
    for f in ('ntrex/CN.txt', 'wmt24pp/target.CN.txt'):
        yield 'cn', [line.strip() for line in open(parallel + f, encoding='utf-8')]
    code = {}
    E.flatten(json.load(open(parallel + 'vscode/hans.main.json', encoding='utf-8'))['contents'], '', code)
    yield 'cn', sorted({v.strip() for v in code.values() if E.HAN.search(v)})
    yield 'cn', [v.replace('\n', ' ') for f in sorted(glob.glob(parallel + 'pydocs/*.zh-cn.po')) for v in E.read_po(f).values()]
    yield 'cn', [line[9:].strip() for f in glob.glob(parallel + 'UD_Chinese-GSDSimp/*.conllu')
                 for line in open(f, encoding='utf-8') if line.startswith('# text = ')]


def start(root, binary, target):
    global EVALUATOR, TARGET, INDEX, SPELLING, JIEBA
    import jieba
    from opencc_py import locale_data
    jieba.setLogLevel(60)
    JIEBA, EVALUATOR = jieba, E.Evaluator(root, binary, target)
    TARGET = dictionary(getattr(locale_data, f'to_{target}')())
    INDEX, SPELLING = by_first_character(TARGET), dictionary(locale_data.to_tw())


def scan(job):
    side, lines = job
    hits, cuts, examples = collections.Counter(), collections.Counter(), {}
    for simplified, text in zip(lines, EVALUATOR.run('cn', 't', lines)):
        words = None
        for i, key in matches(text, INDEX) if len(simplified) == len(text) else ():
            spelled = ''.join(SPELLING.get(c, c) for c in key)
            if len(key) < 2 or E.fold(TARGET[key]) == E.fold(spelled):
                continue            # single characters and spelling variants cannot cut a word
            hits[key] += 1
            words = words or JIEBA.lcut(simplified, HMM=False)
            cut = cut_words(words, i, i + len(key))
            if cut:
                cuts[side, key, cut] += 1
                examples.setdefault((key, cut), simplified[max(0, i - 8):i + len(key) + 8])
    return sum(len(E.HAN.findall(s)) for s in lines), side, hits, cuts, examples


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('corpora'); p.add_argument('binary'); p.add_argument('--to', default='tw2')
    p.add_argument('--list', help='every entry that fired, with counts'); p.add_argument('--json', help='every pattern')
    a = p.parse_args()
    jobs = [(side, lines[i:i + 15000]) for side, lines in corpora(E.Evaluator(a.corpora, a.binary, a.to))
            for i in range(0, len(lines), 15000)]
    with Pool(min(8, os.cpu_count() or 1), start, (a.corpora, a.binary, a.to)) as pool:
        results = pool.map(scan, jobs, chunksize=1)
    han, hits, cuts, examples = collections.Counter(), collections.Counter(), collections.Counter(), {}
    for size, side, h, c, x in results:
        han[side] += size; hits.update(h); cuts.update(c)
        for key, value in x.items():
            examples.setdefault(key, value)
    per_key, per_pattern = collections.Counter(), collections.defaultdict(dict)
    for (side, key, cut), n in cuts.items():
        per_key[key] += n; per_pattern[key, cut][side] = n
    print(f'characters {dict(han)}, entries {len(hits)}, matches {sum(hits.values())}, '
          f'cut {sum(per_key.values())} in {len(per_pattern)} patterns')
    if a.list:
        start(a.corpora, a.binary, a.to)
        rows = [f'{key}\t{TARGET[key]}\t{n}\t{per_key[key]}' for key, n in sorted(hits.items(), key=lambda x: (-x[1], x[0]))]
        open(a.list, 'w', encoding='utf-8').write('\n'.join(['# 詞條\t目標\t匹配次數\t其中與 jieba 詞界不同的次數', *rows]) + '\n')
    if a.json:
        rows = [[key, cut, n, examples[key, cut]] for (key, cut), n in sorted(per_pattern.items(), key=lambda x: -sum(x[1].values()))]
        json.dump(rows, open(a.json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
