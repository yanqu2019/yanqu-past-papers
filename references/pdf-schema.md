# build_pdf.py 输入

完整可执行样例见 example-pack.json。所有资源路径相对技能根目录解析，--spec/--output 则按调用者当前目录解析，调用时最好传绝对路径。Python最低3.9。

服务器已有题答合卷时使用 [整卷追加输入](combined-paper.md#脚本输入)。其题答直接来自 combined_source，以下原页观察、遮盖与重排字段仅适用于其他模式。

顶层字段：

| 字段 | 含义 |
|---|---|
| title、label | 文档标题及真实“2025年政治”等右上标签 |
| kind | combined_paper、practice、full_paper、wrongbook、answers_only、questions_only、plan、syllabus |
| combined_source | kind=combined_paper 时填入 fetch 返回的合卷记录，需要 kind=combined、file 和 sha256。此模式只附 modules，不另传题答重排字段。 |
| analysis_format | 合卷追加填 grounded。新做专题、单题及其他有原题证据的学习包填 evidence，每个分析模块至少一个 finding。早期结构仍可读取。 |
| analysis_scope | single、topic、full_paper；整卷不可降级成单题深度 |
| detail_level | 默认detailed；只有明确索要摘要才设summary，另附summary_request原话 |
| coverage | 真题学习PDF必填对象：reviewed_scope、unreviewed_scope、gaps、count_basis 四个非空字符串，反映本任务实际核查范围；无项目时写明“本次核查范围内未发现”及适用范围，未检查不称无缺口。 |
| intro | 可选的范围与口径说明 |
| include_answers | 默认true；false时不输出答案/解析，仍生成七个通用板块；政治加时政、数学不加、英语按具体真题关联判断；全部文字不得直接或间接泄题 |
| sources | 实际题答文件，形如 {"file":"/服务器下载缓存/原卷.pdf","sha256":"本次取卷返回的 SHA-256","pages":[1,2]}，页码从1开始。复用摘录坐标或采用 evidence 格式时都填写指纹。 |
| questions、answers、explanations | 各自的内容块数组，题答内容需先人工/模型核对原页 |
| modules | 分析对象数组，每项有id和blocks；hotspots另需relevance |
| full_paper_inventory | full_paper 和整卷的 questions_only 必填。独立逐页核验后填写 {"reviewed":true,"question_pages":[{"file":"/服务器下载缓存/原卷.pdf","pages":[1,2,3]}]}，按来源顺序列出全部题目页，必须包括原始封面和考生须知；题答合卷可排除经核验的纯答案页；仅在实际阅读核验后标记reviewed。 |
| native_question_pages | 整卷原页列表：file、pages、watermark（preserve或add）、必填header_reviewed=true、mask_top_pt及逐页header_observations；必填footer_reviewed=true及mask_bottom_pt（逐页视觉核验后的安全值，无旧页码才可为0） |
| state_session、question_ids | kind=wrongbook时必需，逐题核对该会话当前错误记录与实际文稿一致 |

modules 的id依次为 repetition、textbook、hotspots（政治必须、数学禁止、英语按实际关联判断）、chapters、memory、application、traps、weekly_plan；脚本按此顺序编号。除明确题答拆分的questions_only题目版不附modules外，其余学习包的七个通用板块不可省略。该专用脚本服务于学习包；其他不适合七模块的独立文档可使用平台原生工具，不应硬塞假内容以通过校验。

数学的 memory 对应第四模块，标题不变。按证据组织占比与判定依据、重难点公式、重点题型和代表题推导。公式可用 equation 块，题型对照可用 table 块，表后补充原题的具体推导与结果。不得输出卡片制作、间隔安排、提取测试三个已删除的小节或同义内容。具体内容和题源边界见 analysis-depth.md。

块格式：

- {"type":"p","text":"正文"}，纯文字自动转义，无任意HTML。正文和表格里的常见上下标（如 aₙ、αᵀβ、Aⁿ、a_{2n-1}）由脚本排版；复杂公式使用 equation 块。
- {"type":"h","text":"小标题"}。
- {"type":"finding","conclusion":"本卷具体结论","evidence":"题号和实际题设、原文或统计依据","reasoning":"必要推导、成立条件或具体辨析","source_pages":[2,4]}。合卷追加的页码以原 PDF 为准，脚本核对页数范围并在证据后排出页码。
- evidence 格式在 finding 中用 `"source_refs":[{"source":1,"page":4,"questions":[17]}]` 替代 `source_pages`。`source` 是 `sources` 中从 1 开始的序号。脚本核对来源、指纹与页码，题号和推导内容仍按原题核对。正文写清跨年比较中每条依据的年份与题号。
- {"type":"equation","latex":"\\int_0^1 x^2\\,dx=\\frac{1}{3}"}，使用Matplotlib支持的数学语法。
- {"type":"table","rows":[["列1","列2"],["内容","内容"]],"widths":[200,299]}；宽度为PDF点，总宽不超过499，首行为重复表头。
- {"type":"pagebreak"}。

## 原题摘录

专题、单题和错题集可直接排版已核对的文字与公式。需精确保留原题图表、选项或复杂公式时，在 questions 等内容块中使用 source_clip。指定已实际核对的完整题干、条件、选项、图表或同组材料。跨页内容按原序传多个片段，英语共享阅读材料必须完整。

`{"type":"source_clip","file":"<fetch 返回的 file>","segments":[{"page":2,"rect":[54,173,541,329]}]}`

- file 和所有页号须列在 sources。page 是从1开始的 PDF 页号。rect 是以原页左上角为原点的 PDF 点坐标 `[左,上,右,下]`。逐段核对四边，底边设在最后一行正文与原页脚地址之间的留白。保留末行、公式、选项和图注的完整字形。脚本可识别原卷底部的「总部地址」并调整裁剪位置；扫描页的页脚和正文边界仍需看原图核对。
- 新页中，将整个原文、题组或解析摘录在正文区水平居中，等比缩放，保留原卷内部段落的对齐方式。页眉和页脚按研趣新页样式独立生成，旧地址与页码留在原卷。
- 专题标题与首段题块排在同一页。英语阅读合集优先保持接近原卷的正文宽度，长文章和选项只在行间留白处拆开后自然接续。英语阅读专题的 `source_clip` 可写 `"layout":"reading"`，逐题索引默认添加。图表区域保持完整，确实无法分割的区域才等比缩小。专题的讲解、分析模块及七天计划连续排版，除题答分界外按页面可用空间分页。仅用户明确指定分页时手动加 pagebreak。
- 脚本对标记为独立分页水印的源页，先在临时副本分离该对象，再渲染指定片段。原卷文件、原题文字与图表保持原样。新排版页统一加一枚完整水印。
- 如果源页没有可分离的标记，只在实际看到该矩形完全没有水印时，在对应片段填 `verified_unwatermarked: true`。水印与题面已压成一张图时，按核对后的原题重新排文字与公式，图表采用已核对的无残留摘图。确实无法安全转排时，只有整页符合本次选题和题答可见范围才保留整页，否则说明具体缺口。保留原始整页时只使用其原水印。原卷截图与含水印碎片的图片仅供核对。
- 用文字和片段位置检查题块左右留白是否均衡、首末行和选项是否完整，以及裁剪边界是否避开原地址和旧页码。学生会话使用结构检查，最终交付 PDF。

## 深度与7天计划

题答合卷按 [整卷追加流程](combined-paper.md) 给直接可核对的结果，单个分析模块至少有两个实质内容块。其他模式的分析模块至少有4个实质h小节和5个有效正文块。具体有效正文下限见 depth-policy.json，标题、空白、标点、元数据和表头不算正文。

weekly_plan 只用 days 数组写第1—7天，day必须按1到7排序，详细版与摘要版均不可缺天、重复、乱序或添加第8天。每项含 day、duration、actions（具体动作字符串列表）、output、check；任务中标清真实题源或知识范围。没有预算时把建议用时与可调整标记写入每天的 duration。不要写 blocks 前言或结语；为兼容旧输入，生成器会忽略 weekly_plan.blocks，仅将 days 排入PDF。计划字数仅计算这七天的实际方案，不用其他说明凑字数。参考 example-pack.json。

生成前可运行 python scripts/analysis_depth.py --spec references/example-pack.json。失败后补充真实结果、原题证据和必要推导，不得靠重复内容过检。真正的摘要请求需记录 summary_request；上下文或输出预算不足不算用户要摘要。

计划按天整体排版，避免把某一天的任务、产出和验收拆在不同页面。底层group块可将blocks内的相关内容保持在同一页，整组高度需能放进一页。

插入原页前必须逐页视觉核对底部区域。native_question_pages 每项应明确填写 footer_reviewed: true 和安全的 mask_bottom_pt；不同页面留白不同时分组或逐页设置。旧页码在扫描图内也要完整遮除，不能以文本抽取为空作为无旧页码的证据。生成后逐页渲染，确保仅一个连续阿拉伯页码、正文未遮挡。

整卷生成器会将 native_question_pages 与独立核验的 full_paper_inventory 比较，并在插入原页后再次比较记录；缺页、重复、乱序、空清单、越界页码均报错。此检查无法判断清单是否漏列源卷中的题目页；必须逐页核实原文件和最终成品。

每个 native_question_pages 条目必须有 footer_observations 数组，按pages顺序逐页填写，例如 [{"page":1,"old_page_number_present":true,"old_page_number_location":"底部居中","body_clearance_checked":true}]。无旧号码也必须实际视觉核验并填写false；有旧号码必须填写位置、设非零mask_bottom_pt，且确认遮盖与题目、图表留白安全。不同页边距分开条目。生成后依据 pdf.md 逐页渲染、核验并记录，不可把输入标志或文本页码检查当作视觉验收。

覆盖范围根据真实读取与题目级记录填写，仅作内部核验记录；脚本仅检查字段存在，不再将其排入PDF，也不能证明范围或统计真实。分析高频、专题时根据题源实际范围补充卷别、年份、题数、页码缺口、分类与去重口径，但这些说明不进入学生可见的成品PDF。

原卷每页必须视觉核对顶部，条目填写 header_reviewed=true、安全的 mask_top_pt 和 header_observations，例如 [{"page":1,"old_header_present":true,"old_header_location":"顶部两侧","body_clearance_checked":true}]。有旧页眉时安全遮盖值必须非零；无旧页眉时可用0。不同页面留白不同则分组，不能遮住题目。成品逐页渲染检查右上角只显示一次“好老师 好服务 好资料”，且不出现年份科目；扫描图片内部的旧页眉需实际看图，文本层检查不充分。

整卷 full_paper_inventory 必须有 original_documents：[{"file":"/服务器下载缓存/原卷.pdf","source_type":"questions_only","excluded_answer_only_pages":[]}]。questions_only 原卷要求包含从第1页到末页的全部页面；题答 combined 才可排除逐页确认为纯答案的页，填写 excluded_answer_only_pages、answer_only_pages_reviewed=true、exclusion_reason，首页不得排除。question_pages 必须等于全部应保留页面、无遗漏且按原序。自动页数检查无法验证纯答案页声明的真实性，必须逐页看原文件。

原页正确Logo和标语需原样保留：header_mode="preserve"、mask_top_pt=0，逐页header_observations中 original_header_matches=true，脚本不叠加页眉和横线。扫描页中的标语不一定有文字层，需视觉确认，不能将文本层缺失当缺字。原页眉不符合要求时才使用 rebuild，在确认安全后处理原页眉；页脚继续遵守单页码规则。

存在 native_question_pages 时，脚本将原卷页作为唯一题目展示，不再次输出 questions 中的结构介绍或重复题面；不输出 intro 或自制标题插页。include_answers=true 时原卷后直接进入 answers，随后 explanations，再进入 modules；所有科目coverage均只作内部核验，不排入PDF、也不置入首个分析板块或单独占用插页。include_answers=false 时原卷后直接进分析板块，不插空白页。

practice用于单题/专题，analysis_scope按实际选题设single或topic；不要求full_paper_inventory。questions只放真实选中题目及必要完整材料，answers/explanations逐题标清原题号和来源。没有native_question_pages时允许在题目同页显示简短标题，不生成单独封面、intro或结构导航页；所有科目coverage均不显示，不置入首个分析板块，也不在题答之间插页。

仅用户明确要求题答拆开时，答案版可用kind=answers_only、include_answers=true，questions为空且不插入native_question_pages；必填同范围答案、解析、coverage、七/八个规定modules。脚本仍会为本份生成末页唯一二维码，不能省略。题目版用kind=questions_only、split_answers_requested=true、include_answers=false，不传modules、answers、explanations；不生成分析板块、领取文字或二维码。普通include_answers=false不代表题答拆分，不自动进入此模式。答案版answers_only也必须split_answers_requested=true，仍有全部规定板块及末页二维码。多年份不拆题答时，每个年份分别调用一次完整PDF生成，最终数等于年份分组数。

页眉新增固定资源header_template（assets/original-header.png）与原始高度header_height_pt=72；生成器整体绘制原卷页眉，不重新键入标语、不加横线。preserve仅在实际看图确认源页Logo、字体、间距、位置与原卷模板一致后使用；rebuild也必须用完整模板，在安全留白替换。模板是图片，文本抽取为空正常；check_pdf通过图像指纹和位置检查模板，不能代替逐页视觉检查。

生成脚本只允许.pdf输出路径，不通过改扩展名冒充PDF。plan也必须附实际题源和完整选中题目或原页，不允许无真题的通用计划；coverage及规定模块仍需完整。任务规划与“需要”的承接见task-focus.md。

所有科目PDF均不展示“资料覆盖范围”标题及其四项成组说明，不转移到其他模块；coverage字段继续用于内部核验，不进入学生可见的成品PDF。实际统计模块仍给必要分母和结论边界。非计划分析模块直接交付本卷具体结果、题号、证据与必要推导，不展示学习方法、制卡建议、复习动作或自测验收；七天计划按第1—7天具体方案展示。此规则优先于本文件中通用的范围展示或方法建议表述。
