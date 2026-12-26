"""Measure tw2 / tw2g quality on the local corpora. The corpora are not in this repository; see README.md.

usage: python3 -I evaluate.py CORPORA_DIR CONVERT_LINES_BINARY [--to tw2g] [--sealed] [--json OUT]
"""
import argparse, collections, csv, difflib, glob, json, os, random, re, subprocess, zlib
from concurrent.futures import ThreadPoolExecutor

HAN = re.compile('[\u4e00-\u9fff]')
PRIVATE = re.compile('[\ue000-\uf8ff\u2e80-\u2fdf\uf900-\ufaff]')

# Words with one meaning in software and another elsewhere: Simplified -> (Taiwan general form, tw2 software form).
# 配置 became 設定 in 0.1.14; both are listed so that older versions stay comparable.
DOMAIN_WORDS = {
    '支持': ('支持', '支援'), '程序': ('程序', '程式'), '对象': ('對象', '物件'), '设置': ('設置', '設定'),
    '运行': ('運行', '執行'), '实现': ('實現', '實作'), '配置': ('配置', '組態|設定'), '连接': ('連接', '連線'),
    '类型': ('類型', '型別'), '社区': ('社區', '社群'), '高级': ('高級', '進階'), '异常': ('異常', '例外'),
    '声明': ('聲明', '宣告'), '事务': ('事務', '交易'), '响应': ('響應', '回應'), '调度': ('調度', '排程'),
    '标签': ('標籤', '標記'), '性能': ('性能', '效能')}

# Rewrites that cross a word boundary, seen in native Taiwan text
BOUNDARY = ['預算法', '[穩規決指特設訂約限固鑑協核制議擬排所審]定製', '[加號條碼北]碼農', '[召蒐收募聚]集成',
            '溯源碼', '應變量', '[世各業政學外國]界面', '[公主本]文檔', '穩定製程']

TW_DEV = {'醫藥': ['t/fda_news.txt', 't/fda_rumor.txt', 't/hpa.txt'], '金融': ['t/fsc.txt', 't/bank.txt'],
          '法規': ['law/law_text.txt'], '新聞': ['hfs/pts.txt'], '立院發言': ['hfs/lytrans.txt'],
          '科學': ['t/sinica.txt'], '農業': ['t/agri.txt'], '地方新聞': ['t/ntpc.txt'], '科技政策': ['t/moda.txt']}
TW_SEALED = {'醫藥': ['med.txt'], '新聞': ['news.txt'], '法案': ['law.txt'], '科學': ['sci.txt']}
VARIANTS = str.maketrans('臺', '台')


def fold(text):
    return text.translate(VARIANTS)


def changed_spans(before, after, original):
    """Spans of `before` that `after` rewrote although `original` (what the Taiwan writer typed) agrees with `before`."""
    if before == after or len(before) != len(original):
        return
    for op, i, j, _, _ in difflib.SequenceMatcher(None, fold(before), fold(after), autojunk=False).get_opcodes():
        if op != 'equal' and fold(original[i:j]) == fold(before[i:j]):
            yield i, j


def agreement(human, base, output):
    """(matches, differs): where `output` departs from `base`, which side does the human translation use?"""
    same = differ = 0
    t, x, y = fold(human), fold(base), fold(output)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
        if op == 'equal':
            continue
        old = [x[max(0, i1 - 1):i2], x[i1:i2 + 1]]
        new = [y[max(0, j1 - 1):j2], y[j1:j2 + 1]]
        has_old = any(len(q) > 1 and q in t for q in old)
        has_new = any(len(q) > 1 and q in t for q in new)
        same += has_new and not has_old
        differ += has_old and not has_new
    return same, differ


def software_forms(output, keep, soft):
    """The software forms that `output` uses in place of the general form."""
    return [] if keep in output else [word for word in soft.split('|') if word in output]


def word_verdict(human, keep, used):
    """0: the human translation uses the same software form, 1: it keeps the general form, 2: neither."""
    return 1 if keep in human else 0 if any(word in human for word in used) else 2


