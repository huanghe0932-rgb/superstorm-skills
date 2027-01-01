# Superstorm Skills

独立安装的 Codex 小工具。每个目录都有可直接运行的示例。

Install one skill at a time, or run its Python helper without Codex.

| Skill | 适合什么工作 · Use case | 环境 · Requires |
| --- | --- | --- |
| [ZIP 文件名交付检查 · ZIP Name Check](skills/zip-name-check/SKILL.md) | 不解压就能检查重名、保留名和路径长度。Check a ZIP or filename list for collisions and Windows naming issues. | Python 3.11+ · standard library |
| [录音长静音检查 · WAV Silence Map](skills/wav-silence-map/SKILL.md) | 找出整段停顿和单个麦克风的安静区间，导出 Audacity 标签。Locate long pauses across all channels or one mic in a PCM WAV. | Python 3.11+ · standard library |
| [跨时区周会排期 · Meeting Overlap](skills/meeting-overlap/SKILL.md) | 找到每周都可行的时间，标出夏令时引起的变化。Find recurring meeting times across time zones, shifts and days off. | Python 3.11+ · IANA time zone data |
| [CSV 标签纸排版 · CSV Label Sheet](skills/csv-label-sheet/SKILL.md) | 按份数生成可打印标签和校准页，首张可跳过已用格。Print variable quantities on pre-cut sheets, skipping used positions. | Python 3.11+ · Chrome / Edge |
| [客户选片拣原片 · Photo Pick Copy](skills/photo-pick-copy/SKILL.md) | 按选片清单或 JPEG 文件夹拣出 RAW，核清重名后保留卡目录复制，可带 XMP。Copy selected RAW photos and optional sidecars from a JPEG shortlist. | Python 3.11+ · standard library |
| [PPT 演示前检查 · PowerPoint Media Check](skills/pptx-media-check/SKILL.md) | 换电脑前按页码和对象定位缺失的音视频、原机路径和网络依赖。Locate missing or linked audio and video by slide. | Python 3.11+ · standard library |
| [剪辑工程交接检查 · Timeline Media Check](skills/timeline-media-check/SKILL.md) | 用剪辑 XML 对照交付目录，定位缺件及多张卡的同名素材。Check Premiere's Final Cut Pro 7 XML export against a media folder. | Python 3.11+ · standard library |
| [Shopify 翻译回填核对 · Shopify Translation Check](skills/shopify-translation-check/SKILL.md) | 合查多份译稿，按语言和市场找漏译、冲突与术语差异。Check returned translation CSVs against the original and optional glossary. | Python 3.11+ · standard library |
| [供应商报价单对比 · Supplier Quote Diff](skills/supplier-quote-diff/SKILL.md) | 按货号核对两版 CSV，找出涨跌价、缺项和疑点。Compare two price lists by SKU and flag rows that need review. | Python 3.11+ · standard library |

## 试一试 · Try the examples

每组命令都从仓库根目录开始，任选一组。打开生成的 HTML 查看结果。脚本同时输出 JSON，只读源文件，不上传资料。再次运行请选新的示例目录名和输出文件名。输出可能包含商品信息、原始路径、报价或译文，请留在本地。

Run each block separately from the repository root. All fixtures are synthetic. Each script runs offline, prints JSON and can create a local HTML report. Choose fresh paths each time.

### 客户解压后，两份封面会重名吗？ · ZIP Name Check

```sh
cd skills/zip-name-check
python scripts/check_names.py --manifest examples/delivery.json --max-path 60 --html review.html
```

[示例清单](skills/zip-name-check/examples/delivery.json) 有 9 条路径，5 个问题涉及 8 条。第 1、2 条封面只差大小写，第 4、5 条的 Café 看起来相同，重音的写法却不同。报告用序号区分它们。示例把长度上限调到 60，返回码 1 表示有内容需要复核。

For a real ZIP run `python scripts/check_names.py delivery.zip --html check.html` from the same folder. Add `--destination` with a full Windows folder to include that prefix in the default 259-unit budget. Exit 1 means review the findings. The tool checks names without extracting files or checking their contents.

> 用 `$zip-name-check` 检查交付.zip，按条目序号列出可能互相覆盖的文件，保留原包，生成本地报告。

![示例中两组文件名冲突及其他复核项 · ZIP filename review](docs/zip-name-check.png)

### 双麦采访里，哪几段两边都安静？ · WAV Silence Map

