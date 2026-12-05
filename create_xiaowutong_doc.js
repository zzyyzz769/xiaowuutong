import fs from "node:fs";
import path from "node:path";
import {
  AlignmentType, Document, Footer, Header, HeadingLevel, ImageRun,
  ImportedXmlComponent, LevelFormat, PageBreak, PageNumber, Packer,
  Paragraph, ShadingType, Table, TableCell, TableRow, TextRun, WidthType,
  convertInchesToTwip,
} from "docx";

const outputPath = process.argv[2];
if (!outputPath) throw new Error("Usage: node create.js /absolute/path/output.docx");
const outputDir = path.dirname(outputPath);
const assetDir = path.join(outputDir, "assets_xwt");
const T = String.raw;
const palette = { dark: "233746", primary: "2F6F73", gray: "5D6B73", light: "EDF4F4", border: "D8E6E7", gold: "B58A45" };
const bodyFont = { ascii: "Times New Roman", hAnsi: "Times New Roman", cs: "Times New Roman", eastAsia: "SimSun" };
const headFont = { ascii: "Arial", hAnsi: "Arial", cs: "Arial", eastAsia: "Microsoft YaHei" };
const run = (text, options = {}) => new TextRun({ text, font: bodyFont, size: 22, color: palette.dark, ...options });
const para = (children, options = {}) => new Paragraph({
  spacing: { after: 130, line: 320 }, ...options,
  children: Array.isArray(children) ? children : [children],
});
const body = (text) => para(run(text), { indent: { firstLine: convertInchesToTwip(0.31) }, alignment: AlignmentType.JUSTIFIED });
const note = (text) => para(run(text, { size: 19, color: palette.gray, italics: true }), { spacing: { after: 100, line: 280 } });
const h1 = (text) => para(run(text, { font: headFont, bold: true, size: 30, color: palette.primary }), {
  heading: HeadingLevel.HEADING_1, spacing: { before: 300, after: 150 },
});
const h2 = (text) => para(run(text, { font: headFont, bold: true, size: 25, color: palette.dark }), {
  heading: HeadingLevel.HEADING_2, spacing: { before: 220, after: 110 },
});
const bullet = (text) => para(run(text), { numbering: { reference: "bullets", level: 0 }, spacing: { after: 80, line: 300 } });
const code = (text) => para(run(text, { font: { ascii: "Consolas", hAnsi: "Consolas", cs: "Consolas", eastAsia: "Microsoft YaHei" }, size: 19 }), {
  shading: { type: ShadingType.CLEAR, fill: palette.light }, indent: { left: 240, right: 240 }, spacing: { after: 70, line: 270 },
});
const cell = (text, width, header = false) => new TableCell({
  width: { size: width, type: WidthType.DXA },
  margins: { top: 110, bottom: 110, left: 120, right: 120 },
  shading: header ? { type: ShadingType.CLEAR, fill: palette.light } : undefined,
  children: [para(run(text, { bold: header, size: 20 }), { spacing: { after: 30, line: 270 } })],
});
const table = (widths, rows) => new Table({
  width: { size: widths.reduce((a, b) => a + b, 0), type: WidthType.DXA }, columnWidths: widths,
  rows: rows.map((row, ri) => new TableRow({ children: row.map((value, i) => cell(value, widths[i], ri === 0)) })),
});
const xmlEscape = (value) => String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
const toc = (entries) => {
  const cached = entries.map(({ title, level, page }) => `<w:p><w:pPr><w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9000"/></w:tabs><w:ind w:left="${Math.max(0, level - 1) * 360}"/></w:pPr><w:r><w:t>${xmlEscape(title)}</w:t></w:r><w:r><w:tab/></w:r><w:r><w:t>${page}</w:t></w:r></w:p>`).join("");
  return ImportedXmlComponent.fromXmlString(`<w:sdt xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:sdtPr><w:alias w:val="目录"/></w:sdtPr><w:sdtContent><w:p><w:r><w:fldChar w:fldCharType="begin" w:dirty="true"/><w:instrText xml:space="preserve"> TOC \\o &quot;1-3&quot; \\h \\z \\u </w:instrText><w:fldChar w:fldCharType="separate"/></w:r></w:p>${cached}<w:p><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:sdtContent></w:sdt>`).root[0];
};
const image = (filename, width, height) => para(new ImageRun({
  type: "png", data: fs.readFileSync(path.join(assetDir, filename)), transformation: { width, height },
}), { alignment: AlignmentType.CENTER, spacing: { before: 100, after: 80 } });
const caption = (text) => para(run(text, { size: 19, color: palette.gray }), { alignment: AlignmentType.CENTER, spacing: { after: 180 } });
const pageBreak = () => new Paragraph({ children: [new PageBreak()] });

