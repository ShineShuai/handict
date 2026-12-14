# handict

自建汉字字典网页：限速抓取 → 缓存页面 → 解析 → 静态 JSON。仅需 Python ≥3.9。

## 使用
纯静态网页（`web/`），无后端。数据存在你选的本地文件夹，需桌面版 Chrome 或 Edge。
```bash
python3 -m http.server -d web            # 本地预览 http://localhost:8000
python3 -m unittest                      # Python 解析器自测
```
- 部署：推送到 GitHub，Settings → Pages → Source 选 “GitHub Actions”。
- 设置里选数据文件夹；已有数据：把 `web/data` 复制到别处再选它。
- 导入：设置里“导入网页”，或直接拖入、粘贴字页。

## 文件
- `cache/`：原始页面（gzip）与 `queue.json`。解析器改动后无需重新下载。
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
