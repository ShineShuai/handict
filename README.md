# handict

自建汉字字典网页：限速抓取 → 缓存页面 → 解析 → 静态 JSON。需 Python ≥3.9。
抓取通晓页面另需第三方 `txcx.py`（提供 `get_hanzi_page`、`UA`），放在仓库根目录，依赖按其说明安装。

## 使用
纯静态网页（`web/`）。数据存在你选的本地文件夹，需桌面版 Chrome 或 Edge。
```bash
python3 serve.py                         # 本地打开 http://localhost:8000，可下载单字
python3 -m unittest                      # 自测（含 testdata 黄金样本；有 node 时也测 JS）
```
- 部署：推送到 GitHub，Settings → Pages → Source 选 “GitHub Actions”。
- 设置里选数据文件夹；已有数据：把 `web/data` 复制到别处再选它。
- 导入：设置里“导入网页”，或直接拖入、粘贴字页。
- 数据文件夹有改动（如 `fetch.py`、`export.py` 写入）时网页自动重新读取。
- 设置里可调自动刷新：实时、最多每 10 秒或 1 分钟一次、关闭（关闭后不监视文件夹）。
- 筛选项随所选来源变化：该来源没有数据的项目会隐藏（如开源数据没有五行、吉凶、常用度）；
  “全部”下只有部分来源支持的项目会注明。总笔画可多选。
- 常用度是通晓页面的标签；字级按规范编号分一、二、三级，两个来源通用。
- 下载单字：词条页对缺少该字的来源显示下载按钮（沿用抓取间隔），由本机的 `serve.py` 抓取。
  - 本地版：`python3 serve.py`，打开 http://localhost:8000 即可。
  - GitHub Pages 版：`python3 serve.py --allow-origin https://<名字>.github.io`，
    再到“设置 → 下载助手”点“连接”，浏览器询问访问本机应用时点允许（Chrome、Edge）。
  - `serve.py` 只监听本机。同一 `<名字>.github.io` 下的所有项目同属一个来源，都能使用它。
  - 下载按钮的背景就是进度条：等待间隔和开源数据包下载是真实进度，单页下载按估计时间走。
    若 `txcx.get_hanzi_page` 有关键字参数 `on_progress(已收字节, 总字节或 None)`，
    就按字节显示；没有这个参数也能照常使用。
- 浏览器扩展（`extension/`，Chrome、Edge）：不用终端，适合 GitHub Pages 版；只下载通晓页面。
  1. 打开 `chrome://extensions`，开“开发者模式”，点“加载已解压的扩展程序”，选 `extension` 文件夹。
  2. 打开汉字字典网页，点工具栏里的扩展图标，点“在此站点启用”（只对这个网站生效，可随时停用）。
  3. 词条页的下载按钮即走扩展；同时有 `serve.py` 时，通晓页面优先用扩展。
  - 扩展带着浏览器自己的会话访问通晓；遇到“安全验证”，先在该浏览器里打开
    zidian.txcx.com 通过验证。间隔与 `fetch.py` 一样随机 10–20 秒（`extension/pacing.js`）。
  - 取页方式在 `extension/txcx.js`（照官网搜索框的做法）；官网改版时只改这个文件。

## 抓取
```bash
python3 fetch.py 朗明                 # 指定的字，已收录的跳过
python3 fetch.py -n 20                # 随机 20 个未收录的通用规范汉字
python3 fetch.py --common             # 全部通用规范汉字（默认开源数据）
python3 fetch.py page.html page.txt   # 导入浏览器保存或复制的字页（- = 标准输入）
python3 fetch.py --refresh 朗         # 重新下载已收录的字；配 -n N 则随机抽查 N 个已收录字
python3 export.py                     # 解析器改动后：用缓存重新解析并合并
python3 export.py --dry-run           # 只报告将要发生的变化
python3 export.py --rebuild           # 只用缓存重建；会丢数据时拒绝，旧数据留作备份
```
- `--source txcx|open`：数据来源，默认 `txcx`（`--common` 默认 `open`）。
- `--out DIR`：数据文件夹，默认 `web/data`；可直接指向网页里选的文件夹。
- `--delay 秒`、`--max-delay 秒`：官网请求间隔在两者之间按正态分布随机
  （均值为中点，σ = 范围/6，超出重抽）。默认 10–20，最短 5；`--max-delay` 默认为 `--delay` 的 2 倍。
- 写入后会报告该数据来源的总字数。
- txcx 每下载一字立即写入；开源数据在运行结束时写入（出错或 Ctrl-C 也会写入）。
  合并从不删除记录。
- 覆盖规则（命令行与网页相同）：新记录缺核心字段（拼音、部首、笔画；通晓页面还需释义）、
  版本较旧、下载时间较早、或会清空已有字段时跳过并报告。`--force`（网页为确认框）可强制写入。
- 每条记录带 `schema`（记录格式版本）和 `fetched_at`（下载时间，UTC）；没有时间的旧记录视为最旧。
- 连续 3 个下载页缺核心字段即停止（多半是官网改版）。
- 黄金样本：网页另存为 HTML 放进 `testdata/`，运行 `python3 test_golden.py --update`，人工核对 `.json`。
- 新增来源：在 `fetch.py` 的 `FETCHERS`、`web/app.js` 的 `SOURCES`、`web/store.js` 的 `STORES` 中登记。

## 文件
- `cache/`：原始页面（gzip；空文件 = 官网无此字）与开源数据。已缓存的字不再请求。
- `web/data/<txcx|open>/`：`index.json`、`text.json`、`meta.json`、`c/<码点÷256>.json`。

## 可从开源数据获得的字段（减少抓取或用于校对）
| 字段 | 来源 |
|---|---|
| 区码、电码、规范编号、仓颉、四角、粤语、英文、部首、笔画、繁异体 | Unihan |
| 五笔 | rime/rime-wubi |
| 笔顺编号 | rime/rime-stroke |
| 结构、部件 | cjkvi/cjkvi-ids |
| 广韵反切 | nk2028/tshet-uinh-data |

## 查询语法
空格=并且，`|`=或者，前缀 `-`=排除，`*`=通配，数值支持范围 `5-8`、`5-`、`-8`。
```
五行:火 笔画:5-8 部首:辶|氵 -吉凶:凶
py:zh*ng 笔顺:134* 结构:包围 义:到达
```
字段名可用中文或英文，见 `web/query.js`。
