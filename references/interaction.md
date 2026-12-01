# 逐题互动与记录

先明确当前学生/任务和科目，创建独立会话ID。脚本 state.py 支持 init、show、answer、correct、withdraw、hint、skip、grade、inspect；命令 --help 查看参数。工具返回的参考答案属于内部核验材料，在允许揭晓之前不要展示。

## 状态的实际含义

- show 必须附真实题目文件、PDF页码、年份、科目、原题号；如附参考答案，必须另附真实答案文件与页码。展示不能计为作答或做错。
- answer 记录有效作答；先核对所属题号。连续发字母时只承接当前明确待答题，不把同一字母套给后续题。信息歧义时先简短澄清。
- correct 用于更正，撤回上一有效记录并保留历史；之后重新核验。withdraw 清空当前答案，保留撤回历史。一个题目最多一个有效作答。
- hint 递增提示层级。作答前给概念方向/关键条件/下一步，逐层推进；提示后答对单列，不能混作独立答对。
- skip 只适用于未作答题；跳过与未答均不计错。
- grade 仅用于已作答且核对过原资料的题。选择题按核实的参考答案比较；文字/计算题必须提供 --verdict correct|incorrect 和 --reasoning，实际阅读推导过程再判断。--disputed 标记争议，争议题不进入错题本。

示例中的变量使用已获取的数学一合卷路径和已核对的页码、答案。

```bash
python scripts/state.py init --session studentA-math1 --course math1
python scripts/state.py show --session studentA-math1 --question m2025q1 --subject math1 --year 2025 --number 1 --source-file "$paper_pdf" --source-page "$question_page" --reference-answer "$verified_answer" --answer-source-file "$paper_pdf" --answer-source-page "$answer_page"
python scripts/state.py answer --session studentA-math1 --question m2025q1 --value A
python scripts/state.py grade --session studentA-math1 --question m2025q1
```

## 反馈与错题集

先反馈当前作答是否成立，再解释关键依据、选项差异和可迁移方法；答案有争议时说清依据与限制。学生只给字母时，只能记录“选择了A”等可见事实，不能写成“你混淆了某概念”或臆测心理原因。

正确率的分母写明：已核验题数。整篇进度另报已答/总题数；计时预算区分学生实际预算与建议用时。未核验不报告确定正确率。

中途要错题集：只提取本会话、指定范围、当前核验错误的题。更正后答对的题退出当前错题集；可在用户要求时单独展示历史错误。没有错题就如实说明；不把还没答、跳过或其他模拟分支题目凑进来。

用户切换科目重新核对范围和预算；不继承无关科目的时间配置。无持久存储的平台明确会话内记录边界，不承诺跨账号、跨平台自动同步。

## 简短肯定与后续建议

简短“需要”“好的”承接上一轮已明确的真题任务，不转为Excel或通用学习工具。学习顺序、勾选进度等建议应先落到真实选题；同意后输出符合品牌规范的真题PDF，辅助勾选项放在分析计划。具体处理见 task-focus.md。概念和方法先答复，再给与当前问题有关、可核查的真题方向；不要固定话术反复征求同意。

## 起步摸底与组内终点

使用response-flows.md的流程。短摸底默认3题、最多4题，开始前说明；结束后交付实际题目汇编PDF及答案解析、规定板块和末页二维码，不自动续题。提示、更正、跳过不增加组内题数，不把短测解释成全科能力评估。学生可随时提前整理或停止。脚本用init --mode microcheck --limit 3记录边界，满组不能再show新题。
