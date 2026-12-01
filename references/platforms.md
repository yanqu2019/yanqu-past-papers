# 通用安装与平台接入

本包采用文件夹 + SKILL.md 格式，不依赖某个聊天平台。它不是所有平台通用的插件接口；导入按钮、压缩包层级和大小上限以目标平台实际要求为准。

## 安装

1. 优先导入通用ZIP。有些平台接受 .skill，它与此处ZIP内容相同；只导入其中一个，避免安装两份。
2. 平台要求目录时解压，把 yanqu-past-papers 文件夹放到该平台配置的 Skills 目录，确保文件夹第一层就是 SKILL.md。
3. 若平台要求ZIP根目录直接为 SKILL.md，进入解压后的技能文件夹，把其中内容重新压缩；不改变资源之间相对路径。
4. 确认平台加载了该技能，可用“用研趣真题帮我找2025年数学一的真题”测试。只有提示词输入、没有技能资源读取能力的平台，不具备本包完整运行条件。

## 能力对应

| 平台能力 | 可实现结果 |
|---|---|
| 能加载SKILL.md并读服务器 PDF 原页 | 可按规则检索、讲解和互动；扫描页需仅返回文字的 OCR 或已核对索引 |
| 另有Python 3.9+执行及附件下载 | 可运行附带检索、状态和PDF脚本 |
| 可写持久目录 | 可保留当前环境的会话状态；跨平台不自动同步 |
| 有联网能力 | 可从研趣服务器取卷，并检索、比对新旧大纲原文 |

复用宿主已经可用的Python环境、依赖、原卷缓存和同版分析；先检查缺少什么，再安装所需项。基础文字与表格PDF主要需要PyMuPDF、ReportLab、Pillow和可用中文字体；复杂公式或SVG排版再检查Matplotlib与svglib。源码配置已有字体时，不为未使用的公式功能安装整套依赖。普通请求完成一次内容核对和生成验收后即交付，只有新修改、失败或明确疑点才追加检查；预览加载排查单独处理，不重复下载试卷、改写分析。

支持Python时，在技能目录执行：

```bash
python -m pip install -r requirements.txt
python scripts/doctor.py
python scripts/library.py fetch --subject math1 --year 2025
python scripts/build_pdf.py --spec "<已核对的文稿 JSON>" --output outputs/示例学习资料.pdf
python scripts/check_pdf.py outputs/示例学习资料.pdf
```

无Python但有平台文件/PDF工具，可照规则使用原生工具。缺少某种能力就如实限定交付，不伪造已生成PDF、已联网或长期记忆。本包不附独立模型与OCR引擎；技能效果还取决于宿主模型是否能读原页并遵守指令。

## 配置与替换

`config.json` 定义生成学习 PDF 所需的字体、Logo、水印、页眉和二维码。可用 `YANQU_CONFIG` 指向外部 JSON 覆盖配置，相对资源路径以技能根目录解析，外部资源请填绝对路径。`YANQU_WORK_DIR` 指定下载缓存与会话工作目录。

普通索卷默认按 [整卷追加流程](combined-paper.md) 交付一份学习 PDF，保留服务器合卷，在末尾附适用分析板块、第1–7天计划和二维码。明确只要原文件或下载链接时交付服务器原件。中间文件在工作目录处理，不作为额外学生附件。用户按年份分别提供时每年一份合并 PDF。仅明确要求题答分开才拆，题目版不加板块及二维码，答案版保留对应分析计划及末页二维码。

## 排版素材

需要生成定制学习 PDF 时，可以通过项目根目录的 `yanqu-resources.json` 配置字体和排版素材。运行脚本时以该项目或其子目录为工作目录。

```json
{
  "font": "资料/字体/NotoSansSC-Regular.ttf",
  "header_template": "资料/品牌/original-header.png",
  "watermark": "资料/品牌/watermark.png",
  "qr": "资料/品牌/group-qr.png"
}
```

路径相对 `yanqu-resources.json` 所在目录，也接受绝对路径。`font` 可指向能用于 ReportLab 的中文 TrueType 字体。复用既有 Noto Sans SC 字体可保持原有排版。没有独立字体文件时使用 PDF 运行库的中文字体和数学符号。`YANQU_CONFIG` 优先于项目配置。执行 `doctor.py` 可查看排版素材和脚本依赖。

## 在线题库接入

公开包内置数学一、英语二和政治 2017–2026 年的 [COS 地址索引](cos-papers.json)。`find` 和 `index` 显示已接入的服务器文件。`fetch --subject math1 --year 2025` 按科目和年份直接匿名获取对应 PDF，政治使用 `fetch --subject politics --year 2025`。首次下载核对文件大小和 SHA-256，之后重用已校验的服务器下载缓存。明确请求只要原卷或链接时，可直接交付索引中的 `source_url`。

自建 HTTPS 题库可通过 `library_base_url` 或 `YANQU_LIBRARY_URL` 覆盖默认取卷来源。以下目录格式用于自建题库。

维护者从拟向授权用户提供的题库与素材目录运行 `python scripts/prepare_catalog.py --papers … --assets … --out …`。脚本按文件名归类，服务器目录支持 `politics`、`english1`、`english2`、`math1`、`math2`、`math3`。每个科目目录有独立的 `catalog.json` 和 `objects/`。素材放在 `branding/`，可提供 `NotoSansSC-Regular.ttf`、`original-header.png`、`watermark.png`、`group-qr.png`、`logo.png`。二维码形态由 `qr_is_placeholder` 配置声明。

`YANQU_LIBRARY_URL` 配置总入口。`fetch --subject english2 --year 2025` 只读取 `english2/catalog.json`，再请求该目录下匹配的 `objects/<sha256>.pdf`。目录中的 `papers` 记录科目、年份、题答类型、名称、大小及 SHA-256。`branding/catalog.json` 的 `assets` 按素材键记录大小和 SHA-256，生成 PDF 且本地缺少素材时才读取。文件核验后进入本地缓存。科目或素材目录返回 404 时兼容旧版总目录。服务器更新时先上传对象，再更新对应目录文件。

公开服务只发布拟供匿名获取的目录及文件。若使用私有 COS 作为源站，由服务器读取 COS 后返回文件，凭证仅由服务端使用。自建的私有 HTTPS 题库仍可通过 `YANQU_LIBRARY_USER` 和 `YANQU_LIBRARY_PASSWORD` 应答 Basic Authentication 挑战，部署方式见公开源码包根目录的 `deploy-private-library.md`。
