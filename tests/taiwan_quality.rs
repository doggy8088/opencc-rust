use opencc_rust::converter;

#[test]
fn taiwan_quality_and_idempotence() {
    for locale in ["tw2", "twp"] {
        let c = converter("cn", locale).unwrap();
        for line in include_str!("taiwan-quality.tsv").lines() {
            let parts: Vec<_> = line.split('\t').collect();
            if parts[0] != "both" && parts[0] != locale {
                continue;
            }
            let (input, expected) = (parts[1], parts[2]);
            assert_eq!(c.convert(input), expected, "{locale}: {input}");
            assert_eq!(
                c.convert(expected),
                expected,
                "idempotence {locale}: {expected}"
            );
            assert!(!expected.contains(['賬', '羣']));
        }
    }
}

#[test]
fn traditional_output_preserves_particles_and_converts_lexical_liao() {
    let c = converter("cn", "tw").unwrap();
    for (input, expected) in [
        ("发明了一个", "發明了一個"),
        ("發明了一个程式语言", "發明了一個程式語言"),
        (
            "声明了、聲明了、说明了、證明了",
            "聲明了、聲明了、說明了、證明了",
        ),
        ("誰发明了望远镜？", "誰發明了望遠鏡？"),
        ("說明了如何了解決策", "說明了如何瞭解決策"),
        (
            "簡單明了、清楚明了、一目了然、了望台",
            "簡單明瞭、清楚明瞭、一目瞭然、瞭望臺",
        ),
    ] {
        let once = c.convert(input);
        assert_eq!(once, expected, "{input}");
        assert_eq!(c.convert(&once), expected, "{input}");
    }
}
