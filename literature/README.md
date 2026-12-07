# 文献调研与北大硕士论文参考文献格式

本次保留 60 篇英文期刊论文，并增补 ReAct 的原始会议论文，合计 61 篇。期刊文献覆盖光学稳频、参考腔与频率梳、FPGA 数字伺服、DSP 与控制算法、科学计算及大语言模型辅助设计。每篇均在正文中引用，编号按六章正文首次出现的顺序确定。

## 学校规范依据

采用北京大学研究生院当前下载页提供的《北京大学研究生学位论文写作指南 V2.0》和《硕士研究生学位论文格式模板(2024)》。参考文献集中列于文末，正文用方括号上标顺序编码。英文保留原文，作者超过三人时列前三人并加 et al.，姓氏在前，名字保留出版记录中的拼写。英文使用 Times New Roman 五号，固定行距 16 磅，段前 3 磅、段后 0 磅，序号悬挂在外。

[写作指南官方下载页](https://grs.pku.edu.cn/xwgz11/xwsy11/ssxw111/clxz08/50118yjsy346392.htm) · [2024 硕士模板官方下载页](https://grs.pku.edu.cn/xwgz11/xwsy11/ssxw111/clxz08/50118yjsy346393.htm)

Word 参考文献单独排版为 `毕业论文初稿/参考文献_北大硕士格式.docx`。页面设置取自学校模板，标题采用模板的黑体 16 磅，文献使用 21 磅悬挂缩进。对应设置、源文件网址及 SHA256 保存在 `pku_reference_style.json`。

## 书目信息与引用范围

`references.json` 保存作者、题名、年卷期、页码或文章号、DOI、期刊类型、可支持的论述及原始来源。核验优先采用出版社向 Crossref 提交的记录，并用出版社或作者机构记录处理署名字段差异。Peng 等的抗饱和论文在 Crossref 中缺少作者，作者名单依据 ULB 机构记录补齐。Juang 的姓名拆分按出版记录校正。

[Peng、Vrančić 与 Hanus 的 ULB 机构记录](https://difusion.ulb.ac.be/vufind/Record/ULB-DIPOT:oai:dipot.ulb.ac.be:2013/164505/Details)

正文中的 Moku 连接接口和 AD9680 器件规格保留原厂资料注释。60 篇期刊论文之外，ReAct 的方法定义引用 Yao 等的 ICLR 2023 原文，按 [C/OL] 单独著录；所附 arXiv DOI 指向该文的 camera-ready 稿，不作为会议出版 DOI。ChemCrow 保留为科研工具使用案例。PyRPL 采用 2024 年 Review of Scientific Instruments 正式论文。全部 61 篇按正文首次出现顺序重新编号。

## 文件与复现

- `references.json` 为编号文献的结构化来源。
- `references.bib` 为可导入文献管理器的 BibTeX。
- `pku_reference_style.json` 保存学校格式依据和排版参数。
- `reference_audit.json` 汇总数量、DOI 去重、首次引用顺序与 Word 结构检查。

```sh
python3 tools/build_references.py
python3 tools/sync_thesis.py
python3 tools/build_references.py --check
python3 tools/audit_thesis.py
```

生成 Word 时运行 `python3 tools/build_references.py --docx`，该步骤需要 python-docx。正文引用及参考文献修改后，重新核对首次引用顺序和生成文件。
