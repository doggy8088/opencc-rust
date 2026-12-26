//! 逐行轉換標準輸入，供 `tools/corpus` 的評測腳本使用。
//! 用法：`convert_lines FROM TO < input.txt`
use opencc_rust::converter;
use std::io::{self, BufRead, BufWriter, Write};

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let [_, from, to] = args.as_slice() else {
        eprintln!("usage: convert_lines FROM TO < input.txt");
        std::process::exit(2);
    };
    let c = converter(from, to).expect("unknown locale");
    let mut out = BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        writeln!(out, "{}", c.convert(&line.unwrap())).unwrap();
    }
}
