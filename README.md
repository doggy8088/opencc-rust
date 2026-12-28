# opencc-rust

`opencc-rust` 是依照 [OpenCC for C#](https://github.com/doggy8088/opencc) 實作移植的純 Rust OpenCC 函式庫。核心行為保留原實作的內嵌字典、locale preset、Trie 最長匹配與多階段轉換流程。

## 範例

請參考 [`examples/`](examples/)，內含基本轉換、不套用詞彙轉換、不同簡繁詞庫差異、自訂詞典與 HTML/XML 轉換範例。

## 功能

- 內建 `cn`、`hk`、`tw`、`tw2`、`tw2g`、`twp`、`jp` locale。
- 支援 `full`、`cn2t`、`t2cn` preset。
- 支援自訂字典與多個字典群組串接。
- Unicode scalar/code point 層級的 Trie 最長匹配。
- XML-compatible HTML 轉換與還原。
- MIT 授權，與原 C# OpenCC 專案相同。

## 新手上路

### 開發環境需求

- Rust 1.95+（專案使用 edition 2024）
- Cargo
- Git

安裝 Rust：

```bash
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
rustc --version
cargo --version
```

### 加入專案

從 [crates.io](https://crates.io/crates/opencc-rs-tw2) 安裝：

```bash
cargo add opencc-rs-tw2
```

或在 `Cargo.toml` 加入：

```toml
[dependencies]
opencc-rs-tw2 = "0.1"
```

> crates.io 上的 `opencc-rust` 是另一個專案（OpenCC 的 C 函式庫 binding），所以本專案的套件名稱是 `opencc-rs-tw2`。函式庫名稱仍然是 `opencc_rust`，程式碼照常寫 `use opencc_rust::...`。

### 第一個程式

```rust
fn main() -> Result<(), Box<dyn std::error::Error>> {
    let converter = opencc_rust::converter("cn", "tw2")?;
    println!("{}", converter.convert("汉语")); // 漢語
    Ok(())
}
```

## Locale 與 preset

預設 `opencc_rust::converter(from, to)` 使用 full preset：

| from/to | 說明 |
| --- | --- |
| `cn` | 中國大陸簡體 |
| `hk` | 香港繁體異體字 |
| `tw` | 台灣繁體，採用台灣常見的寫法（污染、潮濕、發布） |
| `tw2` | 台灣繁體常用詞，以軟體與技術文件為準 |
| `tw2g` | 台灣繁體常用詞，給法律、醫藥、新聞等一般文件使用 |
| `twp` | 台灣繁體含 IT、姓名與其他詞彙 |
| `jp` | 日本新字體/異體字 |
| `t` | passthrough，不載入該階段字典 |

`tw2` 與 `tw2g` 的差別在「程序、對象、支持、設置、實現、性能、類型」這類詞。它們在軟體文件是「程式、物件、支援、設定、實作、效能、型別」，在法律、醫藥與新聞的意思不同，臺灣也照原樣寫。`tw2` 以軟體文件為準；`tw2g` 預設保留，只轉換「应用程序、系统设置、数据库对象」這類明確的軟體用語：

| 輸入 | `tw2` | `tw2g` |
| --- | --- | --- |
| 依法设置专责机构，保护对象 | 依法設定專責機構，保護物件 | 依法設置專責機構，保護對象 |
| 应用程序的系统设置 | 應用程式的系統設定 | 應用程式的系統設定 |
| 软件、信息、网络 | 軟體、資訊、網路 | 軟體、資訊、網路 |

`tw2` 的「台／臺」規則：日常用語用「台」（台北、舞台、電視台），「颱」「檯」不變（颱風、櫃檯），正式名稱保留「臺」（國立臺灣大學、臺北市政府、新臺幣）。輸入寫成「台」的正式名稱也會統一成「臺」。tw2 轉回其他地區時不會把「台」改回「臺」，所以 `tw → tw2 → tw` 不保證能還原原文。白名單來源是 opencc-js 的 `src/custom/TW2TaiProperNouns.js`，字典資料是 `TW2Tai`／`TW2TaiRev`，用 opencc-js 的 `tools/gen-tw2-tai.mjs` 產生。

方向限定 preset：

```rust
let cn_to_tw = opencc_rust::presets::cn2t::converter("cn", "tw2")?;
let tw_to_cn = opencc_rust::presets::t2cn::converter("tw", "cn")?;
```

## 自訂字典

字串格式與 C# 實作相同：每筆 `來源 目標`，筆與筆之間以 `|` 分隔。

```rust
let converter = opencc_rust::custom_converter_from_string("香蕉 banana|蘋果 apple|梨 pear");
assert_eq!(converter.convert("香蕉 蘋果 梨"), "banana apple pear");
```

也可以使用 `DictEntry`：

```rust
use opencc_rust::{custom_converter_from_entries, DictEntry};

let converter = custom_converter_from_entries([
    DictEntry::new("“", "「"),
    DictEntry::new("”", "」"),
]);
```

## 進階組合

`converter_factory` 會依序套用每個 `DictGroup`，等同 C# 版本先處理 `from` 群組，再處理 `to` 群組。

```rust
use opencc_rust::{converter_factory, DictEntry, DictGroup};

let first = DictGroup::from_entry_sets([vec![DictEntry::new("a", "b")]]);
let second = DictGroup::from_entry_sets([vec![DictEntry::new("b", "c")]]);
let converter = converter_factory([first, second]);
assert_eq!(converter.convert("a"), "c");
```

## XML-compatible HTML 轉換

與 C# 版本一樣，這裡處理的是可被 XML parser 解析的 HTML/XML。會轉換 lang 範圍內的文字節點、`meta[name=description|keywords]` 的 `content`、`img alt`、`input[type=button] value`，略過 `script`、`style` 與 `ignore-opencc` class。

```rust
let converter = opencc_rust::converter("hk", "cn")?;
let xml = "<html lang='zh-HK'><body><p lang='zh-HK'>漢語</p></body></html>";
let mut html = opencc_rust::HtmlConverter::from_xml_str(converter, xml, "zh-HK", "zh-CN")?;
html.convert();
println!("{}", html.to_xml_string()?);
html.restore();
```

## 開發

```bash
cargo fmt --check
cargo test
cargo run --example basic
cargo run --example custom
cargo run --example html
```

更多移植細節請見 `DEVELOPMENT.md`。

## License

MIT

轉換字典源自 [OpenCC](https://github.com/BYVoid/OpenCC)（Apache-2.0）並經過修改，授權見 [LICENSE-OPENCC.txt](https://github.com/doggy8088/opencc-rust/blob/main/LICENSE-OPENCC.txt)。

罕用字對照表取自 Unicode 的 Unihan 資料，授權見 [UNICODE-LICENSE.txt](https://github.com/doggy8088/opencc-rust/blob/main/quality/UNICODE-LICENSE.txt)。

## 台灣詞彙品質改善

`tw2` / `tw2g` / `twp` 的共用詞彙規則、語境限制、測試結果與效能對照，請見 [台灣詞彙品質說明](https://github.com/doggy8088/opencc-rust/blob/main/quality/README.md)。
