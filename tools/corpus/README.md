# 語料評測

用本機語料量測 tw2 與 tw2g 的品質。語料有各自的授權，不放進任何 repo，存放在 `~/projects/opencc-corpora/`。來源、授權與 SHA-256 列在該目錄的 `manifest.tsv`。

## 使用方式

```bash
cargo build --release --example convert_lines
python3 -I ~/projects/opencc-corpora/tools/manifest.py ~/projects/opencc-corpora verify
python3 -I tools/corpus/evaluate.py ~/projects/opencc-corpora target/release/examples/convert_lines
python3 -I tools/corpus/evaluate.py ~/projects/opencc-corpora target/release/examples/convert_lines --sealed
python3 tools/corpus/test_evaluate.py
python3 tools/corpus/test_scan_boundaries.py
```

加上 `--to tw2g` 可以評測其他目的地區代碼，`--json FILE` 會另存結果。

## 指標

| 欄位 | 內容 | 期望方向 |
| --- | --- | --- |
| `taiwan.*.per_10k` | 臺灣人寫的文章轉成簡體再轉回來，被改掉的用詞，每萬字次數 | 越低越好，部分改寫可以接受 |
| `taiwan.*.boundary` | 跨越詞界的已知錯誤，例如「預算法→預演算法」 | 0 |
| `mainland.*.per_10k` | 大陸法規中，18 個領域詞被轉成軟體用語，每萬字次數 | tw2g 越低越好 |
| `human.*.same`、`differ` | 與 `tw` 輸出不同的地方，和臺灣人工譯本相同或不同的次數 | `same` 不減，`differ` 減少 |
| `human.*.domain_words` | 18 個領域詞的轉換，人工譯本採用、保留原詞、或使用其他說法的句數 | `human_keeps` 減少 |
| `terms` | 國家教育研究院名詞表中，兩岸同詞卻被改掉的比例，以及不同詞的命中數 | `rate` 減少，`hit` 不減 |

往返測試只能找出「不該轉卻轉了」。「該轉卻沒轉」要看 `human` 與 `terms.hit`。

## 掃描詞界

```bash
python3 tools/corpus/scan_boundaries.py ~/projects/opencc-corpora target/release/examples/convert_lines --list quality/boundary-scan.tsv --json /tmp/patterns.json
```

需要 `jieba`（`pip install jieba`），也會讀取同層的 `opencc-py`。`--list` 輸出觸發過的詞條，`--json` 輸出每一種被切斷的組合與例句。jieba 也會斷錯，所以每一種組合都要用人判斷。加上 `--to twp` 可以掃描其他路線。不會讀取封存集。

## 封存集

`--sealed` 只輸出總數，不列出命中的詞。每個階段結束時跑一次，不可以查看封存集的內容來寫規則，否則它就失去作用。
