use opencc_rust::{Converter, converter};
use std::collections::BTreeMap;

#[test]
fn other_sources_leave_no_simplified_characters() {
    for (from, to, input, expected) in [
        (
            "tw2",
            "t",
            "開發者的開發環境與競品",
            "開發者的開發環境與競品",
        ),
        (
            "tw2",
            "hk",
            "開發者的開發環境與競品",
            "開發者的開發環境與競品",
        ),
        ("twp", "t", "類別範本", "類模板"),
        (
            "twp",
            "cn",
            "發布林姓男子照片，部分布林區塊，流螢光影",
            "发布林姓男子照片，部分布尔区块，流萤光影",
        ),
        (
            "twp",
            "cn",
            "發布林口區公告，開發布林運算",
            "发布林口区公告，开发布尔运算",
        ),
        ("hk", "cn", "螢光筆", "荧光笔"),
        (
            "tw",
            "cn",
            "螢光筆與螢幕，空氣污染，發布",
            "荧光笔与荧幕，空气污染，发布",
        ),
        (
            "twp",
            "cn",
            "宣布林口區動工，螢光筆",
            "宣布林口区动工，荧光笔",
        ),
        (
            "tw2",
            "cn",
            "雇主與濕氣，攀岩，虱目魚",
            "雇主与湿气，攀岩，虱目鱼",
        ),
        (
            "tw",
            "cn",
            "點擊按鈕扣款，旋鈕扣緊，衣服鈕扣掉了",
            "点击按钮扣款，旋钮扣紧，衣服纽扣掉了",
        ),
        (
            "twp",
            "cn",
            "人才回流，匯集，橋梁，拐杖，念書，合家",
            "人才回流，汇集，桥梁，拐杖，念书，合家",
        ),
        ("tw", "cn", "寡占市場，市占率第一", "寡占市场，市占率第一"),
        (
            "tw",
            "cn",
            "頭髮還沒乾，一夜干，樹幹裂開",
            "头发还没干，一夜干，树干裂开",
        ),
        (
            "twp",
            "cn",
            "國際游資湧入，乾海帶，不干我的事",
            "国际游资涌入，干海带，不干我的事",
        ),
        (
            "twp",
            "cn",
            "餘震驚醒，每天都要塗，張震嶽",
            "余震惊醒，每天都要涂，张震岳",
        ),
        (
            "tw",
            "cn",
            "占用、占有、獨占、周邊、周遭、周轉、家具、鏽蝕",
            "占用、占有、独占、周边、周遭、周转、家具、锈蚀",
        ),
        (
            "twp",
            "cn",
            "一起出遊，剩餘兩天，占用周轉金",
            "一起出游，剩余两天，占用周转金",
        ),
        (
            "jp",
            "t",
            "侠と蝉、反乱を放棄、遥かな猪",
            "俠と蟬、叛亂を拋棄、遙かな豬",
        ),
    ] {
        let output = converter(from, to).unwrap().convert(input);
        assert_eq!(output, expected, "{from}→{to}: {input}");
    }
}

#[test]
fn taiwan_quality_and_idempotence_on_every_route() {
    let mut routes: BTreeMap<&str, Converter> = BTreeMap::new();
    for line in include_str!("taiwan-quality.tsv").lines() {
        let [route, input, expected] = line.split('\t').collect::<Vec<_>>()[..] else {
            panic!("expected three columns: {line}");
        };
        let c = routes
            .entry(route)
            .or_insert_with(|| converter("cn", route).unwrap());
        assert_eq!(c.convert(input), expected, "{route}: {input}");
        assert_eq!(
            c.convert(expected),
            expected,
            "idempotence {route}: {expected}"
        );
        if matches!(route, "tw2" | "twp" | "tw2g") {
            assert!(!expected.contains(['賬', '羣']), "{route}: {expected}");
        }
    }
    assert!(
        routes
            .into_keys()
            .eq(["hk", "t", "tw", "tw2", "tw2g", "twp"])
    );
}

#[test]
fn software_phrases_are_converted_for_general_documents() {
    let c = converter("cn", "tw2g").unwrap();
    let mut count = 0;
    for line in include_str!("../quality/tw2g-software.tsv").lines() {
        let (input, expected) = line.split_once('\t').unwrap();
        assert_eq!(c.convert(input), expected, "{input}");
        assert_eq!(c.convert(expected), expected, "idempotence: {expected}");
        count += 1;
    }
    assert_eq!(count, 100);
}