def sentences(text, low=6, high=200):
    for s in re.split(r'(?<=[。！？；])|\s+', text):
        if low <= len(s) <= high and not PRIVATE.search(s):
            yield s


def in_test_half(name, line_number, group=1):
    return zlib.crc32(f'{name}{line_number // group}'.encode()) & 1 == 1


def flatten(node, path, out):
    if isinstance(node, str):
        out[path] = re.sub(r'\s+', ' ', node)
    elif isinstance(node, dict):
        for k, v in node.items():
            flatten(v, f'{path}/{k}', out)
    elif isinstance(node, list):
        for k, v in enumerate(node):
            flatten(v, f'{path}/{k}', out)


def read_po(path):
    out = {}
    text = open(path, encoding='utf-8', errors='replace').read()
    for m in re.finditer(r'msgid ((?:"(?:[^"\\]|\\.)*"\s*)+)msgstr ((?:"(?:[^"\\]|\\.)*"\s*)+)', text):
        key, value = (''.join(re.findall(r'"((?:[^"\\]|\\.)*)"', s)).replace('\\n', ' ') for s in m.groups())
        if key and value:
            out[key] = value
    return out


class Evaluator:
    def __init__(self, root, binary, target):
        self.root, self.binary, self.target = root, binary, target

    def run(self, source, target, lines):
        done = subprocess.run([self.binary, source, target], input='\n'.join(lines) + '\n',
                              capture_output=True, text=True, check=True).stdout.split('\n')
        assert len(done) == len(lines) + 1, 'line count changed'
        return done[:-1]

    def taiwan_text(self, name, files, folder, sample, test_half_only):
        """Words that a Taiwan writer used and the target rewrites, per 10,000 characters."""
        seen = {}
        for f in files:
            for n, line in enumerate(open(f'{self.root}/{folder}/{f}', encoding='utf-8', errors='replace')):
                half = in_test_half(f, n, 60 if name == '法規' else 1)
                for s in sentences(line.rstrip('\n')):
                    seen.setdefault(s, half)
        pick = random.Random(1).sample(sorted(seen), min(sample, len(seen)))
        if test_half_only:
            pick = [s for s in pick if seen[s]]
        cn = self.run('tw', 'cn', pick)
        base, out = self.run('cn', 'tw', cn), self.run('cn', self.target, cn)
        han = sum(len(HAN.findall(s)) for s in pick)
        hits = sum(1 for s, x, y in zip(pick, base, out) for _ in changed_spans(x, y, s))
        crossed = sum(1 for s, x, y in zip(pick, base, out) for p in BOUNDARY for m in re.finditer(p, x)
                      if m[0] in s and m[0] not in y)
        return dict(han=han, rewritten=hits, per_10k=round(hits / han * 1e4, 1), boundary=crossed)

    def mainland_text(self, folder):
        """How often each domain word is converted in mainland regulations."""
        text = '\n'.join(open(f, encoding='utf-8', errors='replace').read()
                         for f in sorted(glob.glob(f'{self.root}/{folder}/*.md')))
        lines = sorted({s for s in re.split(r'(?<=[。；])|\n', text) if 4 <= len(s) <= 300})
        out = self.run('cn', self.target, lines)
        han = sum(len(HAN.findall(s)) for s in lines)
        counts = collections.Counter()
        for s, o in zip(lines, out):
            for cn, (keep, soft) in DOMAIN_WORDS.items():
                if cn in s and software_forms(o, keep, soft):
                    counts[cn] += s.count(cn)
        total = sum(counts.values())
        return dict(han=han, converted=total, per_10k=round(total / han * 1e4, 1), words=dict(counts.most_common()))

    def human(self):
        read = lambda f: [l.rstrip('\n') for l in open(f'{self.root}/parallel/{f}', encoding='utf-8')]
        news = list(zip(read('ntrex/CN.txt'), read('ntrex/TW.txt'))) + \
            list(zip(read('wmt24pp/target.CN.txt'), read('wmt24pp/target.TW.txt')))
        a, b = {}, {}
        for name, d in (('hans', a), ('hant', b)):
            flatten(json.load(open(f'{self.root}/parallel/vscode/{name}.main.json', encoding='utf-8'))['contents'], '', d)
        code = sorted({(a[k], b[k]) for k in a if k in b and HAN.search(a[k])})
        docs = []
        for f in sorted(glob.glob(f'{self.root}/parallel/pydocs/*.zh-cn.po')):
            c, t = read_po(f), read_po(f.replace('zh-cn', 'zh-tw'))
            docs += [(c[k], t[k]) for k in c if k in t]
        result = {}
        for name, pairs in (('news', news), ('vscode', code), ('pydocs', docs)):
            src = [c for c, _ in pairs]
            base, out = self.run('cn', 'tw', src), self.run('cn', self.target, src)
            n = [agreement(t, x, y) for (_, t), x, y in zip(pairs, base, out)]
            words = [0, 0, 0]
            for (c, t), o in zip(pairs, out):
                for cn, (keep, soft) in DOMAIN_WORDS.items():
                    used = software_forms(o, keep, soft) if cn in c else []
                    if used:
                        words[word_verdict(t, keep, used)] += 1
            result[name] = dict(pairs=len(pairs), same=sum(x for x, _ in n), differ=sum(y for _, y in n),
                                domain_words=dict(human_converts=words[0], human_keeps=words[1], neither=words[2]))
        return result

    def terms(self):
        """National Academy for Educational Research cross-strait terms: same on both sides but rewritten, and hits."""
        rows = set()
        for f in sorted(glob.glob(f'{self.root}/terms/naer/csv/*.csv')):
            if f.endswith('15445.csv'):
                continue
            for r in list(csv.reader(open(f, encoding='utf-8-sig', newline='')))[1:]:
                if len(r) > 3:
                    c, t = r[3].strip(), r[2].strip()
                    if all(re.fullmatch('[\u4e00-\u9fff]{2,8}', x) for x in (c, t)):
                        rows.add((c, t, os.path.basename(f)))
        rows = sorted(rows)
        norm = lambda x: fold(x).replace('裏', '裡').replace('羣', '群').replace('爲', '為').replace('着', '著')
        src = [c for c, _, _ in rows]
        base, out = self.run('cn', 'tw', src), self.run('cn', self.target, src)
        same = over = hit = other = 0
        for (_, t, _), x, y in zip(rows, base, out):
            if norm(t) == norm(x):
                same += 1
                over += norm(y) != norm(t)
            else:
                other += 1
                hit += norm(y) == norm(t)
        return dict(same_terms=same, rewritten=over, rate=round(over / same * 100, 2), different_terms=other, hit=hit)