```sh
cd skills/wav-silence-map
python examples/make_demo.py demo.wav
python scripts/map_silence.py demo.wav --html review.html --labels both.txt
python scripts/map_silence.py demo.wav --channel 1 --labels left.txt
```

这段 10 秒的合成立体声里，两边同时安静至少 1 秒的区间有 3 段，共 4.2 秒。只查左声道会多出 2.2–3.6 秒，此时右边还有声音。用 Audacity 从零点打开同一段 WAV，导入 `both.txt` 作为标签，逐段听过再决定怎么剪。

![离线听审清单，显示三处共同停顿和提前一秒的试听位置。Three quiet intervals and their review start times.](docs/wav-silence-map.png)

Use an integer PCM WAV and keep the original unchanged. The default marks intervals lasting at least 1 second with every selected sample at or below −45 dBFS. The 400 ms gap is skipped. Import the TXT as Audacity labels on the same timeline. [Thresholds and limits](skills/wav-silence-map/SKILL.md).

> 用 `$wav-silence-map` 找出采访里两个声道都安静至少一秒的地方，给我一份离线听审清单和 Audacity 区间标签，再单独核对右声道。保留原录音。

### 欧美换夏令时的日期不同，周会几点开？ · Meeting Overlap

伦敦、纽约和上海要连续五个周一开一小时会。按各地给出的可用时段，每半小时试一个开始时间，五周都能开会的只有伦敦时间 14:00。纽约先是 09:00，中间三周是 10:00，最后一周回到 09:00。上海最后一周从 22:00 提前到 21:00。

```sh
cd skills/meeting-overlap
python scripts/meeting_overlap.py examples/team.json --html review.html
```

![五周的可选时间和当地钟点变化 · Local times across five Mondays](docs/meeting-overlap.png)