const tocEntries = [
  { title: "一、项目详情", level: 1, page: 3 }, { title: "二、项目使用方式", level: 1, page: 4 },
  { title: "三、项目亮点", level: 1, page: 5 }, { title: "四、AI 技术落地与测试情况", level: 1, page: 6 },
  { title: "五、项目关键技术", level: 1, page: 7 }, { title: "六、项目相关图片与演示建议", level: 1, page: 8 },
  { title: "七、原创、发表获奖与优化说明", level: 1, page: 9 }, { title: "八、总结与应用前景", level: 1, page: 10 },
];
const children = [
  para(run("校务通", { font: headFont, bold: true, size: 54, color: palette.primary }), { alignment: AlignmentType.CENTER, spacing: { before: 1300, after: 180 } }),
  para(run("基于权限隔离与混合检索的校园教务知识库", { font: headFont, bold: true, size: 31, color: palette.dark }), { alignment: AlignmentType.CENTER, spacing: { after: 260 } }),
  para(run("作 品 介 绍 文 档", { font: headFont, size: 25, color: palette.gray }), { alignment: AlignmentType.CENTER, spacing: { after: 500 } }),
  para(run("本地 RAG ｜ 权限隔离 ｜ 混合检索 ｜ 原文溯源 ｜ 安全审计", { size: 21, color: palette.primary }), { alignment: AlignmentType.CENTER, spacing: { after: 700 } }),
  para(run("2026 年 10 月", { size: 20, color: palette.gray }), { alignment: AlignmentType.CENTER }),
  pageBreak(),
  para(run("目录", { font: headFont, bold: true, size: 32, color: palette.primary }), { alignment: AlignmentType.CENTER, spacing: { after: 220 } }),
  note("目录页码为排版参考，使用 Word/WPS 打开后可右键目录并选择“更新域”。"),
  toc(tocEntries), pageBreak(),

  h1("一、项目详情"),
  h2("1.1 项目背景"),
  body(T`高校教务制度通常分散在学生手册、学籍管理规定、课程考核办法和各类办事通知中。学生在办理缓考、休复学、转专业、成绩复核等事项时，往往需要跨文档查找条款；辅导员和管理员还需要控制内部制度的可见范围。通用聊天机器人虽然能够生成自然语言回答，但如果缺少文档约束、权限隔离和原文证据，容易出现答非所问、依据不清以及越权检索等问题。`),
  body(T`“校务通”面向上述场景，构建一个可在个人电脑本地运行的轻量 RAG 校园教务知识库。系统将 PDF、TXT、DOCX 文档转化为可检索的知识切片，通过中文 BM25 与向量语义检索寻找制度依据，再由本地 Qwen 模型生成简洁回答，同时提供页码、关键证据句和原文高亮，帮助用户核验结论。`),
  h2("1.2 项目目标"),
  bullet("让教务咨询从“翻文件、问熟人”转变为“自然语言提问、直接定位条款”。"),
  bullet("让学生、辅导员和管理员在各自权限范围内使用知识库，避免仅靠界面隐藏实现假权限。"),
  bullet("用混合检索、置信度、来源高亮和低分提醒降低无关召回及生成式回答的误导风险。"),
  bullet("形成文档预检、访问审计、用户反馈、版本对比和导出留痕的完整工程闭环。"),
  h2("1.3 主要功能"),
  table([2200, 6800], [
    ["功能模块", "具体说明"],
    ["多格式知识入库", "支持 PDF、TXT、DOCX；提取 Word 正文与表格，保留 PDF 页码；支持批量导入、单篇重建和删除。"],
    ["权限分组知识库", "学生、辅导员、管理员三类角色；三组独立 Chroma Collection；检索与原文读取均执行核心层权限校验。"],
    ["可信问答与溯源", "支持纯向量、纯 BM25、混合检索；显示关键证据句、命中词、页码和匹配分，可一键定位原文高亮。"],
    ["安全与合规", "上传预检、密码哈希、角色审计、脱敏日志导出、CSV 公式注入防护和当前账户零宽水印。"],
    ["评估与迭代", "回答置信度、低分提醒、有用/无用反馈、模型切换、检索模式对比和历史回答版本存档。"],
  ]),

  h1("二、项目使用方式"),
  h2("2.1 运行环境与快速复现"),
  body(T`项目采用 Python、Streamlit、LangChain、Chroma 和 Ollama，默认不依赖付费云端 API。首次运行需准备 Python 环境、Ollama 及所需模型；文档、向量索引、账户数据、问答记录和审计日志均保存在本机。`),
  code("pip install -r requirements.txt"),
  code("ollama pull qwen2.5:3b"),
  code("ollama pull bge-m3"),
  code("python -m streamlit run app.py"),
  body(T`启动后访问终端显示的本地地址，通常为 http://localhost:8501。首次使用以管理员身份登录，在“文档管理”中选择权限分组并上传文件，系统预检通过后逐篇向量化。学生或辅导员重新登录后，即可在权限范围内提问。`),
  note("可选模型 qwen:1.8b 需单独下载；可选 BGE Rerank 首次启用需安装 sentence-transformers 并下载重排模型。"),
  h2("2.2 角色与典型操作"),
  table([1700, 2800, 4500], [
    ["角色", "知识库范围", "典型操作"],
    ["学生", "学生文档", "查询公开教务制度、查看来源、核对原文、反馈回答、导出自己的问答。"],
    ["辅导员", "学生文档、辅导员文档", "查询学生制度及辅导员工作资料，使用相同的溯源与反馈功能。"],
    ["管理员", "全部文档", "分组上传、预检、单篇重建、删除、统计查看、审计筛选和脱敏日志导出。"],
  ]),
  h2("2.3 一次完整使用流程"),
  bullet("管理员上传文档：系统检查格式、可读性、加密状态、扫描 PDF 和常见敏感信息。"),
  bullet("用户选择模型和检索模式，输入自然语言问题；系统仅在当前角色可访问的知识库中检索。"),
  bullet("页面显示回答、检索置信度和关键来源；低分时提醒用户仔细核对原文。"),
  bullet("用户点击“定位到原文”查看黄色关键句，并标记回答有用或无用。"),
  bullet("需要复盘时，在“版本对比”中比较同一问题在不同模型、检索策略下的回答差异。"),

  h1("三、项目亮点"),
  h2("3.1 真正的权限隔离，而非界面隐藏"),
  body(T`项目将学生文档、辅导员文档和管理员文档分文件夹保存，并使用三组独立向量 Collection。核心检索层根据角色计算可访问分组，原文读取时再次检查权限；即使前端按钮被绕过，也不能直接读取越权来源。账户密码使用加盐 PBKDF2 哈希保存，上传、删除、查询、查看原文、反馈和导出均写入角色审计日志。`),
  h2("3.2 可解释、可对比的混合检索"),
  body(T`系统不是固定调用单一向量检索，而是提供纯向量、纯 BM25 和混合检索三种真实路径。混合模式通过 RRF 融合两路结果，并对核心教务事项补充全库原文核查；可选 BGE Rerank 对候选片段再次排序。答辩时可对同一问题切换模式，直观比较召回来源和回答差异。`),
  h2("3.3 从“给答案”升级为“给可核验的证据”"),
  body(T`来源区域只保留文件名、页码、命中词、匹配分和关键原文句，避免把长切片直接交给用户。点击来源后，系统在对应 PDF 页面或文档全文中自动定位黄色关键句。置信度综合 BM25 与向量匹配程度，低于 60 分时显示风险提示；该分数用于衡量检索匹配程度，不被包装为事实正确率。`),
  h2("3.4 前置风险检测与后置追溯相结合"),
  body(T`上传阶段识别常见手机号、身份证号、带学号标识的号码，并检测加密文件和疑似扫描 PDF；导出阶段提供脱敏审计日志、CSV 公式注入防护和当前账户零宽水印。零宽水印属于轻量溯源标记，并不宣称具备密码学防篡改能力，体现了对功能边界的明确控制。`),
  h2("3.5 用户反馈与版本存档形成闭环"),
  body(T`每条回答均可标记有用或无用，反馈写入问答记录和审计日志。系统自动保存回答时间、模型、检索模式、Rerank 状态和置信度，同一问题多次提问后可进行版本对比，为后续优化提示词、文档切片和检索策略提供依据。`),

  h1("四、AI 技术落地与测试情况"),
  h2("4.1 AI 技术的实际落地路径"),
  body(T`项目使用 BGE-M3 将教务文本切片映射为向量，使用 Ollama 本地 Qwen 依据检索资料生成回答。提示词明确限制模型只能使用给定资料，并要求资料不足时指出缺失信息，而不是使用模型记忆补全校规。AI 模型负责语义理解和语言组织，权限判断、关键词检索、证据抽取、置信度计算、审计与导出由确定性程序完成，从而降低关键环节的不可控性。`),
  h2("4.2 测试方法与当前覆盖"),
  table([2200, 4100, 2700], [
    ["测试方向", "测试内容", "落地情况"],
    ["核心联通检查", "初始化、空库问答、问答入库、反馈写入、证据句提取、CSV 导出。", "已完成开发环境联通检查"],
    ["兼容性检查", "旧版 SQLite 数据库自动补充置信度、模型、检索模式、反馈等字段。", "已验证保留历史数据迁移"],
    ["上传风险测试", "构造含手机号/学号文本，检查敏感命中；检查空文件、加密或不可读文件提示。", "已覆盖核心预检逻辑"],
    ["检索对比验收", "同一问题分别使用纯向量、纯 BM25、混合检索，核对命中页码和证据句。", "可通过界面现场演示"],
    ["权限与安全验收", "使用不同角色访问分组文档、尝试越权读取来源、检查审计角色记录。", "按角色测试清单验收"],
  ]),
  h2("4.3 回答质量与风险控制"),
  body(T`项目将“系统能否找到依据”和“模型能否组织答案”分开评估。检索侧观察命中文件、页码、关键词和三种模式差异；生成侧检查回答是否忠于资料、是否遗漏条件、是否在资料不足时明确说明。低置信度只触发核对提醒，不替代人工判断。对于扫描件、图片型 Word、文档未覆盖事项和跨多制度综合问题，系统要求先 OCR、补充资料或进一步扩展检索策略。`),
  body(T`用户反馈和版本存档用于发现重复失效点：若同一问题多次低分或收到“无用”反馈，可依次检查文档是否缺失、PDF 文本是否可读、关键词是否一致、切片是否过长以及模型是否过简。该闭环使 AI 测试不止停留在一次演示，而能转化为可执行的迭代依据。`),

  h1("五、项目关键技术"),
  table([2200, 6800], [
    ["技术", "在项目中的作用"],
    ["Python / Streamlit", "实现核心服务与交互界面，包括登录、问答、文档管理、统计、反馈和版本对比。"],
    ["LangChain 文档组件", "统一文档、文本切片、向量库和本地模型接口，降低各模块耦合。"],
    ["Chroma", "本地持久化向量索引；按权限分组建立独立 Collection，支持单文档删除和重建。"],
    ["Ollama / Qwen / BGE-M3", "本地完成回答生成与中文文本嵌入，默认无需上传文档到第三方云端。"],
    ["Jieba / BM25 / RRF", "中文分词、关键词相关性计算及双路检索融合，提升明确教务术语的召回能力。"],
    ["CrossEncoder Rerank（可选）", "使用 BGE 重排模型对候选片段重新排序，在效果和运行成本之间提供开关。"],
    ["SQLite / PBKDF2", "保存账户、问答版本、预检统计和审计日志；密码采用加盐哈希而非明文存储。"],
  ]),
  h2("5.1 检索与置信度设计"),
  body(T`纯向量模式只执行语义召回，纯 BM25 模式只执行中文关键词召回，混合模式执行双路召回与 RRF 融合。对“缓考、休学、转专业”等明确事项，混合模式还会扫描权限范围内的已入库切片，降低相关条款因首次排名较低而漏掉的概率。候选结果按文件与页码去重，再抽取与问题最相关的一至两句作为展示证据。`),
  body(T`置信度由归一化 BM25 分数和向量距离转换得到的相似度综合计算，并同时保留回答总分与来源匹配分。该设计使低匹配结果可见、可提醒、可追溯，但不把检索分数等同于答案真实性。`),
  h2("5.2 文档工程与安全设计"),
  body(T`单文档索引只删除并写入当前文件的向量，不影响同组其他资料。上传预检仅保存敏感信息命中数量，不在审计中记录完整身份证号或手机号。导出 CSV 采用 UTF-8 BOM 以兼容 Excel，并对可能触发公式的单元格进行转义；问答和审计导出附加当前账户的零宽编码，实现轻量追踪。`),

  h1("六、项目相关图片与演示建议"),
  image("系统架构图.png", 610, 381),
  caption("图 1　校务通系统架构示意图"),
  body(T`架构分为交互层、应用层、检索与模型层、数据与安全层。演示时可先说明“本地运行与权限隔离”的整体设计，再进入具体问答，帮助评委理解项目并非单一聊天页面。`),
  image("可信问答流程图.png", 610, 343),
  caption("图 2　可信教务问答与反馈闭环示意图"),
  h2("6.1 推荐答辩演示顺序"),
  bullet("管理员上传一份含敏感测试数据的文档，展示预检提示，再上传正常教务文件并完成单篇向量化。"),
  bullet("使用不同角色登录，展示可见文档差异以及核心层的原文访问权限。"),
  bullet("围绕手册中真实存在的问题，切换纯向量、纯 BM25、混合检索，对比来源页码和回答。"),
  bullet("打开来源高亮，展示关键证据句；再查看置信度、低分提醒和反馈记录。"),
  bullet("切换模型或开启 Rerank 再次提问，在“版本对比”中复盘差异，最后导出问答与脱敏审计 CSV。"),

  h1("七、原创、发表获奖与优化说明"),
  h2("7.1 原创与发表获奖情况"),
  body(T`本项目为本次竞赛期间新开发的校园教务知识库原型，项目代码、功能组合、交互流程和本文架构图均在本次开发过程中形成。此前未以“校务通”项目名义公开发表，也未获得相关竞赛奖项。`),
  h2("7.2 是否基于其他项目优化"),
  body(T`本项目不是对已有参赛项目或开源成品的直接包装，也不是简单更换界面。Python、LangChain、Chroma、Ollama、Streamlit 等仅作为开源基础组件，项目的业务规则、权限模型、检索流程、证据展示、安全审计和评估闭环均围绕校园教务场景重新设计与实现。`),
  h2("7.3 从基础 RAG 到当前版本的主要优化"),
  bullet("从单一知识库升级为角色分组知识库，并在检索和原文读取两层实施权限校验。"),
  bullet("从整库重建升级为批量预检导入、单文档删除和单独向量化，提升文档维护效率。"),
  bullet("从单纯向量召回升级为可切换的 BM25、向量、混合检索及可选 Rerank。"),
  bullet("从长切片来源升级为页码、命中词、关键证据句和自动高亮定位。"),
  bullet("从一次性回答升级为置信度、风险提示、用户反馈、版本对比、审计导出和轻量水印追踪。"),

  h1("八、总结与应用前景"),
  body(T`校务通以“资料有边界、检索有依据、回答可核验、操作可追溯”为设计主线，将轻量本地 RAG 与校园教务权限、安全和文档管理需求结合。项目既能在普通个人电脑上快速复现，也具备较完整的工程演示链路，适合作为高校教务制度检索、辅导员工作资料查询和校内办事指南系统的原型。`),
  body(T`后续可在保持本地部署优势的基础上，进一步接入校园统一身份认证、扫描件 OCR、更系统的检索评测集和细粒度文档 ACL，并依据真实用户反馈持续优化切片、重排和提示词。项目当前定位为竞赛原型，不将演示账户和本地安全机制直接等同于公网生产级安全方案。`),
];

const doc = new Document({
  features: { updateFields: true },
  numbering: { config: [{ reference: "bullets", levels: [{ level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 460, hanging: 240 } } } }] }] },
  sections: [{
    properties: { page: { margin: { top: 1300, bottom: 1300, left: 1440, right: 1440 } } },
    headers: { default: new Header({ children: [para(run("校务通｜作品介绍文档", { font: headFont, size: 18, color: palette.gray }), { alignment: AlignmentType.RIGHT, spacing: { after: 40 } })] }) },
    footers: { default: new Footer({ children: [para(new TextRun({ children: [PageNumber.CURRENT], size: 18, color: palette.gray }), { alignment: AlignmentType.CENTER })] }) },
    children,
  }],
});
fs.writeFileSync(outputPath, await Packer.toBuffer(doc));
