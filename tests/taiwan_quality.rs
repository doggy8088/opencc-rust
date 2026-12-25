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

#[test]
fn traditional_output_respects_word_boundaries() {
    let c = converter("cn", "tw").unwrap();
    for (input, expected) in [
        (
            "后来他还在村里办过学校，向村里的人借钱",
            "後來他還在村裡辦過學校，向村裡的人借錢",
        ),
        (
            "村里长、村里干事、村里办公处、村里活动中心、各村里",
            "村里長、村里幹事、村里辦公處、村里活動中心、各村里",
        ),
        (
            "村里長、村里幹事、村里辦公處、村里活動中心、各村里",
            "村里長、村里幹事、村里辦公處、村里活動中心、各村里",
        ),
        (
            "不是只有我，还是只是说说，但是只要你来",
            "不是只有我，還是只是說說，但是只要你來",
        ),
        (
            "不是只有我，還是只是說說，但是只要你來",
            "不是只有我，還是只是說說，但是只要你來",
        ),
        (
            "这是只猫，那是只小狗，他是只老虎",
            "這是隻貓，那是隻小狗，他是隻老虎",
        ),
        (
            "被发明、被发表、不断发展、学生发言、医生发现、成长发育、一直发生",
            "被發明、被發表、不斷發展、學生發言、醫生發現、成長發育、一直發生",
        ),
        (
            "更复杂、不复杂、自行复制、不复存在、恢复原状",
            "更複雜、不複雜、自行複製、不復存在、恢復原狀",
        ),
        (
            "請舉手表示，歌手表演，海水表面，看表演，手錶、水錶",
            "請舉手表示，歌手表演，海水表面，看表演，手錶、水錶",
        ),
        (
            "觀念的衝突、紀念的意義、紀念了他",
            "觀念的衝突、紀念的意義、紀念了他",
        ),
        (
            "更加注重、更加注意、备加注解",
            "更加注重、更加注意、備加註解",
        ),
        (
            "30天后、三天后、飓风后、眼球后面、美元后、皇天后土",
            "30天後、三天後、颶風後、眼球後面、美元後、皇天后土",
        ),
        (
            "学家具有创意，专家具备能力，家具体积",
            "學家具有創意，專家具備能力，家具體積",
        ),
        (
            "托爾斯泰、烏托邦、游擊隊、東征、岩層、咸豐、濃郁、張三丰",
            "托爾斯泰、烏托邦、游擊隊、東征、岩層、咸豐、濃郁、張三丰",
        ),
    ] {
        let once = c.convert(input);
        assert_eq!(once, expected, "{input}");
        assert_eq!(c.convert(&once), expected, "{input}");
    }
}

#[test]
fn table_and_watch_are_distinguished_on_every_traditional_route() {
    for locale in ["t", "tw", "hk"] {
        let c = converter("cn", locale).unwrap();
        for (input, expected) in [
            (
                "显示表单、对表格、喜欢表演、毫秒表示、密码表",
                "顯示表單、對表格、喜歡表演、毫秒表示、密碼表",
            ),
            (
                "显示手表、电子表、手表带、转速表达到、制表匠",
                "顯示手錶、電子錶、手錶帶、轉速錶達到、製錶匠",
            ),
        ] {
            let once = c.convert(input);
            assert_eq!(once, expected, "{locale}: {input}");
            assert_eq!(c.convert(&once), expected, "{locale}: {input}");
        }
    }
}