按[示例](skills/meeting-overlap/examples/team.json)填写每个人的时区、工作日、可用时段和休假日期。第一人的当地时间固定。支持夜班、午休和跨日，设 `weeks` 为 1 可查单日。缺少系统时区数据时需安装 [tzdata](https://pypi.org/project/tzdata/)。仅按给定条件计算，不读取日历或发送邀请。

The first person sets the anchor time zone. Each date uses its own UTC offset. The report shows fixed starts and weekly alternatives, even if the series has no shared start. Use a Python environment with a system time zone database or the `tzdata` package.

> 用 `$meeting-overlap` 按伦敦时间找接下来五个周一都能开会的时段，标出纽约和上海哪几次需要改闹钟。

### 三格已经用过，剩下的标签怎么排？ · CSV Label Sheet

```sh
cd skills/csv-label-sheet
python scripts/label_sheet.py examples/a4.json proof.html --proof
python scripts/label_sheet.py examples/a4.json labels.html --csv examples/items.csv
```

[示例清单](skills/csv-label-sheet/examples/items.csv)按每种文具的份数排出 22 枚标签。首张 21 格跳过第 1、2、5 格后排入 18 枚，第二张从第 1 格开始排剩下的 4 枚。先用普通纸按 100% 打印编号校准页，核对实际标签尺寸和间距。使用余纸前请确认打印机和标签纸允许再次进纸。

Adapt the [sample layout](skills/csv-label-sheet/examples/a4.json) to your stock. Open the local HTML in Chrome or Edge with JavaScript enabled to check text fit. The proof contains only positions. [Layout and print settings](skills/csv-label-sheet/SKILL.md)

![首张跳过三个已用格，第一枚标签落在第 3 格。The first label starts at slot 3.](docs/csv-label-sheet.png)

> 用 `$csv-label-sheet` 按清单里的份数排版。第一张的第 1、2、5 格已用，先生成校准页，再输出商品标签。

### 客户选了 IMG_0001，两张卡里都有怎么办？ · Photo Pick Copy

```sh
cd skills/photo-pick-copy
python examples/make_demo.py demo
python scripts/pick_photos.py demo/picks.txt demo/RAW --with-xmp --html review.html
```

打开 `review.html` 看两张卡的候选路径。5 条选片里有 2 条唯一匹配、1 条重名、1 条缺片、1 条重复选择。也可以把 `demo/picks.txt` 换成选中样片文件夹 `demo/Shortlist`。只读预览按完整文件名主体匹配，保留前导零。

![选片报告示例，第一行列出两张卡里的同名文件，第五行提示缺片。Two cameras share IMG_0001 and IMG_0099 is missing.](docs/photo-pick-copy.png)

在这个模拟案例中，客户确认选择 B 卡，并撤回了缺少的那一张。用已确认的清单复制到全新目录，得到 3 个 RAW 和 2 个 XMP 占位文件。真实选片需要按自己的核对结果准备清单。

```sh
python scripts/pick_photos.py demo/resolved.txt demo/RAW --with-xmp --copy-to Selected
```

Preview a UTF-8 list or a folder of chosen JPEGs. Missing or ambiguous picks block the entire copy. The copy command uses a resolved list and verifies the file contents. The example uses text placeholders. See [matching rules and limits](skills/photo-pick-copy/SKILL.md).

> 用 `$photo-pick-copy` 对照客户选中的 JPEG 和两张卡的 RAW，先列出缺片和同名候选，确认后把原片及 XMP 复制到新文件夹。

### PPT 到现场还找得到视频吗？ · PowerPoint

```sh
cd skills/pptx-media-check
python examples/make_demo.py demo
python scripts/check_pptx.py demo --html review.html
```

第 3 页缺少 `missing.wav`。第 4 至 6 页依次引用交付目录外、本机和网络上的文件。换成自己的 `.pptx` 或交付文件夹后，按报告补齐文件，再到演示机试播。示例为结构测试，媒体是占位文件。

> 用 `$pptx-media-check` 检查会议交付文件夹，列出要补的文件、页码和对象名。

### 两张卡都有 C0001.MP4，该交哪一份？ · Timeline

```sh
cd skills/timeline-media-check
python examples/make_demo.py demo-media
python scripts/check_timeline.py examples/timeline.xml demo-media --html review.html
```

V1 上有两段素材需要对照卡号，A1 缺少 `采访.wav`。支持从 Premiere 导出的 Final Cut Pro 7 XML（`xmeml`）。原生工程和新版 FCPXML 暂不支持。候选只用于人工复核，脚本不会重连素材。

> 用 `$timeline-media-check` 对照转交的 XML 和素材目录，按轨道和帧范围标出缺件和同名冲突。

### 两份译稿能直接交给运营吗？ · Shopify

```sh
cd skills/shopify-translation-check
python scripts/check_translations.py examples/original.csv examples/return-a.csv examples/return-b.csv --glossary examples/terms.csv --html review.html
```

原表 7 行中有 2 行通过，漏行、空译、冲突、原文改动和术语不符各 1 行。法语原表缺少选项名称，需另行确认导出范围。请使用 Shopify 翻译 CSV。脚本不连接店铺，译文含义仍需人工确认。

> 用 `$shopify-translation-check` 对照原表、术语表和两份回稿，给我需要返工的文件名和行号。

### 供应商报价怎么变了？ · Supplier quotes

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

#### 换成自己的报价单 · Compare your files

以旧表、新表为序提供两个 CSV。表头默认使用 `sku` 和 `price`，可指定列名。导出前将货号按文本保留，避免丢失前导零。币种、计价单位和包装需要一致，税率或起订量等额外条件可用 `--check` 指定。

```sh
python scripts/compare_quotes.py old.csv new.csv --sku 货号 --price 单价 --check 税率 --html quotes.html
```

Each distinct SKU is compared once. Empty IDs and repeated codes need manual review. Confirm that both exports use the same currency, unit, pack and tax basis. Check the matching columns listed in the report. Use `--check` for other terms. Prices use a decimal point without thousands separators. See [usage and limits](skills/supplier-quote-diff/SKILL.md) for encodings and column options.

脚本在本地运行，报告含货号和报价，请妥善保管。The checker makes no network requests. Keep the JSON and HTML private when working with real quotes.

## 在 Codex 中使用 · Install one skill

从 [skills](skills) 里挑选一个完整目录，复制到个人 skills 目录，例如 `~/.codex/skills/pptx-media-check`，保留脚本和示例。也可以给 Codex 发送下面的请求，将末尾的目录名换成所需技能。

> 请从 GitHub 仓库 huanghe0932-rgb/superstorm-skills 安装 skills/supplier-quote-diff。

Copy the selected folder into `~/.codex/skills/`, keeping its name and contents. For the quote example, try this prompt with your two files.

> Use `$supplier-quote-diff` to compare old.csv and new.csv. List price changes separately from duplicate SKUs or changed units, then create a local HTML report.

## Tests

From the repository root run `python -B -m unittest discover -s tests -v`. Only synthetic fixtures are used.

[MIT License](LICENSE) · Developed with Codex.