def summarize(domains):
    han = sum(d['han'] for d in domains.values())
    return round(sum(d['rewritten'] for d in domains.values()) / han * 1e4, 1)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('corpora'); p.add_argument('binary')
    p.add_argument('--to', default='tw2'); p.add_argument('--sealed', action='store_true'); p.add_argument('--json')
    a = p.parse_args()
    e = Evaluator(a.corpora, a.binary, a.to)
    source, folder, prefix = (TW_SEALED, 'sealed/tw', 'sealed/cn-') if a.sealed else (TW_DEV, 'text', 'cn/')
    with ThreadPoolExecutor(6) as pool:
        tw = {d: pool.submit(e.taiwan_text, d, f, folder, 24000, not a.sealed) for d, f in source.items()}
        cn = {d: pool.submit(e.mainland_text, prefix + d) for d in ('law', 'med', 'fin')}
        rest = {} if a.sealed else dict(human=pool.submit(e.human), terms=pool.submit(e.terms))
        report = dict(target=a.to, sealed=a.sealed, taiwan={d: r.result() for d, r in tw.items()},
                      mainland={d: r.result() for d, r in cn.items()}, **{k: r.result() for k, r in rest.items()})
    report['taiwan_per_10k'] = summarize(report['taiwan'])
    if a.sealed:                     # never print which words were hit: the sealed set must stay unseen
        for d in report['mainland'].values():
            d.pop('words')
    text = json.dumps(report, ensure_ascii=False, indent=1)
    if a.json:
        open(a.json, 'w', encoding='utf-8').write(text + '\n')
    print(text)


if __name__ == '__main__':
    main()
