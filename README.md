# Superstorm Skills

独立安装的 Codex 小工具。每个目录都有可直接运行的示例。

Install one skill at a time, or run its Python helper without Codex.

| Skill | 适合什么工作 · Use case | 环境 · Requires |
| --- | --- | --- |
| [供应商报价单对比 · Supplier Quote Diff](skills/supplier-quote-diff/SKILL.md) | 按货号核对两版 CSV，找出涨跌价、缺项和疑点。Compare two price lists by SKU and flag rows that need review. | Python 3.11+ · standard library |

## 试一试 · Try the example

供应商打乱了行序，调换了单价列的位置，还把茶叶从整盒报价改成了按袋报价。哪些商品真的降价了？

Download the repository or clone it. Run the sample from the repository root. The two [old](skills/supplier-quote-diff/examples/old.csv) and [new](skills/supplier-quote-diff/examples/new.csv) quotes are synthetic.

```sh
cd skills/supplier-quote-diff
python scripts/compare_quotes.py examples/old.csv examples/new.csv --html review.html
```

打开生成的 `review.html`，按行号回到原表核对。命令同步输出 JSON。再次运行请选新文件名，已有报告不会被覆盖。

Open the local report in your browser. The command also prints JSON. Pick a fresh filename on each run.

| 货号 · SKU | 旧价 · Old | 新价 · New | 结果 · Result |
| --- | ---: | ---: | --- |
| `0012` | 9.50 | 8.55 | 降价 10% · 10% lower |
| `12` | 11.00 | 11.00 | 价格不变 · unchanged |
| MUG | 8.00 | 8.20 | 涨价 2.50% · 2.50% higher |
| LABEL | 0.00 | 0.20 | 增加 0.20，旧价为零 · no percentage |
| TEA | 20.00 / box | 2.00 / bag | 计价单位变化 · review unit |
| CLIP | 12.50 CNY | 2.00 USD | 币种变化 · review currency |
| CORD | 6.20 / 6.50 | 6.30 | 旧表第 8、9 行重号 · duplicate ID |
| TRAY | — | 5.00 | 仅新表 · new only |
| INK | 1.20 | — | 仅旧表 · old only |

## 换成自己的报价单 · Compare your files

以旧表、新表为序提供两个 CSV。表头默认使用 `sku` 和 `price`，可指定列名。导出前将货号按文本保留，避免丢失前导零。币种、计价单位和包装需要一致，税率或起订量等额外条件可用 `--check` 指定。

```sh
python scripts/compare_quotes.py old.csv new.csv --sku 货号 --price 单价 --check 税率 --html quotes.html
```

Each distinct SKU is compared once. Empty IDs and repeated codes need manual review. Confirm that both exports use the same currency, unit, pack and tax basis. Check the matching columns listed in the report. Use `--check` for other terms. Prices use a decimal point without thousands separators. See [usage and limits](skills/supplier-quote-diff/SKILL.md) for encodings and column options.

脚本在本地运行，报告含货号和报价，请妥善保管。The checker makes no network requests. Keep the JSON and HTML private when working with real quotes.

## 在 Codex 中使用 · Install one skill

把 [`supplier-quote-diff`](skills/supplier-quote-diff) 整个目录复制到个人 skills 目录，例如 `~/.codex/skills/supplier-quote-diff`，保留脚本和示例。也可以给 Codex 发送下面的请求。

> 请从 GitHub 仓库 huanghe0932-rgb/superstorm-skills 安装 skills/supplier-quote-diff。

Once installed, try this prompt with your two files.

> Use `$supplier-quote-diff` to compare old.csv and new.csv. List price changes separately from duplicate SKUs or changed units, then create a local HTML report.

## Tests

From the repository root run `python -B -m unittest discover -s tests -v`. Only synthetic fixtures are used.

[MIT License](LICENSE) · Developed with Codex.
