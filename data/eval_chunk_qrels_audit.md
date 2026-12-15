# 48 题评测集 Chunk 级 Qrels 标注与文献补全审计报告

## 一、全局标注统计

- **评测题数**：`48`（Dev 24 + Test 24）
- **Core 一手核心切片（Grade=2）总数**：`209`（题均 `4.35` 条，已剔除全部非点名引言二手转引）
- **Partial 辅助依据切片（Grade=1）总数**：`298`（题均 `6.21` 条）
- **原文逐字引文核验通过率（`quote_verified`）**：`100.0%`（`507/507`）
- **全库补扫新发现一手核心文献关联数（仅限含 Grade=2 切片）**：`48`
- **零 Grade=2 题目**：`[]`

## 二、48 题逐题审核总表

| ID | Split | 原预期篇数 | 核验后篇数 | Grade=2 切片数 | Grade=1 切片数 | 新补入一手文献 | 原预期未进池 |
|---|---|---:|---:|---:|---:|---|---|
| `D01` | dev | 6 | 4 | 5 | 7 | 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) | Hwang 等 (2017a)、Ren 等 (2015)、Wang 等 (2024) |
| `D02` | dev | 4 | 3 | 6 | 8 | - | Hwang 等 (2017b) |
| `D16` | dev | 5 | 5 | 3 | 19 | - | - |
| `D17` | dev | 4 | 10 | 11 | 9 | Hwang 等 (2017a)、Ren 等 (2015)、Stern 等 (2018b)、Wang 等 (2024)、北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析、李伟 (2019) | - |
| `D18` | dev | 5 | 6 | 5 | 7 | 北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 | - |
| `D19` | dev | 5 | 3 | 3 | 2 | 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) | Li 等 (2024)、Stern 等 (2018a)、Stern 等 (2018b) |
| `D20` | dev | 5 | 5 | 7 | 6 | 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) | Toyota 等 (2025) |
| `D21` | dev | 5 | 5 | 7 | 8 | Denton和Timmermans (2022)、Hwang 等 (2017b) | Buckley 等 (2024)、Zhang和Hughes (2023) |
| `D03` | dev | 6 | 7 | 7 | 5 | Denton和Timmermans (2022)、Horvat和Tziperman (2017)、Toyota 等 (2025) | Hwang 等 (2017a)、Hwang 等 (2017b) |
| `D04` | dev | 4 | 5 | 7 | 4 | Zhang 等 (2015)、李伟 (2019)、李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) | Li 等 (2024)、Stern 等 (2018b) |
| `D05` | dev | 4 | 7 | 6 | 5 | Hwang 等 (2017b)、Toyota 等 (2025)、北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 | - |
| `D08` | dev | 6 | 5 | 4 | 5 | Toyota 等 (2011)、北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 | Hwang 等 (2017a)、Hwang 等 (2017b)、Stern 等 (2018a) |
| `D09` | dev | 7 | 6 | 5 | 9 | Buckley 等 (2024) | Denton和Timmermans (2022)、Hwang 等 (2017b) |
| `D10` | dev | 3 | 2 | 3 | 6 | - | Roach 等 (2018) |
| `D11` | dev | 6 | 3 | 5 | 9 | - | Holt和Martin (2001)、Hwang 等 (2017a)、Wang 等 (2023) |
| `D22` | dev | 5 | 3 | 3 | 12 | - | Bennetts 等 (2017)、Herman 等 (2021) |
| `D06` | dev | 1 | 4 | 5 | 6 | Bateson 等 (2020)、Horvat (2022)、Horvat 等 (2019) | - |
| `D07` | dev | 5 | 6 | 5 | 11 | 李伟 (2019)、李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) | Gherardi和Lagomarsino (2015) |
| `D12` | dev | 5 | 3 | 5 | 3 | 北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 | Buckley 等 (2024)、Stern 等 (2018a)、Stern 等 (2018b) |
| `D23` | dev | 5 | 4 | 2 | 10 | Yang 等 (2026) | Buckley 等 (2024)、Denton和Timmermans (2022) |
| `D13` | dev | 1 | 1 | 1 | 3 | - | - |
| `D14` | dev | 1 | 1 | 3 | 5 | - | - |
| `D15` | dev | 1 | 1 | 2 | 6 | - | - |
| `D24` | dev | 1 | 1 | 3 | 0 | - | - |
| `T03` | test | 4 | 3 | 5 | 4 | - | Zhang 等 (2015) |
| `T04` | test | 1 | 1 | 1 | 4 | - | - |
| `T05` | test | 2 | 2 | 2 | 2 | - | - |
| `T16` | test | 4 | 3 | 4 | 6 | - | Hwang和Wang (2022) |
| `T11` | test | 4 | 3 | 3 | 6 | - | 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) |
| `T17` | test | 3 | 3 | 4 | 8 | Passerotti 等 (2026) | Chai 等 (2021) |
| `T18` | test | 4 | 3 | 3 | 1 | 北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 | Chai 等 (2021)、Nagi 等 (2021) |
| `T19` | test | 1 | 1 | 3 | 4 | - | - |
| `T01` | test | 5 | 6 | 6 | 5 | Toyota 等 (2025)、李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) | 李伟 (2019) |
| `T07` | test | 3 | 6 | 8 | 5 | Denton和Timmermans (2022)、李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…)、李钦岚 (2017)、罗丽程 (2018) | Stern 等 (2018a) |
| `T20` | test | 4 | 4 | 6 | 4 | Horvat 等 (2019) | Zhang和Skjetne (2015) |
| `T21` | test | 2 | 2 | 3 | 6 | - | - |
| `T08` | test | 4 | 5 | 5 | 7 | Horvat和Tziperman (2017)、李伟 (2019)、李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) | Bateson 等 (2020)、Perovich和Jones (2014) |
| `T09` | test | 4 | 3 | 6 | 8 | - | Buckley 等 (2024) |
| `T10` | test | 6 | 4 | 4 | 6 | - | Bateson 等 (2020)、Boutin 等 (2020) |
| `T12` | test | 3 | 3 | 2 | 6 | - | - |
| `T06` | test | 3 | 3 | 3 | 6 | - | - |
| `T22` | test | 4 | 7 | 8 | 8 | 北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析、李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…)、罗丽程 (2018) | - |
| `T23` | test | 4 | 3 | 3 | 7 | - | Hwang 等 (2017a) |
| `T24` | test | 5 | 7 | 8 | 11 | Bateson 等 (2022)、Roach 等 (2018) | - |
| `T13` | test | 2 | 2 | 2 | 3 | - | - |
| `T14` | test | 1 | 1 | 4 | 6 | - | - |
| `T15` | test | 1 | 1 | 2 | 9 | - | - |
| `T25` | test | 1 | 1 | 1 | 1 | - | - |

## 三、逐题 Chunk 级真值明细（前 8 条展示）

### D01（方法与参数依据）· 有哪些文献用到了分水岭做浮冰分离？它们怎么确定参数、用了哪些后处理规则？
- **核验后覆盖文献**：Hwang 等 (2017b), Li 等 (2024), Wang 等 (2023), 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…)
  - `[G2|✓]` `doc_61dc1814c943_p004_0048`（Hwang 等 (2017b) p.4 · Methods）：明确使用距离变换、分水岭及后处理规则分离浮冰并人工校正 ｜ 引文：`a combination of the dis­ tance transformation, watershed and post-boundary revalidation methods was used`
  - `[G2|✓]` `doc_61dc1814c943_p004_0042`（Hwang 等 (2017b) p.4 · Methods）：给出KGC分割、距离变换与分水岭分离浮冰及规则后处理流程 ｜ 引文：`the distance trans­ formation and watershed transform to split touching icefloes, as well as a rule-based post-processing`
  - `[G2|✓]` `doc_846f3e1b08a7_p003_0033`（Wang 等 (2023) p.3 · Methods）：说明用距离变换与分水岭分离浮冰边界并引用Ren ｜ 引文：`used to split boundaries of sea ice floes usingdistance transformation and watershed transformation`
  - `[G2|✓]` `doc_846f3e1b08a7_p003_0031`（Wang 等 (2023) p.3 · Methods）：完整描述KGC、距离变换、分水岭、规则边界重验证及人工验证流程 ｜ 引文：`distance transformation, and watershed transformation, a rule-based boundary revalidation to split ice floesboundaries and final manual validation`
  - `[G2|✓]` `doc_0b7628dec4a6_p048_0137`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.48 · Body）：列出分水岭四步骤及距离变换、梯度公式 ｜ 引文：`分水岭算法主要有以下几个步骤:(1)距离变换,(2)梯度图像计算,(3) 标记局部极 小值,(4)分水岭分割`
  - `[G1|✓]` `doc_6b47a26dca1c_p004_0031`（Li 等 (2024) p.4 · Methods）：仅一句提及分水岭用于后处理优化，无参数细节 ｜ 引文：`watershed segmentation [30] is used for postprocessing and optimization`
  - `[G1|✓]` `doc_530c6659f56e_p003_0022`（Nagi 等 (2021) p.3 · Introduction）：[降级G1:引言段防二手转引] 综述Hwang用KGC、距离变换、分水岭及规则边界重验证分离浮冰 ｜ 引文：`a combination of distance transformation, watershed [49], and a rule-based boundary revalidation processing for floesplitting`
  - `[G1|✓]` `doc_e4b59af71a5b_p002_0022`（Zhang和Skjetne (2015) p.2 · Introduction）：[降级G1:引言段防二手转引] 描述分水岭过分割后处理：人工删除或自动删除凸端点线 ｜ 引文：`theauthors in [22] manually removed these oversegmented lines, while those in [23] automatically removed the oversegmented lines whose endpoints were both conve`

### D02（方法与参数依据）· 为了解决分水岭过分割，前人在后处理中使用了哪些凸度、长度或形态过滤规则来合并碎裂浮冰？
- **核验后覆盖文献**：Hwang 等 (2017a), Wang 等 (2024), Zhang和Hughes (2023)
  - `[G2|✓]` `doc_b8b541d7b22f_p004_0039`（Hwang 等 (2017a) p.4 · Body）：描述基于边界长度等规则的后处理再验证 ｜ 引文：`we used two geometric and two intensity-based rules to revalidate`
  - `[G2|✓]` `doc_b8b541d7b22f_p019_0167`（Hwang 等 (2017a) p.19 · Conclusion）：说明Rule1依据边界长度决定分裂或合并 ｜ 引文：`which determined either splitting or merging based on the length of the bound­ ary`
  - `[G2|✓]` `doc_ba557f17acec_p005_0041`（Wang 等 (2024) p.5 · Methods）：给出基于凸度阈值C合并过分割碎片的步骤 ｜ 引文：`All SIFs with convexities larger than the threshold C were`
  - `[G2|✓]` `doc_ba557f17acec_p006_0046`（Wang 等 (2024) p.6 · Methods）：具体给出凸度阈值0.9/0.95及适用条件 ｜ 引文：`were included in the merging process when C = 0.9 or 0.95`
  - `[G2|✓]` `doc_c6bc98aeb0fd_p007_0067`（Zhang和Hughes (2023) p.7 · Methods）：给出solidity阈值0.85及形态学开运算后处理流程 ｜ 引文：`whose solidities are lower than a cut-off threshold Ts (which is 0.85 in our case)`
  - `[G2|✓]` `doc_c6bc98aeb0fd_p016_0133`（Zhang和Hughes (2023) p.16 · Results）：说明solidity阈值0.85及形态学后处理参数 ｜ 引文：`the solidity cut-off threshold Ts kept constant at 0.85`
  - `[G1|✓]` `doc_c9b3db0fe29d_p001_0001`（Ren 等 (2015) p.1 · Abstract）：摘要提及条件形态学滤波后处理 ｜ 引文：`conditional morphology filtering for post-processing`
  - `[G1|✓]` `doc_c9b3db0fe29d_p002_0014`（Ren 等 (2015) p.2 · Introduction）：背景提及形态学滤波分离浮冰 ｜ 引文：`morphological filtering is usually utilized to further separate sea ice floes`

### D16（方法与参数依据）· 浮冰分割后处理规则背后的物理依据和几何约束怎么解释？前人是否通过实验统计过消除的过分割边界？
- **核验后覆盖文献**：Dumas-Lefebvre和Dumont (2023), Hwang 等 (2017a), Hwang 等 (2017b), Wang 等 (2024), Zhang和Hughes (2023)
  - `[G2|✓]` `doc_b8b541d7b22f_p004_0039`（Hwang 等 (2017a) p.4 · Body）：给出后处理规则：邻接多于两个冰区的分水岭边界需重验证，含几何与强度规则 ｜ 引文：`all the watershed boundaries neighboring more than two ice areas werein question`
  - `[G2|✓]` `doc_b8b541d7b22f_p013_0123`（Hwang 等 (2017a) p.13 · Results）：明确分水岭易过分割，采用规则边界重验证抑制 ｜ 引文：`As this approach normally leads to over-splitting of floes, we employed a rule-based boundary revalidation process`
  - `[G2|✓]` `doc_b8b541d7b22f_p019_0167`（Hwang 等 (2017a) p.19 · Conclusion）：说明重验证参数决定边界保留或丢弃，聚焦Rule1阈值T1 ｜ 引文：`whether a certain boundary detected by water­ shed will be kept (splitting) or discarded (merging)`
  - `[G1|✓]` `doc_9d9b973292b3_p006_0060`（Dumas-Lefebvre和Dumont (2023) p.6 · Results）：按厚度约束移除过小浮冰的几何规则 ｜ 引文：`floes with a horizontal dimension that is close to their thickness are removed`
  - `[G1|✓]` `doc_b8b541d7b22f_p004_0037`（Hwang 等 (2017a) p.4 · Body）：说明避免收缩/生长算法以防浮冰形变与FSD误差 ｜ 引文：`as they will leadto deformation of the floes and inaccurate FSD estimation`
  - `[G1|✓]` `doc_61dc1814c943_p004_0048`（Hwang 等 (2017b) p.4 · Methods）：描述浮冰分裂流程含距离变换、分水岭与后边界重验证 ｜ 引文：`a combination of the dis­ tance transformation, watershed and post-boundary revalidation methods was used`
  - `[G1|✓]` `doc_61dc1814c943_p004_0042`（Hwang 等 (2017b) p.4 · Methods）：概述算法组成含规则后处理重验证分割边界 ｜ 引文：`a rule-based post-processing for the revali­ dation of segmentation boundaries`
  - `[G1|✓]` `doc_c9b3db0fe29d_p001_0001`（Ren 等 (2015) p.1 · Abstract）：提出条件形态学滤波后处理流程 ｜ 引文：`k-means clustering for segmentation andconditional morphology filtering for post-processing`

### D17（方法与参数依据）· SAR 影像在冰水分类与浮冰分割中如何开展预处理降噪及纹理特征输入设计？
- **核验后覆盖文献**：Hwang 等 (2017a), Nagi 等 (2021), Ren 等 (2015), Stern 等 (2018b), Wang 等 (2024), Yang 等 (2026), 北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析, 李伟 (2019), 李钦岚 (2017), 罗丽程 (2018)
  - `[G2|✓]` `doc_b8b541d7b22f_p002_0026`（Hwang 等 (2017a) p.2 · Body）：明确中值、双边、高斯滤波组合降噪的预处理流程 ｜ 引文：`A combination of de-nois­ ing filters was applied to reduce speckle noise`
  - `[G2|✓]` `doc_b8b541d7b22f_p012_0109`（Hwang 等 (2017a) p.12 · Results）：给出中值滤波3×3改善分布并提升冰水分割的具体证据 ｜ 引文：`Applying even a modest median (3 × 3) filter can signifi`
  - `[G2|✓]` `doc_530c6659f56e_p004_0030`（Nagi 等 (2021) p.4 · Methods）：说明斑点噪声成因及4×4降采样降噪具体操作 ｜ 引文：`the SAR images were downsampled four-fold`
  - `[G2|✓]` `doc_c9b3db0fe29d_p004_0021`（Ren 等 (2015) p.4 · Conclusion）：自适应中值滤波预处理抑制斑点并保持边缘 ｜ 引文：`With adaptive medianfiltering used as pre-processing`
  - `[G2|✓]` `doc_3d7ff92c8cb7_p005_0047`（Stern 等 (2018b) p.5 · Methods）：描述降采样、斑点滤波及核图割分割流程 ｜ 引文：`followed by speckle filtering`
  - `[G2|✓]` `doc_ba557f17acec_p003_0028`（Wang 等 (2024) p.3 · Methods）：高斯模糊降噪、Sobel边缘与均值纹理特征设计 ｜ 引文：`Gaussian blurring for noisereduction`
  - `[G2|✓]` `doc_89fc474c3fe9_p003_0032`（Yang 等 (2026) p.3 · Methods）：列出SNAP预处理与多尺度图像降噪模块组成 ｜ 引文：`multi-scale image denoising module`
  - `[G2|✓]` `doc_aa70a3c737ac_p019_0049`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.19 · Methods）：详述热噪声去除、辐射定标与Refine Lee相干斑滤波步骤 ｜ 引文：`本研究选用Speckle Filter 工具中的Refine Lee 滤波器`

### D18（实验验证与边界惯例）· 浮冰分割相关文献中是否都做了实例级分割准确性验证？如果缺少逐块真值，常用什么替代验证思路？
- **核验后覆盖文献**：Chai 等 (2021), Nagi 等 (2021), Passerotti 等 (2026), Wang 等 (2024), Zhang和Hughes (2023), 北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析
  - `[G2|✓]` `doc_71efab5add0c_p013_0107`（Passerotti 等 (2026) p.13 · Body）：说明人工分割生成高质量参考数据并讨论其主观性与可重复性 ｜ 引文：`this manual process provides high‐quality reference data`
  - `[G2|✓]` `doc_ba557f17acec_p013_0101`（Wang 等 (2024) p.13 · Conclusion）：以人工校正SIF的FSD一致性作为替代验证，并强调消除人工校正 ｜ 引文：`the FSDs of the identified SIFs display good agreement`
  - `[G2|✓]` `doc_c6bc98aeb0fd_p010_0094`（Zhang和Hughes (2023) p.10 · Results）：指出两数据集真值标准不同致指标不可比，仅用目视对比验证 ｜ 引文：`the evaluation metrics introduced in Sect. 5.1.1 are not suitable for comparing the performance of the two models`
  - `[G2|✓]` `doc_c6bc98aeb0fd_p014_0124`（Zhang和Hughes (2023) p.14 · Results）：用经典图像处理自动生成伪真值替代人工逐块标注，直接回应替代验证思路 ｜ 引文：`automatically generate “ground truth” from the airborne MIZimages at local scales`
  - `[G2|✓]` `doc_aa70a3c737ac_p031_0075`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.31 · Methods）：明确说明因逐块真值难获取而用人工目视解译GT替代，并给出逐块匹配验证流程 ｜ 引文：`通过人工目视解译获取基准数据(Ground Truth, GT)`
  - `[G1|✓]` `doc_c0001414b5ce_p001_0003`（Chai 等 (2021) p.1 · Abstract）：采用目视评估与七项指标定量评价验证分割效果 ｜ 引文：`visual assessment, quantitative evaluation (with seven metrics), andhistogram comparison`
  - `[G1|✓]` `doc_61dc1814c943_p004_0048`（Hwang 等 (2017b) p.4 · Methods）：提及算法结果经人工检查纠错，属人工核验的辅助背景 ｜ 引文：`The algorithm-produced floe split image was then manually scrutinized`
  - `[G1|✓]` `doc_530c6659f56e_p014_0097`（Nagi 等 (2021) p.14 · Results）：以目视对比红蓝圈标注分割差异，属定性验证方式 ｜ 引文：`Red ovals highlight segmentation results where both UNETand RES-UNET are unable to properly segment`

### D19（实验验证与边界惯例）· 当单景影像拟合浮冰数量较少，或浮冰跨越图像边界与 NoData 无效区域截断时，文献通常怎么处理？
- **核验后覆盖文献**：Denton和Timmermans (2022), 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…), 李伟 (2019)
  - `[G2|✓]` `doc_d0b0c63d848f_p004_0029`（Denton和Timmermans (2022) p.4 · Methods）：明确说明被图像边界截断的浮冰会被移除 ｜ 引文：`any floes cut off by the image borders are removed`
  - `[G2|✓]` `doc_c1573ef6b81c_p072_0205`（李伟 (2019) p.72 · Results）：说明使用剔除跨边界海冰后的图像统计完整浮冰 ｜ 引文：`使用剔除跨边界海冰后的图像`
  - `[G2|✓]` `doc_0b7628dec4a6_p050_0143`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.50 · Body）：明确剔除跨边界破碎浮冰，保留完整浮冰统计 ｜ 引文：`影像边界的破碎浮冰被去除,保留影像中面积完整的浮冰进行统计`
  - `[G1|✓]` `doc_ee0408ff1150_p005_0003`（李钦岚 (2017) p.5 · Introduction）：背景性描述剔除碎冰和不稳定小浮冰的方法 ｜ 引文：`对碎冰和不稳定小浮冰的剔除`
  - `[G1|✓]` `doc_ee0408ff1150_p014_0033`（李钦岚 (2017) p.14 · Methods）：提及剔除小于阈值的小块浮冰，涉及少量浮冰处理 ｜ 引文：`剔除图像中小于10000的小块浮冰`

### D20（实验验证与边界惯例）· FSD 幂律统计中面积或直径区间的上下限通常依据什么客观条件来设定？
- **核验后覆盖文献**：Denton和Timmermans (2022), Li 等 (2024), Stern 等 (2018a), Stern 等 (2018b), 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…)
  - `[G2|✓]` `doc_d0b0c63d848f_p001_0002`（Denton和Timmermans (2022) p.1 · Abstract）：给出幂律区间50平方米至5平方公里及分割阈值敏感性 ｜ 引文：`single power-law regime between floe areas 50 m[2] and 5 km[2]`
  - `[G2|✓]` `doc_d0b0c63d848f_p005_0050`（Denton和Timmermans (2022) p.5 · Methods）：给出分箱范围5平方米至100平方公里及每箱最少浮冰数要求 ｜ 引文：`from 5 m[2] to 100 km[2], witha minimum floe number requirement of 2 per bin`
  - `[G2|✓]` `doc_d0b0c63d848f_p007_0066`（Denton和Timmermans (2022) p.7 · Methods）：采用Clauset方法计算幂律行为统计下限amin，并说明面积下限5平方米 ｜ 引文：`a strict statistical lowerbound on power-law behavior must be computed for the observed distribution`
  - `[G2|✓]` `doc_6b47a26dca1c_p006_0042`（Li 等 (2024) p.6 · Methods）：指出观测区域受限导致大浮冰缺失，提出上截断幂律修正采样面积限制 ｜ 引文：`when the observation area is limited, large ice floes cannot be fully considered`
  - `[G2|✓]` `doc_48c0cc8caf1d_p006_0055`（Stern 等 (2018a) p.6 · Conclusion）：给出有限区间a≤x≤b上的上截断幂律形式及幂律区与衰减区 ｜ 引文：`a power-law density func­ tion on the finite interval a ≤ x ≤ b with exponent –α`
  - `[G2|✓]` `doc_3d7ff92c8cb7_p010_0083`（Stern 等 (2018b) p.10 · Results）：给出幂律拟合的具体上下限区间450至3000米及下限变化范围 ｜ 引文：`the FSD from TerraSAR-X images follows a power law over floe sizes from 450 to 3000 m`
  - `[G2|✓]` `doc_0b7628dec4a6_p069_0190`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.69 · Body）：说明观测区域受限使大尺寸偏离幂律，给出上截断幂律公式及Lr含义 ｜ 引文：`当观测区域受限,较大尺寸浮冰无法完全覆盖,累积分布频率通常会在大尺寸时偏离理想的幂律`
  - `[G1|✓]` `doc_48c0cc8caf1d_p003_0022`（Stern 等 (2018a) p.3 · Introduction）：[降级G1:引言段防二手转引] 说明上限b受浮冰物理尺寸极限和卫星图像无法捕捉最大浮冰限制 ｜ 引文：`there is a physical limit to the size of ice floes, and because satellite images are often unable to capture the largest floes`

### D21（实验验证与边界惯例）· 不同传感器空间分辨率差异以及图像重采样降尺度如何影响浮冰提取结果与尺度参数敏感性？
- **核验后覆盖文献**：Denton和Timmermans (2022), Hwang 等 (2017b), Hwang和Wang (2022), Stern 等 (2018a), Stern 等 (2018b)
  - `[G2|✓]` `doc_d0b0c63d848f_p001_0002`（Denton和Timmermans (2022) p.1 · Abstract）：指出FSD对分割阈值敏感并给出幂律指数范围 ｜ 引文：`the structure of the FSD is found to besensitive to a classification threshold value`
  - `[G2|✓]` `doc_61dc1814c943_p004_0045`（Hwang 等 (2017b) p.4 · Methods）：分析小浮冰低估因素并比较不同分辨率FSD指数 ｜ 引文：`FSD (exponent α) derived from TS-X SAR atlower resolution was reasonably comparable with thatfrom a higher resolution images`
  - `[G2|✓]` `doc_03cc0f3db8b5_p005_0044`（Hwang和Wang (2022) p.5 · Body）：说明图像分辨率限制及最小可提取浮冰尺寸 ｜ 引文：`This can be attributed to the limitation of the image resolution`
  - `[G2|✓]` `doc_03cc0f3db8b5_p013_0106`（Hwang和Wang (2022) p.13 · Discussion）：直接比较不同分辨率影像的浮冰尺度效应与幂律范围 ｜ 引文：`The scaling effects were examined by comparing the floe characteristics derived from imageswith different image resolutions`
  - `[G2|✓]` `doc_3d7ff92c8cb7_p008_0067`（Stern 等 (2018b) p.8 · Results）：测试浮冰识别算法对滤波尺度与腐蚀参数的敏感性 ｜ 引文：`We tested the sensitivity of the MODIS floe identification algorithm to two parameters`
  - `[G2|✓]` `doc_3d7ff92c8cb7_p008_0068`（Stern 等 (2018b) p.8 · Results）：说明参数变化如何改变二值图像结构及FSD斜率敏感性 ｜ 引文：`Changing the amount of erosion changes the ability of the algorithm to separate adjacent floes`
  - `[G2|✓]` `doc_3d7ff92c8cb7_p009_0073`（Stern 等 (2018b) p.9 · Results）：给出腐蚀半径变化对FSD斜率影响的定量敏感性结果 ｜ 引文：`We found that the RMS change in the slope of the FSDwas 6%`
  - `[G1|✓]` `doc_b8b541d7b22f_p009_0090`（Hwang 等 (2017a) p.9 · Results）：讨论分辨率差异非FND差异主因并提及像素下限与滤波 ｜ 引文：`This difference in FND is not due to any difference inimage resolution between the algorithm and GT`

### D03（概念与统计证据核查）· FSD 拟合中为什么用最大似然估计（MLE）替代对数分箱最小二乘法（LSF）？
- **核验后覆盖文献**：Clauset 等 (2009), Denton和Timmermans (2022), Stern 等 (2018a), Stern 等 (2018b), Toyota 等 (2025), Virkar和Clauset (2014), Horvat和Tziperman (2017)
  - `[G2|✓]` `doc_b73aede05194_p005_0033`（Clauset 等 (2009) p.5 · Methods）：给出MLE连续情形公式及大样本准确估计依据 ｜ 引文：`The method of choice for fitting parametrized models such as power-law distributions to observed data is the method of maximum likelihood`
  - `[G2|✓]` `doc_d0b0c63d848f_p007_0064`（Denton和Timmermans (2022) p.7 · Methods）：直接说明MLE不依赖分箱或拟合范围，优于最小二乘 ｜ 引文：`it does not rely on specifying bins or fitting ranges`
  - `[G2|✓]` `doc_84f74a27553b_p005_0047`（Horvat和Tziperman (2017) p.5 · Body）：MLE为识别幂律尾部起点与斜率最准确方法 ｜ 引文：`This method is the most accurate method for identifying the minimum floe size at which the tail begins, and the slope of the power-law tail`
  - `[G2|✓]` `doc_3d7ff92c8cb7_p006_0054`（Stern 等 (2018b) p.6 · Methods）：指出对数分箱OLS有偏，MLE无需分箱且为最小方差无偏估计 ｜ 引文：`The best method for determining the exponent is to usethe Maximum Likelihood Estimate (MLE), which does notrequire binning at all`
  - `[G2|✓]` `doc_c9ba0f5e7f39_p002_0031`（Toyota 等 (2025) p.2 · Results）：说明最小二乘拟合幂律导致α有偏，MLE为最小方差无偏估计 ｜ 引文：`the least squares fitting foranalyzing power-law data has been shown to lead to a biased estimate ofα`
  - `[G2|✓]` `doc_c9ba0f5e7f39_p002_0030`（Toyota 等 (2025) p.2 · Results）：对比两种方法并指出最小二乘导致α有偏 ｜ 引文：`the least squares fitting foranalyzing power-law data has been shown to lead to a biased estimate ofα`
  - `[G2|✓]` `doc_844564af3b2c_p009_0050`（Virkar和Clauset (2014) p.9 · Body）：图注显示MLE估计最准确，有时差异显著 ｜ 引文：`In all cases, the MLE is most accurate, sometimes dramatically so`
  - `[G1|✓]` `doc_d0b0c63d848f_p007_0068`（Denton和Timmermans (2022) p.7 · Methods）：给出MLE与LSF斜率差异约3%的定量对比 ｜ 引文：`mMLE differs from m byabout 3 % on average`

### D04（概念与统计证据核查）· 有限区间截断下海冰浮冰尺寸的累积分布（CCDF）为什么在大尺度端会向下弯曲？怎么区分截断假象与双幂律？
- **核验后覆盖文献**：Denton和Timmermans (2022), Stern 等 (2018a), Zhang 等 (2015), 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…), 李伟 (2019)
  - `[G2|✓]` `doc_d0b0c63d848f_p006_0056`（Denton和Timmermans (2022) p.6 · Methods）：指出凹向下行为也可能是多幂律区制的表现，直接回应区分问题 ｜ 引文：`thisconcave-down behavior may alternatively be a manifestation of the distribution of ice floe sizes having multiple power-law regimes`
  - `[G2|✓]` `doc_48c0cc8caf1d_p005_0043`（Stern 等 (2018a) p.5 · Conclusion）：直接指出向下弯曲无法立即区分截断幂律形式与欠采样 ｜ 引文：`we cannot immediately say whether the downward curvature is due to the mathematical form`
  - `[G2|✓]` `doc_48c0cc8caf1d_p005_0042`（Stern 等 (2018a) p.5 · Conclusion）：说明有限域欠采样导致双对数累积分布凹向下弯曲 ｜ 引文：`This under-sampling will lead to concavedown curvature in a log-log plot`
  - `[G2|✓]` `doc_dd7154e6603d_p009_0083`（Zhang 等 (2015) p.9 · Results）：解释大尺度端陡降源于大浮冰数量减少或采样限制 ｜ 引文：`This ‘‘falloff’’ from a power law in the model is due to decreasing number`
  - `[G2|✓]` `doc_dd7154e6603d_p014_0122`（Zhang 等 (2015) p.14 · Conclusion）：总结大尺度端偏离幂律可由上截断幂律描述 ｜ 引文：`the observed falloff behavior at the high end of the floe size range isdescribed by an upper truncated power law`
  - `[G2|✓]` `doc_c1573ef6b81c_p072_0205`（李伟 (2019) p.72 · Results）：指出遥感样本截断误差导致曲线向下弯曲，并解释掩模与分辨率影响 ｜ 引文：`这种现象的产生通常是由于遥感图像样本的截断误差造成的`
  - `[G2|✓]` `doc_0b7628dec4a6_p069_0190`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.69 · Body）：给出上截断幂律公式及拟合方法，直接回答截断修正 ｜ 引文：`由此Burroughs 和Tebbens 在2001 年提出上截断幂律函数研究浮冰尺寸分布`
  - `[G1|✓]` `doc_48c0cc8caf1d_p007_0071`（Stern 等 (2018a) p.7 · Conclusion）：讨论双幂律两段斜率及Toyota假说，属背景辨析 ｜ 引文：`hypothesized that the two dif­ ferent regimes of the FSD are due to wave-ice interaction`

### D05（概念与统计证据核查）· Clauset 的 KS 拟合优度检验在经验数据幂律分布检验中是如何计算和判定拒斥的？
- **核验后覆盖文献**：Clauset 等 (2009), Hwang 等 (2017b), Stern 等 (2018a), Stern 等 (2018b), Toyota 等 (2025), Virkar和Clauset (2014), 北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析
  - `[G2|✓]` `doc_61dc1814c943_p004_0050`（Hwang 等 (2017b) p.4 · Methods）：给出KS统计量最小化估计xmin及p值≥0.1判定准则 ｜ 引文：`if p-value ≥ 0.1, it is likely apower-law distribution; otherwise not`
  - `[G2|✓]` `doc_3d7ff92c8cb7_p007_0059`（Stern 等 (2018b) p.7 · Methods）：给出KS统计量重加权公式及bootstrap判定拒斥的具体步骤 ｜ 引文：`We then useda bootstrap method (as suggested in Clauset et al., 2009) to determine whether Dobs is so large`
  - `[G2|✓]` `doc_3d7ff92c8cb7_p007_0058`（Stern 等 (2018b) p.7 · Methods）：给出KS统计量定义D=max|S(x)-N(x)|及重加权公式 ｜ 引文：`D = max|S(x) – N(x)|, where S(x) is the CDF of the data and N(x) is the CDF of the power-law model`
  - `[G2|✓]` `doc_c9ba0f5e7f39_p006_0042`（Toyota 等 (2025) p.6 · Results）：给出KS统计量D=max|S(x)-N(x)|定义及拟合优度检验 ｜ 引文：`D is defined by D = max |S(x) −`
  - `[G2|✓]` `doc_844564af3b2c_p010_0056`（Virkar和Clauset (2014) p.10 · Body）：给出分箱数据KS统计量D=max|S(b)-P(b)|的定义式 ｜ 引文：`We choose ˆbmin as the value that minimizes D = max b≥bmin|S(b) −P(b|α,bmin)|`
  - `[G2|✓]` `doc_aa70a3c737ac_p041_0094`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.41 · Methods）：明确给出KS检验p值>0.1接受幂律、否则拒斥的判定准则 ｜ 引文：`当检验p 值>0.1 时接受 幂律分布假设,反之则判定不服从该分布`
  - `[G1|✓]` `doc_b73aede05194_p013_0089`（Clauset 等 (2009) p.13 · Body）：讨论KS方法估计α的渐近一致性，间接相关 ｜ 引文：`the KS method yieldsestimates of α that appear to be asymptotically consistent`
  - `[G1|✓]` `doc_b73aede05194_p014_0099`（Clauset 等 (2009) p.14 · Body）：提及KS方法可检验数据与最佳拟合模型一致性，属背景 ｜ 引文：`allows us to easily test the level of agreement between the data and the best-fit model`

### D08（概念与统计证据核查）· 平均卡尺直径（MCD）与等效圆直径在计算浮冰尺寸时各自是如何定义的，二者存在什么系统差异？
- **核验后覆盖文献**：Rothrock和Thorndike (1984), Stern 等 (2018b), Toyota 等 (2011), Zhang和Hughes (2023), 北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析
  - `[G2|✓]` `doc_3d7ff92c8cb7_p004_0036`（Stern 等 (2018b) p.4 · Methods）：详述卡尺直径与MCD定义 ｜ 引文：`Averaging over all orientations of thecalipers gives the mean caliper diameter`
  - `[G2|✓]` `doc_7ab231047a07_p010_0029`（Toyota 等 (2011) p.10 · Methods）：给出MCD定义及与等效圆直径的定量换算关系 ｜ 引文：`mcd : the average of caliper diameters in all orientations`
  - `[G2|✓]` `doc_c6bc98aeb0fd_p012_0112`（Zhang和Hughes (2023) p.12 · Results）：给出MCD定义及由面积换算的公式 ｜ 引文：`The MCD of an ice floe is the average over all angles of the distance between two parallel lines`
  - `[G2|✓]` `doc_aa70a3c737ac_p030_0073`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.30 · Methods）：对比等效圆直径与卡尺直径定义差异 ｜ 引文：`有学者将浮冰大小定义为与浮冰面积相同的圆的直径或者正方形的边长`
  - `[G1|✓]` `doc_866db5514368_p002_0025`（Lu 等 (2008) p.2 · Introduction）：[降级G1:引言段防二手转引] 明确MCD定义并对比圆与正方形情形 ｜ 引文：`For a circle, MCD simply equals the diameter; for a square, MCD is the intermediate between the length of a side and the diagonal.`
  - `[G1|✓]` `doc_31758b4b68c2_p010_0078`（Rothrock和Thorndike (1984) p.10 · Conclusion）：指出多种尺寸参数大致等效 ｜ 引文：`The several floe properties related to floe size that we considered (mean caliper diameter, perimeter, area, chord length, and diameter of inscribed circle) app`
  - `[G1|✓]` `doc_3d7ff92c8cb7_p005_0050`（Stern 等 (2018b) p.5 · Methods）：重复MCD定义，辅助说明 ｜ 引文：`Averaging over all orientations θ of the calipers gives themean caliper diameter`
  - `[G1|✓]` `doc_c1573ef6b81c_p052_0146`（李伟 (2019) p.52 · Results）：给出MCD几何定义背景 ｜ 引文：`MCD 是指相切于破碎海冰边缘的两条平行线绕其旋转`

### D09（多篇场景与机制分析）· 合成孔径雷达（SAR）与高分辨率光学影像在浮冰提取与冰水分割中各自面临什么噪声或云雾干扰挑战？
- **核验后覆盖文献**：Buckley 等 (2024), Hwang 等 (2017a), Nagi 等 (2021), Ren 等 (2015), Yang 等 (2026), 李钦岚 (2017)
  - `[G2|✓]` `doc_df4e0123a160_p007_0065`（Buckley 等 (2024) p.7 · Conclusion）：指出SAR受斑点、颗粒噪声及融水模糊回波限制 ｜ 引文：`suchas speckle, granular noise, and ambiguous returns when meltwater is present`
  - `[G2|✓]` `doc_c9b3db0fe29d_p001_0005`（Ren 等 (2015) p.1 · Abstract）：直接指出SAR受斑点噪声、分辨率限制，光学受光照环境干扰 ｜ 引文：`severe speckle noise and lack of features`
  - `[G2|✓]` `doc_c9b3db0fe29d_p001_0001`（Ren 等 (2015) p.1 · Abstract）：指出SAR海冰分割受低分辨率和严重斑点噪声挑战 ｜ 引文：`Processing sea-ice SAR images are challenging due topoor spatial resolution and severe speckle noise`
  - `[G2|✓]` `doc_c9b3db0fe29d_p001_0008`（Ren 等 (2015) p.1 · Abstract）：总结低分辨率与严重斑点噪声导致分割困难 ｜ 引文：`poorspatial resolution and heavy speckle noise`
  - `[G2|✓]` `doc_89fc474c3fe9_p001_0001`（Yang 等 (2026) p.1 · Abstract）：指出SAR浮冰识别受后向散射强度异质性影响 ｜ 引文：`suffer from thebackscatter intensity heterogeneity and limited automation`
  - `[G1|✓]` `doc_c0001414b5ce_p001_0010`（Chai 等 (2021) p.1 · Introduction）：[降级G1:引言段防二手转引] 指出SAR受严重斑点噪声和分辨率限制难检测小浮冰 ｜ 引文：`SAR suffers from severe speckle noiseand limited spatial resolution`
  - `[G1|✓]` `doc_b8b541d7b22f_p012_0109`（Hwang 等 (2017a) p.12 · Results）：提及SAR海冰影像呈Gamma分布难以常规分割 ｜ 引文：`SAR imagery acquired over sea ice areas often exhib­ its a Gamma-like image distribution`
  - `[G1|✓]` `doc_530c6659f56e_p002_0010`（Nagi 等 (2021) p.2 · Introduction）：[降级G1:引言段防二手转引] 明确SAR相干成像产生斑点噪声影响分类精度 ｜ 引文：`SAR images usually have intrinsic speckle noise due to the coherent nature`

### D10（多篇场景与机制分析）· 对于小于 1 米的极小浮冰，内部融化与孔隙率增加如何导致结构强度下降和波浪连锁碎裂？
- **核验后覆盖文献**：Toyota 等 (2011), Toyota 等 (2025)
  - `[G2|✓]` `doc_c9ba0f5e7f39_p008_0057`（Toyota 等 (2025) p.8 · Results）：直接给出小于0.9m浮冰热力破碎机制：吸热形成多孔结构导致破碎 ｜ 引文：`smaller ice floes tend to absorb heat moreefficiently from the surrounding seawater, resulting in more porousstructure, which eventually induces breakup`
  - `[G2|✓]` `doc_c9ba0f5e7f39_p008_0059`（Toyota 等 (2025) p.8 · Discussion）：指出0.9m以下FSD偏离幂律源于热力破碎，小浮冰快速融化 ｜ 引文：`thermodynamic breakup is responsible for the change in FSDbelow 0.9 m, and the rapid melting of small ice floes decreased the slope`
  - `[G2|✓]` `doc_c9ba0f5e7f39_p010_0082`（Toyota 等 (2025) p.10 · Conclusion）：结论总结小于0.9m浮冰偏离幂律因融化季热力破碎 ｜ 引文：`for floes smaller than 0.9 m, the observed FSD showed some deviation from the power law function`
  - `[G1|✓]` `doc_866db5514368_p006_0055`（Lu 等 (2008) p.6 · Body）：说明融化削弱冰体、大浮冰优先破碎，间接相关 ｜ 引文：`melting weakens the ice floes, andunder the same conditions the bigger floes are moresusceptible to breakage`
  - `[G1|✓]` `doc_7ab1299d90a8_p011_0028`（Toyota 等 (2006) p.11 · Discussion）：给出小于100m浮冰弯曲应变减小及最小破碎尺寸 ｜ 引文：`the minimum size of breakup can be estimated as 14, 24, and 33 m for 1, 2, and 3 m thick ice`
  - `[G1|✓]` `doc_7ab231047a07_p021_0063`（Toyota 等 (2011) p.21 · Discussion）：提及融化季海冰强度减弱影响破碎，属背景支持 ｜ 引文：`ice strength can be an important factor for f in the melting season when sea ice is significantly weakened due to melting`
  - `[G1|✓]` `doc_dd7154e6603d_p005_0048`（Zhang 等 (2015) p.5 · Methods）：说明波浪中大浮冰更易弯曲破碎、小浮冰随波 ｜ 引文：`larger floes are easier to break because they are subject to larger flexure-induced stresses or strains`
  - `[G1|✓]` `doc_c1573ef6b81c_p046_0130`（李伟 (2019) p.46 · Results）：提及内部融化与侧向融化同量级及波浪碰撞致碎 ｜ 引文：`海冰碎块侧向融化与内部融化具有相同的量级`

### D11（多篇场景与机制分析）· 针对短期强风、气旋或海浪破碎案例，文献如何利用多时相或重复观测影像展开动力学破碎机制讨论？
- **核验后覆盖文献**：Arntsen 等 (2015), Hwang 等 (2017b), Kohout 等 (2014)
  - `[G2|✓]` `doc_201c125e3f42_p001_0003`（Arntsen 等 (2015) p.1 · Methods）：多时相影像结合离散元模型揭示沿融池破碎机制 ｜ 引文：`breaking occurs along ponds and perpendicular to applied stress`
  - `[G2|✓]` `doc_201c125e3f42_p004_0029`（Arntsen 等 (2015) p.4 · Results）：影像分析给出夏季浮冰破碎两种关键机制 ｜ 引文：`A close examination of the imagery indicates the two key mechanisms driving the summer floe breaking`
  - `[G2|✓]` `doc_61dc1814c943_p007_0067`（Hwang 等 (2017b) p.7 · Methods）：利用多时相TS-X影像直接展示强风事件下浮冰断裂证据 ｜ 引文：`TS-X SM images, acquired during or right after this wind event, show clear evidence of fracturing`
  - `[G2|✓]` `doc_61dc1814c943_p012_0111`（Hwang 等 (2017b) p.12 · Methods）：对比两期影像给出强风致浮冰破碎为三块的直接视觉证据 ｜ 引文：`a large floe on which the center buoy was deployed isbroken into three floes between July 8 and 19`
  - `[G2|✓]` `doc_61dc1814c943_p013_0117`（Hwang 等 (2017b) p.13 · Methods）：多时相影像判定局地风强迫致破碎最明显于C2 ｜ 引文：`breakup (caused by local windforcing) is most evident at C2`
  - `[G1|✓]` `doc_201c125e3f42_p002_0013`（Arntsen 等 (2015) p.2 · Methods）：说明多时相镶嵌影像子集选取及热力控制破碎示例 ｜ 引文：`oneadditional image acquired on 2 August that provided visual, qualitative examples of pronounced thermodynamic control on floe breakup`
  - `[G1|✓]` `doc_9d9b973292b3_p001_0009`（Dumas-Lefebvre和Dumont (2023) p.1 · Abstract）：转述高分辨率影像记录波浪破碎大浮冰的动力学响应 ｜ 引文：`using high-resolution satellite imagery, how waves brokeup a very large ice floe into much smaller ones`
  - `[G1|✓]` `doc_c6ff04166c2d_p003_0026`（Herman 等 (2021) p.3 · Introduction）：[降级G1:引言段防二手转引] 用多源数据重建天气波浪冰情并论证波浪致破碎事件 ｜ 引文：`we argue that the three different “populations” of floes visible in the image originate from individual wave-induced breakup events`

### D22（多篇场景与机制分析）· 在南极边缘冰区（Antarctic MIZ）冬季扩张与波浪破碎期间，饼状冰或碎冰的尺寸与形状呈现什么分布特征？
- **核验后覆盖文献**：Alberello 等 (2019), Toyota 等 (2011), Womack 等 (2024)
  - `[G2|✓]` `doc_197078948a96_p001_0004`（Alberello 等 (2019) p.1 · Abstract）：直接给出南极MIZ冬季饼状冰尺寸分布定量结果与双斜率特征 ｜ 引文：`50 % of the sea ice area is made up of floeswith diameters of 2.3–4 m`
  - `[G2|✓]` `doc_7ab231047a07_p003_0003`（Toyota 等 (2011) p.3 · Abstract）：南极MIZ晚冬实测浮冰尺寸2–100m及尺度不变与状态转变 ｜ 引文：`The floe sizes ranged from 2 to 100 m`
  - `[G2|✓]` `doc_bae60bdde78e_p001_0009`（Womack 等 (2024) p.1 · Abstract）：给出冬季饼状冰近似圆形、直径1–10m的分布特征 ｜ 引文：`roughly circular and mobile floes 1–10 m indiameter`
  - `[G1|✓]` `doc_197078948a96_p002_0015`（Alberello 等 (2019) p.2 · Introduction）：[降级G1:引言段防二手转引] 描述南极冬季饼状冰圆形及0.3–3m特征直径 ｜ 引文：`composed of pancake floes of roughly circular shape andcharacteristic diameters of 0.3–3 m`
  - `[G1|✓]` `doc_201c125e3f42_p001_0004`（Arntsen 等 (2015) p.1 · Introduction）：背景描述夏季MIZ浮冰由大板块变为离散圆形碎块 ｜ 引文：`an ensemble of discrete rounded floes in the summer`
  - `[G1|✓]` `doc_3549990c9f37_p001_0002`（Horvat (2022) p.1 · Introduction）：背景说明MIZ由厘米至数十公里浮冰镶嵌组成 ｜ 引文：`a mosaic of individual floes that range in horizontal extent from centimetres to tens of kilometres`
  - `[G1|✓]` `doc_3549990c9f37_p002_0012`（Horvat (2022) p.2 · Introduction）：背景描述MIZ浮冰尺寸形状跨越厘米至公里 ｜ 引文：`these floes span a scale range from centimetres to kilometres`
  - `[G1|✓]` `doc_0a4fb7d98e54_p001_0007`（Horvat和Tziperman (2015) p.1 · Abstract）：背景描述浮冰尺寸从毫米冰晶到数百公里范围 ｜ 引文：`Floes canvary dramatically in size, ranging from newly formed frazilcrystals millimeters in size`

### D06（数据口径与写作规范）· 浮冰周长密度（FPD）是如何定义的？它与海冰侧向融化和模式预报高估有何关系？
- **核验后覆盖文献**：Wang 等 (2023), Bateson 等 (2020), Horvat (2022), Horvat 等 (2019)
  - `[G2|✓]` `doc_909dac270d49_p007_0085`（Bateson 等 (2020) p.7 · Methods）：定义周长密度ρP为单位冰面积冰边缘长度，侧向融化正比于总周长 ｜ 引文：`perimeter density, ρP, which is the length of the ice edge per unit area`
  - `[G2|✓]` `doc_3549990c9f37_p007_0055`（Horvat (2022) p.7 · Body）：讨论侧向融化项及模式中浮冰半径假设过大导致影响被低估 ｜ 引文：`This scale is too large for direct lateral melting to have an appreciable impact`
  - `[G2|✓]` `doc_88fa700615e5_p004_0040`（Horvat 等 (2019) p.4 · Body）：给出浮冰周长密度P的积分定义式 ｜ 引文：`the floe perimeter per ice area, a measure of sea ice fragmentation`
  - `[G2|✓]` `doc_846f3e1b08a7_p005_0054`（Wang 等 (2023) p.5 · Methods）：给出FPD定义：单位冰面积浮冰周长，与n(r)成正比 ｜ 引文：`Perimeter density distribution isdefined here as the perimeter of floes per unit ice area`
  - `[G2|✓]` `doc_846f3e1b08a7_p005_0055`（Wang 等 (2023) p.5 · Methods）：指出P与热力学过程相关，是评估FSD模型的重要指标 ｜ 引文：`P is more related to the thermodynamic processes of sea ice floes`
  - `[G1|✓]` `doc_aa70a3c737ac_p011_0027`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.11 · Introduction）：FSD为海冰热力学关键参数，用于计算融化速率 ｜ 引文：`海冰模型通常通过参数化浮冰破碎机 制估算浮冰尺寸分布,进而计算热力学融化速率`
  - `[G1|✓]` `doc_c1573ef6b81c_p081_0230`（李伟 (2019) p.81 · Conclusion）：面积融化速率与单位面积周长融化速率呈线性关系 ｜ 引文：`海冰面积融化速率与单位面积周长融化速率呈线性关系`
  - `[G1|✓]` `doc_c1573ef6b81c_p082_0235`（李伟 (2019) p.82 · Conclusion）：分形维数为侧向融化关键参数，提供背景支持 ｜ 引文：`分形维数D 是海冰热力学中侧向融化的关键参数`

### D07（数据口径与写作规范）· 提取圆度、长短轴比、坚实度（solidity）等单体浮冰形态学指标后，文献通常用来揭示什么季节演化或破碎意义？
- **核验后覆盖文献**：Hwang和Wang (2022), Li 等 (2024), Toyota 等 (2011), 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…), 李伟 (2019), 罗丽程 (2018)
  - `[G2|✓]` `doc_6b47a26dca1c_p007_0051`（Li 等 (2024) p.7 · Results）：给出圆度数值范围并解释融化碰撞使浮冰趋圆 ｜ 引文：`melting and collisions between floescause the corners and edges of the floes to deteriorate; consequently, the floes becomeprogressively circle`
  - `[G2|✓]` `doc_c1573ef6b81c_p052_0145`（李伟 (2019) p.52 · Results）：定义圆度并说明其反映破碎海冰棱角与圆滑程度 ｜ 引文：`破碎海冰棱角越多,其圆度值越偏离1;反之,棱角越少其圆度值越接近于1,表示海冰越圆滑`
  - `[G2|✓]` `doc_0b7628dec4a6_p005_0004`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.5 · Body）：提取长短轴、圆度等参数并分析融化期变化规律 ｜ 引文：`对于海冰演变过程中的面积、周长、长短轴、平均钳测直径、离心率、纵横比和圆度这些重要参数进行提取,并分析参数的变化规律`
  - `[G2|✓]` `doc_0b7628dec4a6_p056_0159`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.56 · Body）：直接解释圆度、纵横比、离心率如何刻画融化期形态演化及破碎意义 ｜ 引文：`圆度阶段性上升表明边缘圆滑化，而离心率稳定性则印证大尺寸海冰椭圆性状在融化过程中的抗形变能力`
  - `[G2|✓]` `doc_cafefa3e4f14_p054_0163`（罗丽程 (2018) p.54 · Methods）：解释圆度作为形状指标反映侧向融化与易破碎性 ｜ 引文：`浮冰的圆度越大,说明其形状越复杂,偏离圆形也越大,也越容易破碎、分离`
  - `[G1|✓]` `doc_201c125e3f42_p001_0001`（Arntsen 等 (2015) p.1 · Methods）：指出FSD用于考察夏季融化期冰盖转变 ｜ 引文：`Floe size distribution (FSD) is a critical parameter used to examine this change as the ice cover transitions from large rectilinear plates in spring to an ense`
  - `[G1|✓]` `doc_df4e0123a160_p001_0002`（Buckley 等 (2024) p.1 · Abstract）：描述海冰由大板块向夏季小浮冰的季节演化 ｜ 引文：`Arctic sea ice cover evolves seasonally from largeplates separated by long, linear leads in the winter to a mosaic of smaller sea ice floes in the summer`
  - `[G1|✓]` `doc_03cc0f3db8b5_p013_0110`（Hwang和Wang (2022) p.13 · Discussion）：提出FSD季节生命周期三阶段概念 ｜ 引文：`the seasonal life cycleof the floe size distribution can be conceptualized in three stages`

### D12（数据口径与写作规范）· 在分析浮冰尺寸分布参数与海冰密集度（SIC）的关系时，文献采用何种来源的 SIC 数据来研究冰水环境影响？
- **核验后覆盖文献**：Denton和Timmermans (2022), Wang 等 (2023), 北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析
  - `[G2|✓]` `doc_d0b0c63d848f_p002_0021`（Denton和Timmermans (2022) p.2 · Methods）：明确说明SIC由图像计算并与被动微波卫星数据比较 ｜ 引文：`This is compared with SIC from passive microwave satellite data`
  - `[G2|✓]` `doc_d0b0c63d848f_p002_0022`（Denton和Timmermans (2022) p.2 · Methods）：给出SIC数据具体来源NOAA/NSIDC被动微波产品 ｜ 引文：`SIC from passive microwave data is from the National Oceanic and Atmospheric Administration/National Snow and Ice Data Center`
  - `[G2|✓]` `doc_846f3e1b08a7_p003_0035`（Wang 等 (2023) p.3 · Methods）：明确采用NSIDC SIC用于模型观测对比 ｜ 引文：`we only applied the NSIDC SIC for the model–observation comparison`
  - `[G2|✓]` `doc_846f3e1b08a7_p010_0092`（Wang 等 (2023) p.10 · Methods）：说明对比使用NSIDC SIC与ASI SIC数据 ｜ 引文：`against the NSIDC SIC and ASI SIC`
  - `[G2|✓]` `doc_aa70a3c737ac_p020_0051`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.20 · Methods）：明确采用AMSR2/ASI被动微波SIC数据及来源 ｜ 引文：`采用的 海冰密集度数据为AMSR2/ASI`
  - `[G1|✓]` `doc_846f3e1b08a7_p007_0077`（Wang 等 (2023) p.7 · Methods）：讨论FSD模型对SIC依赖但未给数据来源 ｜ 引文：`The FSD models considered in this study include parameterisations with dependencies on SIC`
  - `[G1|✓]` `doc_aa70a3c737ac_p051_0110`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.51 · Methods）：涉及SIC与浮冰尺寸相关性分析但未说明数据来源 ｜ 引文：`为了探讨2018–2020 年三个环境参数(海冰密集度数据、2m 气温数据以及风速数 据)对于浮冰尺寸结果的影像`
  - `[G1|✓]` `doc_0b7628dec4a6_p066_0184`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.66 · Body）：提及海冰密集度作为环境因素数据源但未给具体来源 ｜ 引文：`选取与浮冰尺寸分布相关的四个环境因素,气温、风速、海平面气压和海冰密集 度`

### D23（数据口径与写作规范）· 在大样本逐景 FSD 统计分析中，文献如何报告跨场景中位数/分位数或处理影像空间重叠自相关问题？
- **核验后覆盖文献**：Stern 等 (2018a), Stern 等 (2018b), Wang 等 (2023), Yang 等 (2026)
  - `[G2|✓]` `doc_48c0cc8caf1d_p004_0039`（Stern 等 (2018a) p.4 · Conclusion）：专门讨论采样与分箱问题及有限尺寸效应 ｜ 引文：`In dealing with real floe size data, sampling issues mustbe considered`
  - `[G2|✓]` `doc_89fc474c3fe9_p007_0077`（Yang 等 (2026) p.7 · Results）：明确用分离距离避免影像块重叠，直接回应自相关 ｜ 引文：`spatially and uniformly sampled with a predefined separation distance to avoid overlapping`
  - `[G1|✓]` `doc_b8b541d7b22f_p020_0176`（Hwang 等 (2017a) p.20 · Conclusion）：讨论大影像FSD统计有效性，涉及样本量 ｜ 引文：`When we examined the validity of FSD statistics from alarger (30 × 30 km) image`
  - `[G1|✓]` `doc_48c0cc8caf1d_p001_0003`（Stern 等 (2018a) p.1 · Introduction）：报告250余景影像FSD幂律统计，属大样本背景 ｜ 引文：`we analyzed over 250 satellite images from NASA’s Moderate Resolution Imaging Spectroradiometer`
  - `[G1|✓]` `doc_48c0cc8caf1d_p001_0004`（Stern 等 (2018a) p.1 · Introduction）：报告统计拟合检验与月均指数季节循环 ｜ 引文：`according to a statistical goodness-of-fit test`
  - `[G1|✓]` `doc_48c0cc8caf1d_p003_0029`（Stern 等 (2018a) p.3 · Introduction）：说明同一影像多区域分别计数的采样规则 ｜ 引文：`When several regions from the same image wereanalyzed separately, each region was counted as a separate image`
  - `[G1|✓]` `doc_48c0cc8caf1d_p003_0027`（Stern 等 (2018a) p.3 · Introduction）：讨论最大浮冰欠采样有限尺寸效应 ｜ 引文：`the largest floes are under-sampled due to the finite size of the domain`
  - `[G1|✓]` `doc_3d7ff92c8cb7_p001_0004`（Stern 等 (2018b) p.1 · Introduction）：提及大范围时空采样与幂律拟合，属背景支持 ｜ 引文：`This study covers a larger spatial and temporal sampling space`

### D13（特定文献精准核查）· Zhang 和 Hughes 2023 自己采用的弱监督深度学习浮冰分割方案是什么？
- **核验后覆盖文献**：Zhang和Hughes (2023)
  - `[G2|✓]` `doc_c6bc98aeb0fd_p001_0003`（Zhang和Hughes (2023) p.1 · Abstract）：摘要直接说明采用深度学习语义分割网络并用经典图像处理自动标注弱监督方案 ｜ 引文：`classical image processing technique is applied to automatically label ice floes`
  - `[G1|✓]` `doc_71efab5add0c_p002_0024`（Passerotti 等 (2026) p.2 · Introduction）：仅提及Zhang & Hughes 2023浮冰表征应用有前景，属背景转述 ｜ 引文：`Applications specifically aimed at floecharacterization have shown promising results`
  - `[G1|✓]` `doc_c6bc98aeb0fd_p006_0065`（Zhang和Hughes (2023) p.6 · Methods）：仅概述方法分DL训练与浮冰图像处理两部分，缺具体细节 ｜ 引文：`The implementation of the our proposed approach is divided into two parts`
  - `[G1|✓]` `doc_0b7628dec4a6_p030_0093`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.30 · Introduction）：[降级G1:非点名原文献转述] 转述Zhang等用语义分割网络加经典图像处理自动标记MIZ并训练模型 ｜ 引文：`采用深 度学习语义分割网络快速且自适应地实现冰块实例分割任务`

### D14（特定文献精准核查）· Denton 和 Timmermans 2022 在加拿大海盆研究中如何设定统计区间上下限并剔除融池伪影？
- **核验后覆盖文献**：Denton和Timmermans (2022)
  - `[G2|✓]` `doc_d0b0c63d848f_p004_0030`（Denton和Timmermans (2022) p.4 · Methods）：明确给出FSD分析的面积上下限5 m²至100 km² ｜ 引文：`consider floe areas over the range of 5 m[2] to 100 km[2]`
  - `[G2|✓]` `doc_d0b0c63d848f_p004_0042`（Denton和Timmermans (2022) p.4 · Methods）：给出选择较大阈值以界定小浮冰边界的方法 ｜ 引文：`choose a threshold value that is sufficiently large that small-floe`
  - `[G2|✓]` `doc_d0b0c63d848f_p005_0047`（Denton和Timmermans (2022) p.5 · Methods）：说明阈值选取及迭代调整以剔除融池伪影 ｜ 引文：`the local minimum between two local maxima (dark ice ormelt ponds and bright ice)`
  - `[G1|✓]` `doc_df4e0123a160_p002_0023`（Buckley 等 (2024) p.2 · Methods）：转述Denton算法并引入自适应阈值，背景支持 ｜ 引文：`Building on the work in Denton and Timmermans (2022), we develop a new algorithm`
  - `[G1|✓]` `doc_d0b0c63d848f_p005_0045`（Denton和Timmermans (2022) p.5 · Methods）：展示不同灰度阈值分割对比，辅助理解阈值设定 ｜ 引文：`obtained by applying grayscale thresholds (on a scale of 0 to 1) of 0.15, 0.3, 0.4, 0.5, and 0.7`
  - `[G1|✓]` `doc_d0b0c63d848f_p005_0052`（Denton和Timmermans (2022) p.5 · Methods）：涉及FSD上限对累积分布形态的影响，部分相关 ｜ 引文：`when the maximum floe size has some finite upper bound`
  - `[G1|✓]` `doc_d0b0c63d848f_p006_0060`（Denton和Timmermans (2022) p.6 · Methods）：讨论高阈值导致过分割的副作用，属背景支持 ｜ 引文：`A potentially undesirable effect of a high threshold is thatlarger floes may be incorrectly divided into multiple floes`
  - `[G1|✓]` `doc_ba557f17acec_p001_0009`（Wang 等 (2024) p.1 · Introduction）：提及单一阈值估计困难，间接支持阈值设定背景 ｜ 引文：`the presence of significant intensity variabilities and high speckle noise presents a challenge`

### D15（特定文献精准核查）· 李钦岚 2017 针对极化 SAR 流冰区大块接触性浮冰分离如何用凸包周长和纹理特征切断弱连接？
- **核验后覆盖文献**：李钦岚 (2017)
  - `[G2|✓]` `doc_ee0408ff1150_p041_0098`（李钦岚 (2017) p.41 · Methods）：具体说明凸包提取替代轮廓周长以缩小圆形度误差 ｜ 引文：`使用凸包提取技术, 将海冰的外部轮廓用凸包代替`
  - `[G2|✓]` `doc_ee0408ff1150_p073_0170`（李钦岚 (2017) p.73 · Conclusion）：详述纹理特征提取、筛选与SVM多特征融合分类分离弱连接区域 ｜ 引文：`利用支持向量机进行多特征融合分类`
  - `[G1|✓]` `doc_ee0408ff1150_p005_0003`（李钦岚 (2017) p.5 · Introduction）：[降级G1:引言段防二手转引] 直接概述凸包优化周长、纹理特征多特征融合分类分离大块弱连接浮冰的方法 ｜ 引文：`利用凸包提取技术优化浮冰的周长信息`
  - `[G1|✓]` `doc_ee0408ff1150_p008_0016`（李钦岚 (2017) p.8 · Introduction）：目录列出凸包提取、圆形度及纹理特征分析章节 ｜ 引文：`3.3.2 凸包提取32 目录 3.3.3 圆形度指标33`
  - `[G1|✓]` `doc_ee0408ff1150_p015_0035`（李钦岚 (2017) p.15 · Methods）：流程图列出纹理特征提取与SVM分类区分大块弱连接浮冰 ｜ 引文：`纹理特征提取与选择 SVM分类区分大块弱连接浮冰`
  - `[G1|✓]` `doc_ee0408ff1150_p016_0036`（李钦岚 (2017) p.16 · Methods）：章节安排提及用纹理特征组合分离大块接触性浮冰 ｜ 引文：`利用多个纹理特征组合的方式实现分离大块接触 性浮冰的目的`
  - `[G1|✓]` `doc_ee0408ff1150_p061_0147`（李钦岚 (2017) p.61 · Conclusion）：总结多特征融合分类可识别弱连接，属辅助背景 ｜ 引文：`多特征融合分类不仅能区分出两块独立的浮冰相接触形成的弱连接的情况`
  - `[G1|✓]` `doc_ee0408ff1150_p072_0167`（李钦岚 (2017) p.72 · Conclusion）：结论验证纹理特征融合可找出弱连接区域，属辅助支持 ｜ 引文：`结果证明本文选择的进行特征融合的纹理特征量是可靠的`

### D24（特定文献精准核查）· Hutter 和 Bitz 2026 如何利用 SAR 影像将浮冰尺寸演变与海冰形变历史联系起来？
- **核验后覆盖文献**：Hutter和Bitz (2026)
  - `[G2|✓]` `doc_415414e5a3ff_p003_0016`（Hutter和Bitz (2026) p.3 · Body）：明确说明用SAR影像同步估计浮冰尺寸与形变，研究断裂对浮冰尺寸演变的影响 ｜ 引文：`we present concurrent floe size and deformation estimates from SAR-images`
  - `[G2|✓]` `doc_415414e5a3ff_p003_0020`（Hutter和Bitz (2026) p.3 · Methods）：给出利用SAR后向散射分类冰水测浮冰尺寸并结合漂移形变的具体方法 ｜ 引文：`The backscatter information of the images is used to classify ice and open water to measure floe sizes`
  - `[G2|✓]` `doc_415414e5a3ff_p016_0112`（Hutter和Bitz (2026) p.16 · Methods）：说明可关联SAR形变与冰水掩膜两类数据，聚焦强辐散漂移区 ｜ 引文：`we can link these two SAR derived data sources of deformation and ice-ocean masks`

### T03（方法与参数依据）· 如何利用距离变换结合梯度矢量流（GVF Snake）主动轮廓模型自动定位种子点并收敛粘连浮冰边界？
- **核验后覆盖文献**：Passerotti 等 (2026), Zhang和Hughes (2023), Zhang和Skjetne (2015)
  - `[G2|✓]` `doc_71efab5add0c_p009_0073`（Passerotti 等 (2026) p.9 · Body）：说明用距离变换选半径使轮廓在物体内，再应用GVF snake扩展识别边界 ｜ 引文：`Using thedistance transform, radii are chosen so that contours remain within the objects`
  - `[G2|✓]` `doc_c6bc98aeb0fd_p004_0038`（Zhang和Hughes (2023) p.4 · Body）：明确用距离图和区域极大值自动定位初始轮廓作为snake起点 ｜ 引文：`This method first uses the distance map and regional maxima of the binarized MIZ image to automatically locatethe initial contours`
  - `[G2|✓]` `doc_c6bc98aeb0fd_p004_0039`（Zhang和Hughes (2023) p.4 · Body）：描述对每个初始轮廓运行GVF snake找边界并叠加分离粘连浮冰 ｜ 引文：`Then the GVF snake is run on eachinitial contour to find floe boundaries`
  - `[G2|✓]` `doc_e4b59af71a5b_p001_0003`（Zhang和Skjetne (2015) p.1 · Abstract）：摘要直接说明距离变换初始化GVF snake自动检测浮冰的完整方法 ｜ 引文：`an initialization based on thedistance transform is proposed to detect individual ice floes`
  - `[G2|✓]` `doc_e4b59af71a5b_p005_0051`（Zhang和Skjetne (2015) p.5 · Methods）：描述初始化轮廓后运行GVF snake识别浮冰边界并分离粘连浮冰 ｜ 引文：`After initializing the contours, the GVF snake algorithm isrun on each contour to identify the floe boundary`
  - `[G1|✓]` `doc_71efab5add0c_p007_0060`（Passerotti 等 (2026) p.7 · Body）：讨论主动轮廓初始化重要性并引入自动轮廓生成器，属背景 ｜ 引文：`To eliminate the need formanual initialization, an automated contour generator is introduced`
  - `[G1|✓]` `doc_ba557f17acec_p004_0037`（Wang 等 (2024) p.4 · Methods）：提及EDT分离粘连圆状浮冰有效，但侧重分水岭背景 ｜ 引文：`This strategy was effective in separating theconnected and roughly rounded ice floes`
  - `[G1|✓]` `doc_c6bc98aeb0fd_p007_0070`（Zhang和Hughes (2023) p.7 · Methods）：说明用GVF snake方法全自动标记浮冰，但未给具体步骤 ｜ 引文：`Our MIZ images were fed into the GVF snake-based methodto “label” individual ice floes and floe boundaries`

### T04（方法与参数依据）· 基于 Segment Anything Model（SAM）的视觉基础模型在近景海冰浮冰分割中如何与其他方法结合修正边界？
- **核验后覆盖文献**：Passerotti 等 (2026)
  - `[G2|✓]` `doc_71efab5add0c_p017_0145`（Passerotti 等 (2026) p.17 · Methods）：对比SAM与GVF及组合SAM-GVF的分割边界差异 ｜ 引文：`combined SAM‐GVF (h)`
  - `[G1|✓]` `doc_71efab5add0c_p001_0011`（Passerotti 等 (2026) p.1 · Introduction）：[降级G1:引言段防二手转引] 直接指出SAM与GVF主动轮廓结合可修正浮冰边界 ｜ 引文：`Combining the Segment Anything Model and gradient vector flow activecontours refines floe boundaries`
  - `[G1|✓]` `doc_71efab5add0c_p016_0143`（Passerotti 等 (2026) p.16 · Methods）：评估SAM-P精度效率，涉及边界图像但未详述结合修正 ｜ 引文：`SAM‐P provides the best overall balance of accuracy and computational efficiency`
  - `[G1|✓]` `doc_89fc474c3fe9_p002_0023`（Yang 等 (2026) p.2 · Introduction）：背景介绍SAM用于近景海冰浮冰分割 ｜ 引文：`applied SAM to sea ice floe segmentation in close-range optical imagery`
  - `[G1|✓]` `doc_89fc474c3fe9_p002_0024`（Yang 等 (2026) p.2 · Introduction）：转述SAM在近景光学影像浮冰分割的表现与局限 ｜ 引文：`prompt-driven SAM achieved an optimal balance between segmentation accuracy and computational efficiency`

### T05（方法与参数依据）· 针对 SAR 图像斑点噪声导致浮冰边缘模糊，如何将卷积条件随机场（Conv-CRF）接入 U-Net 进行端到端边缘细化？
- **核验后覆盖文献**：Nagi 等 (2021), Yang 等 (2026)
  - `[G2|✓]` `doc_530c6659f56e_p001_0003`（Nagi 等 (2021) p.1 · Abstract）：直接描述Conv-CRF与RES-UNET结合及端到端训练，核心回答接入方式 ｜ 引文：`The whole pipeline is trained end-to-end using a dual loss function.`
  - `[G2|✓]` `doc_530c6659f56e_p008_0050`（Nagi 等 (2021) p.8 · Methods）：具体说明U-Net输出作为unary输入Conv-CRF并端到端训练流程 ｜ 引文：`pixelwise segmentation maps from the base network are fed to the Conv-CRF network as the unary`
  - `[G1|✓]` `doc_530c6659f56e_p004_0030`（Nagi 等 (2021) p.4 · Methods）：仅介绍斑点噪声成因与降采样预处理，未涉及Conv-CRF接入 ｜ 引文：`SAR images have a grainy ‘salt and pepper’ appearance, also called speckle noise`
  - `[G1|✓]` `doc_89fc474c3fe9_p003_0037`（Yang 等 (2026) p.3 · Methods）：分析斑点噪声对浮冰识别的影响机制，提供背景支持 ｜ 引文：`pixel-level speckle noiseand region-scale heterogeneous patches`

### T16（方法与参数依据）· 核图割（Kernel Graph Cut, KGC）如何适应高分辨率 SAR 影像 Gamma 统计分布并配合逆距离变换实现冰水与浮冰提取？
- **核验后覆盖文献**：Hwang 等 (2017a), Hwang 等 (2017b), Wang 等 (2023)
  - `[G2|✓]` `doc_b8b541d7b22f_p002_0022`（Hwang 等 (2017a) p.2 · Results）：指出SAR分布可为Gamma，KGC可适应任意分布，直接回应问题核心 ｜ 引文：`SAR image dis­ tribution can vary from Gaussian to Gamma`
  - `[G2|✓]` `doc_b8b541d7b22f_p012_0113`（Hwang 等 (2017a) p.12 · Results）：说明KGC适应Gamma分布且k选择依赖分布，给出参数设定 ｜ 引文：`SAR imagery often exhib­ its a Gamma-like distribution`
  - `[G2|✓]` `doc_61dc1814c943_p004_0042`（Hwang 等 (2017b) p.4 · Methods）：明确KGC分割水冰并配合距离变换与分水岭拆分浮冰 ｜ 引文：`Kernel Graph Cuts (KGC) to segment SAR imagery into water-ice regions`
  - `[G2|✓]` `doc_846f3e1b08a7_p003_0031`（Wang 等 (2023) p.3 · Methods）：完整描述KGC分割水冰配合距离变换与分水岭的流程 ｜ 引文：`The algorithm combines speckle filtering, kernel graph cutting (KGC)`
  - `[G1|✓]` `doc_b8b541d7b22f_p014_0128`（Hwang 等 (2017a) p.14 · Results）：给出KGC参数k取值及预处理设置，属辅助参数信息 ｜ 引文：`The kernel graph cuts (KGC) parameter k for (a) is k = 3`
  - `[G1|✓]` `doc_61dc1814c943_p004_0045`（Hwang 等 (2017b) p.4 · Methods）：讨论KGC平滑导致小浮冰细节丢失，属辅助背景 ｜ 引文：`smoothness in KGC`
  - `[G1|✓]` `doc_530c6659f56e_p003_0022`（Nagi 等 (2021) p.3 · Introduction）：转述Hwang用KGC分割水冰并配合距离变换分水岭，背景支持 ｜ 引文：`Kernel Graph Cuts (KGC) [48] for ice–water segmentation`
  - `[G1|✓]` `doc_846f3e1b08a7_p003_0033`（Wang 等 (2023) p.3 · Methods）：提及用距离变换与分水岭拆分浮冰边界，部分相关 ｜ 引文：`usingdistance transformation and watershed transformation`

### T11（实验验证与边界惯例）· 中文学位论文中如何利用凹点角点（CTAR）几何约束画线或 Sentinel-1 纹理特征分离北极海冰与浮冰？
- **核验后覆盖文献**：北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析, 李钦岚 (2017), 罗丽程 (2018)
  - `[G2|✓]` `doc_aa70a3c737ac_p028_0068`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.28 · Methods）：给出CTAR算子角点检测的具体几何计算原理与公式 ｜ 引文：`CTAR 算子具体计算原理如下: 对于给定的轮廓曲线,考虑每一个轮廓点`
  - `[G2|✓]` `doc_cafefa3e4f14_p062_0184`（罗丽程 (2018) p.62 · Methods）：给出GLCM纹理特征窗口参数选择与可分性分析 ｜ 引文：`将纹理特征提取的窗口分别设为15×15、19×19、23×23、27×27`
  - `[G2|✓]` `doc_cafefa3e4f14_p066_0194`（罗丽程 (2018) p.66 · Methods）：给出GLCM纹理特征具体参数设定与SVM分类流程 ｜ 引文：`选取以下GLCM 参数计算纹理特征:窗口大小27 ×27、方向45°`
  - `[G1|✓]` `doc_415414e5a3ff_p004_0031`（Hutter和Bitz (2026) p.4 · Methods）：利用SAR后向散射区分冰水并计算浮冰尺寸分布 ｜ 引文：`We use the backscatter of the SAR image to distinguish ice and ocean`
  - `[G1|✓]` `doc_3d7ff92c8cb7_p004_0032`（Stern 等 (2018b) p.4 · Methods）：给出冰水二值化局部阈值方法，属分离背景 ｜ 引文：`Create a binary image to separate ice and water`
  - `[G1|✓]` `doc_aa70a3c737ac_p022_0056`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.22 · Methods）：介绍U-Net冰水分类框架，与纹理/几何分离相关但非核心 ｜ 引文：`本研究以U-Net 神经网络结构作为基本框架`
  - `[G1|✓]` `doc_aa70a3c737ac_p055_0118`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.55 · Methods）：概述Sentinel-1浮冰提取算法与形态学分割，属背景支持 ｜ 引文：`Sentinel-1 SAR 影像数据的浮冰提取算法`
  - `[G1|✓]` `doc_ee0408ff1150_p014_0034`（李钦岚 (2017) p.14 · Methods）：描述纹理特征提取与SVM融合分类流程，属方法背景 ｜ 引文：`将提取的纹理特征量进行线性融合,利用支持向量机进行多特征融合分类`

### T17（实验验证与边界惯例）· 光学图像阈值分割中融池或阴影导致的极小伪浮冰（artifact floes）如何影响双对数分布形态？
- **核验后覆盖文献**：Denton和Timmermans (2022), Li 等 (2024), Passerotti 等 (2026)
  - `[G2|✓]` `doc_d0b0c63d848f_p004_0041`（Denton和Timmermans (2022) p.4 · Methods）：具体描述伪浮冰成因及矩形边缘特征，属一手机制分析 ｜ 引文：`artifact floes emerge where smallfloes are ill defined or where a few surface features have survived low-threshold classification`
  - `[G2|✓]` `doc_d0b0c63d848f_p005_0047`（Denton和Timmermans (2022) p.5 · Methods）：讨论阈值选择与伪浮冰产生，直接关联分割阈值对伪浮冰的影响 ｜ 引文：`The filling step also acts to alleviate emergence of artifact floes`
  - `[G2|✓]` `doc_d0b0c63d848f_p006_0059`（Denton和Timmermans (2022) p.6 · Methods）：直接说明伪浮冰尺度导致FSD斜率虚假变化及阈值调整可消除 ｜ 引文：`a higher threshold choice eliminates the spurious change in FSD slope caused by such floe misidentifications around thisartifact scale`
  - `[G2|✓]` `doc_71efab5add0c_p020_0160`（Passerotti 等 (2026) p.20 · Methods）：定量说明误判影响小尺寸尾部，直接关联分布形态 ｜ 引文：`confirming their limited impact on ice concentration butsignificant influence on the smaller size tail of the floe distribution`
  - `[G1|✓]` `doc_b8b541d7b22f_p019_0164`（Hwang 等 (2017a) p.19 · Conclusion）：提及融池造成低强度假孔洞，背景支持 ｜ 引文：`subduing lowintensity spots (“false” holes) that were caused by unfil­ tered speckles, melt ponds and different ice types`
  - `[G1|✓]` `doc_6b47a26dca1c_p004_0033`（Li 等 (2024) p.4 · Methods）：提及融池导致二值化空洞，属背景支持但未涉及双对数分布 ｜ 引文：`some parts of ice floes may beclassified as seawater during image processing, resulting in some gaps in the binary image`
  - `[G1|✓]` `doc_71efab5add0c_p014_0127`（Passerotti 等 (2026) p.14 · Methods）：提及误判合并导致偏向大浮冰，间接相关 ｜ 引文：`Most misinterpretations result fromadjacent floes merging, producing larger floes`
  - `[G1|✓]` `doc_71efab5add0c_p018_0153`（Passerotti 等 (2026) p.18 · Methods）：提及幻觉小浮冰直径与面积占比，辅助背景 ｜ 引文：`Hallucinations, though numerous, have a mean diameter of 0.7 m, primarily arising from image noise near larger floes`

### T18（实验验证与边界惯例）· 深度学习冰水或浮冰分割模型对比实验表格中，文献通常使用哪些精度评价指标来评估边界与整体分割效果？
- **核验后覆盖文献**：Yang 等 (2026), Zhang和Hughes (2023), 北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析
  - `[G2|✓]` `doc_89fc474c3fe9_p008_0089`（Yang 等 (2026) p.8 · Results）：明确列出precision、recall、F1、OA、mIoU等精度指标及数值 ｜ 引文：`achieves the highest precision, recall, F1, OA exceeding 98% and mIoU of 97.44%`
  - `[G2|✓]` `doc_89fc474c3fe9_p015_0143`（Yang 等 (2026) p.15 · Discussion）：表格给出Precision/Recall/F1/OA/mIoU定量对比结果 ｜ 引文：`Precision (%) Recall (%) F1 (%) OA (%) mIoU (%)`
  - `[G2|✓]` `doc_aa70a3c737ac_p031_0075`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.31 · Methods）：明确使用总体精度和F1分数等分类精度指标评估冰水分类 ｜ 引文：`基于总体精度和F1 分数等分类精度指标定量评估冰水分类结果`
  - `[G1|✓]` `doc_c6bc98aeb0fd_p010_0094`（Zhang和Hughes (2023) p.10 · Results）：提及评价指标章节但未具体列出指标名称 ｜ 引文：`the evaluation metrics introduced in Sect. 5.1.1 are not suitable for comparing`

### T19（实验验证与边界惯例）· 如何利用卫星测高（altimetry）弦长观测反演海冰浮冰尺寸分布并与气候模式开展对比验证？
- **核验后覆盖文献**：Horvat 等 (2019)
  - `[G2|✓]` `doc_88fa700615e5_p009_0097`（Horvat 等 (2019) p.9 · Results）：说明利用网格化FSD数据与含FSD效应的海冰模型直接对比验证 ｜ 引文：`we may now directly compare development-stage sea icemodels that incorporate FSD effects to observations`
  - `[G2|✓]` `doc_88fa700615e5_p010_0106`（Horvat 等 (2019) p.10 · Results）：给出模式与观测对比结果，指出模拟代表性半径显著偏大及MIZ对比方法 ｜ 引文：`simulated representative radii are significantly larger than are found in the observations`
  - `[G2|✓]` `doc_88fa700615e5_p011_0114`（Horvat 等 (2019) p.11 · Results）：直接总结利用卫星雷达高度计弦长反演FSD并开展模型对比的方法与成果 ｜ 引文：`deriving the statistics of the sea ice FSD from satellite radar altimeter measurements of chord length`
  - `[G1|✓]` `doc_3549990c9f37_p004_0030`（Horvat (2022) p.4 · Introduction）：[降级G1:引言段防二手转引] 具体说明CRYOSAT-2与ICESat-2高度计以直线弦长测量海冰表面以观测FSD ｜ 引文：`An alternative to observing the FSD from two-dimensional imagery is satellite altimetry`
  - `[G1|✓]` `doc_415414e5a3ff_p008_0054`（Hutter和Bitz (2026) p.8 · Methods）：仅简述前人用卫星测高测量冰段长度，属背景转述 ｜ 引文：`have used satellite altimetry to measure the length of ice segments`
  - `[G1|✓]` `doc_aa70a3c737ac_p055_0119`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.55 · Methods）：讨论浮冰尺寸分布时空分析与气候耦合机制，属背景展望 ｜ 引文：`深入分析海冰演变与气候变化的耦合机制`
  - `[G1|✓]` `doc_0b7628dec4a6_p032_0101`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.32 · Introduction）：提及优化全球气候模型海冰参数，但未涉及测高弦长反演 ｜ 引文：`有助于优化全球气候模型中海冰参数的设定,提升气候预测的准确性`

### T01（概念与统计证据核查）· 除了单一幂律，文献中在受限观测条件下还使用了哪些截断威布尔、上截断幂律或对数正态分布来拟合 FSD？
- **核验后覆盖文献**：Li 等 (2024), Stern 等 (2018a), Stern 等 (2018b), Toyota 等 (2025), Horvat和Tziperman (2017), 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…)
  - `[G2|✓]` `doc_6b47a26dca1c_p006_0042`（Li 等 (2024) p.6 · Methods）：给出上截断幂律函数公式及采样面积受限背景 ｜ 引文：`Burroughs and Tebbens proposed the upper-truncated power lawfunction in 2001`
  - `[G2|✓]` `doc_6b47a26dca1c_p009_0060`（Li 等 (2024) p.9 · Results）：讨论威布尔函数参数L0与浮冰尺寸分布一致性 ｜ 引文：`L0 is the scale coefficient in the Weibull function`
  - `[G2|✓]` `doc_48c0cc8caf1d_p008_0079`（Stern 等 (2018a) p.8 · Conclusion）：给出带指数截断的幂律型FSD公式及特征尺度机制 ｜ 引文：`f(x) = c x−2 exp(–x[2]/∆[2])`
  - `[G2|✓]` `doc_c9ba0f5e7f39_p007_0048`（Toyota 等 (2025) p.7 · Results）：列举加权高斯加锥形幂律及威布尔分布拟合FSD ｜ 引文：`Passerotti et al. (2022) used the Weibull distribution for the FSD pro­ duced by waves`
  - `[G2|✓]` `doc_0b7628dec4a6_p069_0190`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.69 · Body）：给出上截断幂律公式及拟合方法，直接回答受限观测下的截断分布 ｜ 引文：`由此Burroughs 和Tebbens 在2001 年提出上截断幂律函数研究浮冰尺寸分布`
  - `[G2|✓]` `doc_0b7628dec4a6_p080_0223`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.80 · Results）：明确使用上截断幂律与威布尔分布拟合并给出参数范围 ｜ 引文：`利用上截断幂律函数和威布尔分布函数进行拟合分析`
  - `[G1|✓]` `doc_84f74a27553b_p016_0155`（Horvat和Tziperman (2017) p.16 · Conclusion）：质疑单一幂律，提及不同尺度过程，背景 ｜ 引文：`it is difficult to justify using a single power law for representing the FSD`
  - `[G1|✓]` `doc_6b47a26dca1c_p009_0056`（Li 等 (2024) p.9 · Results）：提及用公式消除幂律偏差，辅助背景 ｜ 引文：`Equations (2) and (3) are used to study the FSD of floes`

### T07（概念与统计证据核查）· 形态学迭代腐蚀与膨胀（erosion-expansion）在大尺度 MODIS 或高分光学影像中如何断开接触浮冰并恢复尺寸？
- **核验后覆盖文献**：Buckley 等 (2024), Denton和Timmermans (2022), Stern 等 (2018b), 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…), 李钦岚 (2017), 罗丽程 (2018)
  - `[G2|✓]` `doc_df4e0123a160_p002_0022`（Buckley 等 (2024) p.2 · Methods）：直接描述腐蚀-膨胀算法断开浮冰并恢复原尺寸，含迭代流程 ｜ 引文：`erodes the boundaries of floes to separate them, and itsubsequently regrows them to their original shape`
  - `[G2|✓]` `doc_df4e0123a160_p004_0033`（Buckley 等 (2024) p.4 · Methods）：给出MODIS二值影像腐蚀的具体结构元素与半径参数 ｜ 引文：`using a diamond-shaped structuring element with a radius of 1 px`
  - `[G2|✓]` `doc_d0b0c63d848f_p004_0029`（Denton和Timmermans (2022) p.4 · Methods）：给出腐蚀分离后标记并膨胀恢复原尺寸的具体步骤 ｜ 引文：`The eroded and separated floes are then individually labeled and subsequently expanded to their original size`
  - `[G2|✓]` `doc_3d7ff92c8cb7_p005_0043`（Stern 等 (2018b) p.5 · Methods）：说明MODIS影像腐蚀量仅1-2像素及孔洞填充与再生长流程 ｜ 引文：`Filling holes was not necessary when processing the MODIS images because the amountof erosion (1 or 2 pixels) was minimal`
  - `[G2|✓]` `doc_0b7628dec4a6_p047_0134`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.47 · Body）：说明开运算腐蚀剥离后膨胀恢复主体近似原始尺寸 ｜ 引文：`再通过膨胀恢复主体结构的近似原始尺寸`
  - `[G2|✓]` `doc_ee0408ff1150_p040_0095`（李钦岚 (2017) p.40 · Methods）：实验对比腐蚀窗口扩大可断开更多接触性浮冰 ｜ 引文：`将腐蚀窗口扩大到[2][0]可以将更多接触性浮冰 断开`
  - `[G2|✓]` `doc_ee0408ff1150_p065_0155`（李钦岚 (2017) p.65 · Conclusion）：总结腐蚀剔除碎冰后膨胀还原并断开接触区域 ｜ 引文：`最后, 利用膨胀操作将图像 还原`
  - `[G2|✓]` `doc_cafefa3e4f14_p052_0157`（罗丽程 (2018) p.52 · Methods）：解释开运算先腐蚀后膨胀可断开弱连接且不明显改变面积 ｜ 引文：`开运算为先腐蚀后膨胀的运算`

### T20（概念与统计证据核查）· 海冰浮冰尺寸与厚度联合分布（FSTD）的连续预报理论模型是如何构建破碎、生长与融化演变方程的？
- **核验后覆盖文献**：Horvat 等 (2019), Horvat和Tziperman (2015), Horvat和Tziperman (2017), Zhang 等 (2015)
  - `[G2|✓]` `doc_88fa700615e5_p009_0098`（Horvat 等 (2019) p.9 · Results）：列出FSTD五个关键物理过程演变机制 ｜ 引文：`subject to interaction of five key physical processes: lateral growth, lateral melt, fracture by ocean surface waves`
  - `[G2|✓]` `doc_0a4fb7d98e54_p004_0037`（Horvat和Tziperman (2015) p.4 · Body）：给出热力冻结融化导致FSTD演变的偏微分方程推导 ｜ 引文：`The time evolution of the floe sizedistribution solely due to freezing and melting of existing floes is derived`
  - `[G2|✓]` `doc_0a4fb7d98e54_p004_0041`（Horvat和Tziperman (2015) p.4 · Body）：说明生长率向量G由界面热通量平衡确定 ｜ 引文：`The floe size and thickness change rate vector G = (Gr,Gh) is determined using the balance of heat fluxes`
  - `[G2|✓]` `doc_0a4fb7d98e54_p007_0065`（Horvat和Tziperman (2015) p.7 · Body）：给出机械破碎项在FSTD方程中的具体表达式 ｜ 引文：`which allows us to write the mechanical interaction term in the FSTD equation as`
  - `[G2|✓]` `doc_dd7154e6603d_p001_0001`（Zhang 等 (2015) p.1 · Abstract）：提出FSD守恒方程含平流热力生长侧向融化 ｜ 引文：`The FSD equation takes into account changes in FSD due to ice advection, thermodynamic growth, and lateral melting`
  - `[G2|✓]` `doc_dd7154e6603d_p002_0022`（Zhang 等 (2015) p.2 · Methods）：给出FSD守恒方程及波浪破碎机械再分布 ｜ 引文：`The FSD theory includes a FSD function and an associated FSD conservation equation`
  - `[G1|✓]` `doc_84f74a27553b_p001_0001`（Horvat和Tziperman (2017) p.1 · Abstract）：摘要介绍FSTD模型演变模拟背景 ｜ 引文：`The evolution of a coupled mixed-layer-FSTD model of atypical marginal ice zone is explicitly simulated here`
  - `[G1|✓]` `doc_48aa17c85992_p002_0014`（Roach 等 (2018) p.2 · Introduction）：背景介绍基于FSTD构建全球预报模型 ｜ 引文：`Building from the model of the joint floe size and thickness distribution (FSTD) developed by Horvat and Tziperman`

### T21（概念与统计证据核查）· 高分子随机几何 Voronoi 模型与周向裂纹图像分析技术如何共同刻画浮冰破碎几何与形状无序度？
- **核验后覆盖文献**：Cai 等 (2022), Gherardi和Lagomarsino (2015)
  - `[G2|✓]` `doc_8aa48886d208_p011_0067`（Cai 等 (2022) p.11 · Methods）：具体描述周向裂纹弧拟合流程：分割、轮廓提取、像素坐标与曲线拟合 ｜ 引文：`After arc fitting the circumferential cracks, two of the sample imagesare taken for calculation as an example`
  - `[G2|✓]` `doc_ec50885d752c_p009_0079`（Gherardi和Lagomarsino (2015) p.9 · Discussion）：直接给出随机Voronoi模型以形状无序度σ单参数刻画浮冰形状涨落并验证 ｜ 引文：`realizes a one-parameter family of distributions fully capturing the shape fluctuations of icefloes`
  - `[G2|✓]` `doc_ec50885d752c_p009_0081`（Gherardi和Lagomarsino (2015) p.9 · Discussion）：阐明随机Voronoi镶嵌模型与浮冰破碎分离机制及形状各向异性的物理联系 ｜ 引文：`the random Voronoi tessellation model suggests that shape anisotropies might be the product of fracturing mechanisms`
  - `[G1|✓]` `doc_8aa48886d208_p004_0032`（Cai 等 (2022) p.4 · Methods）：说明实例分割后获取定位分类掩膜以估计周向裂纹，提供方法上下文 ｜ 引文：`we do not need to precisely segment every floe in the image, but only a few floe samples to estimate circumferential crack`
  - `[G1|✓]` `doc_8aa48886d208_p004_0034`（Cai 等 (2022) p.4 · Methods）：介绍二值化与ROI处理用于冰块弧拟合，属辅助方法背景 ｜ 引文：`For arc fitting of ice blocks with different sizes in the same picture, binarization and region of interest (ROI) processing`
  - `[G1|✓]` `doc_ec50885d752c_p009_0082`（Gherardi和Lagomarsino (2015) p.9 · Discussion）：提及随机Voronoi镶嵌用于生成逼真断裂图案，属背景支持 ｜ 引文：`random Voronoi tessellations are used as a phenomenological protocol`
  - `[G1|✓]` `doc_aa70a3c737ac_p055_0118`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.55 · Methods）：提及量化浮冰破碎程度幂律指数，属破碎几何背景支持 ｜ 引文：`不仅量化了浮冰破碎程度(幂律指数),更揭示了北极浮冰破碎过程与气候条件的内在关联机制`
  - `[G1|✓]` `doc_c1573ef6b81c_p072_0204`（李伟 (2019) p.72 · Results）：讨论破碎海冰尺寸累积频率幂律分布与分形维数，属破碎几何背景 ｜ 引文：`破碎海冰平均钳测直径的累计频率随着融化期时间的推移而减小`

### T08（多篇场景与机制分析）· 侧向融化为什么会不成比例地加速消耗小尺寸浮冰，并使夏末 FSD 曲线在小尺寸端偏离幂律？
- **核验后覆盖文献**：Toyota 等 (2025), Horvat和Tziperman (2017), Roach 等 (2018), 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…), 李伟 (2019)
  - `[G2|✓]` `doc_84f74a27553b_p009_0081`（Horvat和Tziperman (2017) p.9 · Results）：直接说明小浮冰融化最显著并导致幂律斜率偏离，给出定量误差 ｜ 引文：`Smaller floes melt most significantly, and lead to a deviation in the power-law slope`
  - `[G2|✓]` `doc_84f74a27553b_p009_0076`（Horvat和Tziperman (2017) p.9 · Results）：给出FSD随时间在小尺寸端偏离幂律及融化演化方程 ｜ 引文：`deviates from a power law at small floe sizes`
  - `[G2|✓]` `doc_c9ba0f5e7f39_p008_0065`（Toyota 等 (2025) p.8 · Discussion）：给出偏离幂律显著的尺寸阈值及侧向融化机制 ｜ 引文：`the deviation from the power law function for non-cumulative number distribution becomes significant for da < 0.9 m`
  - `[G2|✓]` `doc_c1573ef6b81c_p014_0055`（李伟 (2019) p.14 · Conclusion）：定量说明尺寸越小侧面积总量越大并给出融化公式 ｜ 引文：`网格内L=100m 的破碎海冰的侧表面积是L=1000m 的10 倍`
  - `[G2|✓]` `doc_0b7628dec4a6_p072_0198`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.72 · Body）：解释小浮冰周长面积比大而快速融化导致偏离幂律 ｜ 引文：`较小的破碎浮冰由于单位面积的周长较大在热力学的作用下会很快的融化`
  - `[G1|✓]` `doc_d0b0c63d848f_p009_0097`（Denton和Timmermans (2022) p.9 · Body）：指出小浮冰快速侧向融化导致FSD斜率变缓 ｜ 引文：`a shoaling of the FSD slope associated with the loss of small floes`
  - `[G1|✓]` `doc_84f74a27553b_p010_0086`（Horvat和Tziperman (2017) p.10 · Results）：讨论侧向融化改变FSD形状的时间尺度比条件 ｜ 引文：`lateral melting may alter the shape of the FSD`
  - `[G1|✓]` `doc_48aa17c85992_p014_0110`（Roach 等 (2018) p.14 · Discussion）：讨论侧向融化是FSD演化重要过程且依赖FSD ｜ 引文：`lateral melting is a significant process for evolution of the sea ice FSD`

### T09（多篇场景与机制分析）· 在秋季海冰重冻结阶段，碎冰通过焊合（welding）与基质冻结如何重塑浮冰尺寸分布及海冰模式预测？
- **核验后覆盖文献**：Wang 等 (2023), Bateson 等 (2020), Roach 等 (2018)
  - `[G2|✓]` `doc_909dac270d49_p008_0098`（Bateson 等 (2020) p.8 · Methods）：直接描述冻结期浮冰焊合主导FSD从小冰向大冰转变的物理机制 ｜ 引文：`It corresponds physically to ascenario where floe welding is the dominant process driving changes in the FSD.`
  - `[G2|✓]` `doc_909dac270d49_p008_0096`（Bateson 等 (2020) p.8 · Methods）：列出冻结期三大过程并给出浮冰生长恢复公式 ｜ 引文：`There are three processes thought to be the main drivers offloe formation and growth during freezing conditions: lateral growth, welding of floes, and formation`
  - `[G2|✓]` `doc_48aa17c85992_p005_0035`（Roach 等 (2018) p.5 · Methods）：给出焊合参数化方法：按重叠概率热力学冻结合并 ｜ 引文：`allow them to weld together thermodynamically during freezing conditions according to the probability that they overlap`
  - `[G2|✓]` `doc_48aa17c85992_p008_0068`（Roach 等 (2018) p.8 · Results）：定量说明焊合将各尺寸浮冰重新分配至更大尺寸 ｜ 引文：`floe welding redistributes all floes to larger sizes`
  - `[G2|✓]` `doc_48aa17c85992_p011_0081`（Roach 等 (2018) p.11 · Results）：指出焊合是冰内部唯一显著增大尺寸的过程并主导大浮冰生成 ｜ 引文：`Floe welding is the only size-increasing process to have substantial impacts in the ice interior`
  - `[G2|✓]` `doc_846f3e1b08a7_p013_0118`（Wang 等 (2023) p.13 · Methods）：定量说明低密集度减少春季焊合导致初夏过度破碎偏差 ｜ 引文：`Alow ice concentration reduces the floe welding during springand consequently results in an initial over-fragmented state inearly summer`
  - `[G1|✓]` `doc_197078948a96_p001_0004`（Alberello 等 (2019) p.1 · Abstract）：提出薄饼冰焊合形成大浮冰分布的推测，属背景支持 ｜ 引文：`welding of pancakes forms the distribution of large floes (D > 4 m)`
  - `[G1|✓]` `doc_fd0eae8a006d_p021_0202`（Bateson 等 (2022) p.21 · Methods）：介绍WIPoFSD冻结期恢复方案，属模式背景支持 ｜ 引文：`The WIPoFSD model uses a simple restoring approach that operates over a short timescale of 10 d`

### T10（多篇场景与机制分析）· 耦合气候与海冰模式（如 CICE、neXtSIM）中的波致破碎或 FSD 参数化方案与卫星观测之间存在哪些偏差？
- **核验后覆盖文献**：Wang 等 (2023), Bateson 等 (2022), Roach 等 (2018), Williams 等 (2017)
  - `[G2|✓]` `doc_fd0eae8a006d_p001_0005`（Bateson 等 (2022) p.1 · Abstract）：参数化使中层浮冰匹配观测，但CICE全北极指标无显著改进 ｜ 引文：`neither FSD model results in a significant improvement in the ability of CICE`
  - `[G2|✓]` `doc_fd0eae8a006d_p013_0140`（Bateson 等 (2022) p.13 · Methods）：直接评估CICE中FSD模型与观测/再分析偏差，指出无改进 ｜ 引文：`does not produce an improvement in the ability of CICE to simulate pan-Arctic sea ice extent`
  - `[G2|✓]` `doc_fd0eae8a006d_p023_0229`（Bateson 等 (2022) p.23 · Methods）：总结CICE中两FSD模型影响小、区域偏差与已知模式偏差一致 ｜ 引文：`Changes to the spatial distribution in sea ice area fraction were consistent withknown model biases`
  - `[G2|✓]` `doc_846f3e1b08a7_p013_0124`（Wang 等 (2023) p.13 · Methods）：指出模型P正偏差与波致破碎过活跃相关，卫星分辨率限制FSD ｜ 引文：`positive biases of P are closely linked to overactive wave fracture in the models`
  - `[G1|✓]` `doc_415414e5a3ff_p003_0017`（Hutter和Bitz (2026) p.3 · Body）：基于SAR观测发展机械FSD再分布参数化，相关背景 ｜ 引文：`we develop a parameterization of mechanical FSD redistribution based on observed divergence`
  - `[G1|✓]` `doc_c9b3db0fe29d_p001_0004`（Ren 等 (2015) p.1 · Abstract）：指出卫星FSD数据有限致破碎过程定量分析缺乏 ｜ 引文：`very limited FSD data available fromsatellite data`
  - `[G1|✓]` `doc_48aa17c85992_p007_0057`（Roach 等 (2018) p.7 · Results）：指出全球FSD观测缺失致参数未校准，属背景支持 ｜ 引文：`As global observations of sea ice FSD are not available, parameter values have not been tuned`
  - `[G1|✓]` `doc_1d08a3767f51_p007_0066`（Williams 等 (2017) p.7 · Body）：讨论FSD参数化任意性及数值直方图更优，辅助背景 ｜ 引文：`both parameterisations are completely arbitrary`

### T12（多篇场景与机制分析）· 基于二十年以上波弗特海长期 MODIS 卫星观测，海冰浮冰尺寸分布的幂律指数在春季到秋季呈现怎样的季节性变化？
- **核验后覆盖文献**：Buckley 等 (2024), Stern 等 (2018a), Stern 等 (2018b)
  - `[G2|✓]` `doc_df4e0123a160_p011_0098`（Buckley 等 (2024) p.11 · Conclusion）：波弗特海FSD季节演变，α增大、浮冰尺寸减小 ｜ 引文：`We find a decrease in the meanand median floe size, increasing α (steepening power lawslope)`
  - `[G2|✓]` `doc_3d7ff92c8cb7_p008_0069`（Stern 等 (2018b) p.8 · Results）：给出5月、7月、10月FSD斜率具体数值变化 ｜ 引文：`The mean slope of the FSD is –2.0`
  - `[G1|✓]` `doc_df4e0123a160_p008_0073`（Buckley 等 (2024) p.8 · Conclusion）：描述春季大浮冰到夏季碎冰的过渡背景 ｜ 引文：`In the spring, the Beaufort Sea has a high ice concentration consisting of large floes`
  - `[G1|✓]` `doc_48c0cc8caf1d_p001_0004`（Stern 等 (2018a) p.1 · Introduction）：[降级G1:引言段防二手转引] 指出月均幂律指数呈季节循环，反映春季破碎与夏季融化 ｜ 引文：`Themean monthly power-law exponent undergoes a seasonal cycle reflecting floe break-up in spring and melting insummer`
  - `[G1|✓]` `doc_3d7ff92c8cb7_p008_0070`（Stern 等 (2018b) p.8 · Results）：图注展示各季节MODIS幂律斜率空间分布 ｜ 引文：`The colorof the circle indicates the slope of the power law`
  - `[G1|✓]` `doc_aa70a3c737ac_p015_0040`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.15 · Introduction）：[降级G1:引言综述转述] 系统描述α春季上升、7-8月峰值、秋季较低的季节规律 ｜ 引文：`α 值呈现春季上升,在7–8 月达到峰值,秋季较低的周期特征`
  - `[G1|✓]` `doc_aa70a3c737ac_p054_0117`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.54 · Methods）：提及幂律指数先降后升年周期，但侧重弗拉姆海峡 ｜ 引文：`浮冰尺寸的 幂律指数呈现“先降后升”的年周期趋势`
  - `[G1|✓]` `doc_0b7628dec4a6_p031_0098`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.31 · Introduction）：转述Buckley波弗特海4-9月幂律指数持续增加 ｜ 引文：`波弗特海在4 月至9 月浮冰尺寸分布幂律指数在持续增加,平均值为1.85`

### T06（数据口径与写作规范）· 船舶尾波引发的海冰破碎航拍观测与南极边缘冰区浮冰漂移和形变对比遵循什么统计口径？
- **核验后覆盖文献**：Dumas-Lefebvre和Dumont (2023), Toyota 等 (2016), Womack 等 (2024)
  - `[G2|✓]` `doc_9d9b973292b3_p010_0095`（Dumas-Lefebvre和Dumont (2023) p.10 · Body）：给出破碎实验AFSD计算及最大浮冰尺寸与波长对比 ｜ 引文：`Area-based floe size distributions (AFSDs) resulting from the breakup experiments computed with Eq. (3)`
  - `[G2|✓]` `doc_9d9b973292b3_p013_0137`（Dumas-Lefebvre和Dumont (2023) p.13 · Results）：对比理论框架与观测AFSD，涉及最大浮冰尺寸控制机制 ｜ 引文：`the maximal floe size seems to be controlled by both incident wavelength and sea ice rigidity`
  - `[G2|✓]` `doc_bae60bdde78e_p001_0003`（Womack 等 (2024) p.1 · Abstract）：南极边缘冰区浮标阵列分析漂移与形变季节对比 ｜ 引文：`characterise the dynamics driving sea ice drift and deformation during the wintergrowth and the spring-retreat seasons`
  - `[G1|✓]` `doc_19643c3cb61a_p001_0002`（Holt和Martin (2001) p.1 · Introduction）：风暴破碎浮冰及累积数分布幂律指数范围，背景支持 ｜ 引文：`N behaves like d -a, where a lies in the range 1.8-2.9`
  - `[G1|✓]` `doc_f1810b1fa038_p001_0001`（Inoue 等 (2004) p.1 · Introduction）：航拍分析鄂霍次克海浮冰分布，幂律指数在MIZ变化 ｜ 引文：`The valueof a increased from 1.5 within the internal ice zone to 2.1 within the MIZ`
  - `[G1|✓]` `doc_151ea8f5f447_p026_0094`（Toyota 等 (2016) p.26 · Conclusion）：给出不同尺度浮冰幂律指数区间，属FSD统计背景 ｜ 引文：`1.3-1.4 for floes < 100 m and 2.9-3.1 for floes > 1`
  - `[G1|✓]` `doc_bae60bdde78e_p017_0193`（Womack 等 (2024) p.17 · Conclusion）：讨论南极海冰形变受流变学与强迫控制，提供背景 ｜ 引文：`Antarctic sea ice deformation is strongly determined by the rheology of the sea ice`
  - `[G1|✓]` `doc_aa70a3c737ac_p041_0094`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.41 · Methods）：浮冰尺寸分布幂律拟合与KS检验统计口径，辅助背景 ｜ 引文：`通过Kolmogorov-Smirnov(KS)检验评估拟合优度`

### T22（数据口径与写作规范）· 融池形态学填充与阈值双阶分类在处理夏季低对比度高分辨率光学海冰影像中起到什么作用？
- **核验后覆盖文献**：Chai 等 (2021), Denton和Timmermans (2022), Li 等 (2024), 北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析, 李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…), 李伟 (2019), 罗丽程 (2018)
  - `[G2|✓]` `doc_d0b0c63d848f_p005_0047`（Denton和Timmermans (2022) p.5 · Methods）：说明填充步骤及阈值迭代选择方法 ｜ 引文：`The filling step also acts to alleviate emergence of artifact floes`
  - `[G2|✓]` `doc_6b47a26dca1c_p004_0033`（Li 等 (2024) p.4 · Methods）：直接说明融池导致二值化空洞需形态学填充处理 ｜ 引文：`necessary to fill the gaps and perform morphological processing`
  - `[G2|✓]` `doc_6b47a26dca1c_p004_0030`（Li 等 (2024) p.4 · Methods）：给出自适应阈值二值化及形态学膨胀腐蚀组合方法 ｜ 引文：`the adaptive thresholding method is applied to binarize images`
  - `[G2|✓]` `doc_aa70a3c737ac_p027_0067`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.27 · Methods）：给出融池面积阈值100像元并填充的具体参数 ｜ 引文：`本研究将面积小于100 像元(即160000 m[2])的水体视作融池`
  - `[G2|✓]` `doc_c1573ef6b81c_p042_0123`（李伟 (2019) p.42 · Results）：具体描述边界提取与融池剔除的形态学操作 ｜ 引文：`用二值图像减去腐蚀后的二值图像,可以得到破碎海冰的连续轮廓`
  - `[G2|✓]` `doc_0b7628dec4a6_p048_0135`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.48 · Body）：具体说明融池反照率低致空洞并需填充处理 ｜ 引文：`因此需要将浮冰表面的融池进行填充`
  - `[G2|✓]` `doc_0b7628dec4a6_p050_0144`（李宗幸 (基于卫星遥感的北极夏季浮冰尺寸分…) p.50 · Body）：描述形态学开闭运算填充孔洞并抑制融池干扰 ｜ 引文：`结合形态学开闭运算剔除浮冰表面融池噪声并修复冰体轮廓断裂区域`
  - `[G2|✓]` `doc_cafefa3e4f14_p052_0158`（罗丽程 (2018) p.52 · Methods）：详述开闭运算填充孔洞修复浮冰轮廓 ｜ 引文：`再使用闭运算,填充消除块状浮冰内部的孔洞`

### T23（数据口径与写作规范）· 基于拉格朗日海冰群连续追踪多个时相 SAR 影像时，文献如何规范描述破碎前后时序演变对比？
- **核验后覆盖文献**：Arntsen 等 (2015), Hutter和Bitz (2026), Hwang 等 (2017b)
  - `[G2|✓]` `doc_201c125e3f42_p003_0020`（Arntsen 等 (2015) p.3 · Results）：给出四幅时序SAR影像对比破碎前后冰况演变的具体描述 ｜ 引文：`Figure 1 shows a sequence of four satellite images illustrating the evolution of the ice cover`
  - `[G2|✓]` `doc_415414e5a3ff_p003_0017`（Hutter和Bitz (2026) p.3 · Body）：给出连续SAR影像子区追踪与FSD演变关联的参数化方法 ｜ 引文：`we develop a parameterization of mechanical FSD redistribution based on observed divergence`
  - `[G2|✓]` `doc_415414e5a3ff_p003_0020`（Hutter和Bitz (2026) p.3 · Methods）：说明需连续影像FSD及冰漂移形变以研究破碎再分配 ｜ 引文：`we require the FSD information in consecutive images as well as the ice drift and deformation between those images`
  - `[G1|✓]` `doc_201c125e3f42_p002_0012`（Arntsen 等 (2015) p.2 · Methods）：提及拉格朗日追踪特定浮冰群，但未涉及时序演变对比描述 ｜ 引文：`for Lagrangian tracking of a specific ensemble of floes`
  - `[G1|✓]` `doc_df4e0123a160_p009_0085`（Buckley 等 (2024) p.9 · Conclusion）：转述Hwang等追踪浮标观测FSD时序变化，属背景 ｜ 引文：`observed the FSD fromsatellite SAR imagery tracking four buoys in the Beaufort Sea`
  - `[G1|✓]` `doc_61dc1814c943_p004_0039`（Hwang 等 (2017b) p.4 · Methods）：提及近连续卫星数据以跟踪冰况演变 ｜ 引文：`The acquisition of satellite data was near continuous in order to follow the evolution of ice conditions`
  - `[G1|✓]` `doc_bae60bdde78e_p002_0025`（Womack 等 (2024) p.2 · Introduction）：定义拉格朗日追踪器分离时序演变表征海冰形变 ｜ 引文：`characterises the deformation of sea ice by using the temporal evolution of the separation between two Lagrangian trackers`
  - `[G1|✓]` `doc_aa70a3c737ac_p046_0104`（北极海冰边缘区浮冰尺寸提取算法与时空变化特征分析 p.46 · Methods）：描述5-7月浮冰破碎过程幂律指数变化，属背景支持 ｜ 引文：`在5–7月,浮冰经历显著的破碎过程,幂律指数由−2.217下`

### T24（数据口径与写作规范）· 海洋波浪与海冰耦合反馈过程在 CICE 或波-冰耦合模式中通过哪些参数化机制影响海冰热力学融化？
- **核验后覆盖文献**：Bateson 等 (2022), Bennetts 等 (2017), Boutin 等 (2020), Horvat (2022), Horvat和Roach (2022), Roach 等 (2018), Williams 等 (2017)
  - `[G2|✓]` `doc_fd0eae8a006d_p003_0032`（Bateson 等 (2022) p.3 · Methods）：给出CICE侧向融化体积显式计算及公式 ｜ 引文：`The lateral melt volume is explicitly calculated within CICE`
  - `[G2|✓]` `doc_cbcb891fa5a1_p005_0055`（Bennetts 等 (2017) p.5 · Body）：给出破碎-侧向融化-海洋热释放反馈链的具体机制描述 ｜ 引文：`the reduced concentration due to increased lateral melt releasing more oceanic heat`
  - `[G2|✓]` `doc_cbcb891fa5a1_p005_0053`（Bennetts 等 (2017) p.5 · Body）：Horvat耦合模式表明侧向融化对海冰演化重要，涉及CICE ｜ 引文：`lateral melt remains important for sea-ice evolution for floe diameters`
  - `[G2|✓]` `doc_666fdc931de5_p001_0003`（Boutin 等 (2020) p.1 · Abstract）：耦合考虑波浪辐射应力与波浪破碎致侧向融化 ｜ 引文：`the sea ice lateral melt resulting from the waveinduced sea ice fragmentation`
  - `[G2|✓]` `doc_666fdc931de5_p012_0116`（Boutin 等 (2020) p.12 · Body）：比较CICE常浮冰尺寸与FSD侧向融化参数化的补偿机制 ｜ 引文：`one with the standard lateral-melt parameterization using a constant floe sizeof 300 m`
  - `[G2|✓]` `doc_666fdc931de5_p020_0174`（Boutin 等 (2020) p.20 · Discussion）：比较波浪动力效应与破碎调制侧向融化对海冰的影响 ｜ 引文：`the modulation of lateral melt by sea ice fragmentation`
  - `[G2|✓]` `doc_48aa17c85992_p012_0091`（Roach 等 (2018) p.12 · Discussion）：预报FSD增加侧向融化降低海冰浓度，改变反馈 ｜ 引文：`The increase in lateral melt due to including a prognostic FSDreduces sea ice concentrations`
  - `[G2|✓]` `doc_1d08a3767f51_p017_0163`（Williams 等 (2017) p.17 · Discussion）：WIM耦合CICE-E并采用Steele侧向融化模型，给出定量浓度下降 ｜ 引文：`the concentration in the vicinity of the Antarctic ice edge could drop by a modest`

### T13（特定文献精准核查）· WIFF1.0 混合机器学习波致海冰断裂参数化方案是如何取代显式数值求解并嵌入海冰模式的？
- **核验后覆盖文献**：Horvat (2022), Horvat和Roach (2022)
  - `[G2|✓]` `doc_3549990c9f37_p008_0063`（Horvat (2022) p.8 · Body）：指出用神经网络参数化加速替代迭代随机模块，降低计算成本 ｜ 引文：`addressed through the use ofa neural-net-based parameterization acceleration`
  - `[G2|✓]` `doc_922d31ddf756_p010_0095`（Horvat和Roach (2022) p.10 · Methods）：明确说明NN-WIFF用神经网络加速SP-WIFF参数化，可低成本嵌入气候模式 ｜ 引文：`NN-WIFF allows for a cost-effective implementation of wave–ice fracture in sea ice models`
  - `[G1|✓]` `doc_fd0eae8a006d_p022_0214`（Bateson 等 (2022) p.22 · Methods）：[降级G1:非点名原文献转述] 说明机器学习参数化可替代现有波浪破碎处理并给出运行时间代价 ｜ 引文：`machine-learning-based parameterisation to simulate wavebreak-up of sea ice floes that can replace the existing treatment`
  - `[G1|✓]` `doc_922d31ddf756_p004_0048`（Horvat和Roach (2022) p.4 · Methods）：提及WIFF1.0含重训练分类器代码，属辅助实现信息 ｜ 引文：`we include code to retrain the classifier in WIFF1.0`
  - `[G1|✓]` `doc_922d31ddf756_p008_0078`（Horvat和Roach (2022) p.8 · Methods）：介绍WIFF1.0用于海冰模式波致断裂，但未述替代机制细节 ｜ 引文：`WIFF1.0, which is code for performing wave-induced floe fracture in sea ice models`

### T14（特定文献精准核查）· FloeD2-Net 的双分支多尺度去噪设计在 Sentinel-1 SAR 浮冰提取中如何保留微弱边界信息？
- **核验后覆盖文献**：Yang 等 (2026)
  - `[G2|✓]` `doc_89fc474c3fe9_p001_0002`（Yang 等 (2026) p.1 · Abstract）：摘要给出多尺度去噪具体手段：空间域斑点滤波与超像素结合 ｜ 引文：`spatial domain speckle filters and superpixeling techniques were combined to mitigate the heterogeneity ofbackscatter intensity at multiple scales`
  - `[G2|✓]` `doc_89fc474c3fe9_p011_0115`（Yang 等 (2026) p.11 · Results）：指出FloeD2-Net在密集冰区提供更一致的浮冰边界与尺寸分布 ｜ 引文：`FloeD2-Net provides more consistent floe boundaries and sizedistributions, particularly in densely packed ice regions`
  - `[G2|✓]` `doc_89fc474c3fe9_p013_0126`（Yang 等 (2026) p.13 · Discussion）：定性验证模型在密集与破碎冰况下保留浮冰边界 ｜ 引文：`FloeD2-Net preserves floeboundaries under both densely packed and relatively fragmented ice conditions`
  - `[G2|✓]` `doc_89fc474c3fe9_p015_0140`（Yang 等 (2026) p.15 · Discussion）：定量对比多尺度去噪模块与各滤波配置的ENL、CV及精度指标 ｜ 引文：`Multi-scale denoising module | 23.986 | 0.26 1 | 0.6 17`
  - `[G1|✓]` `doc_61dc1814c943_p004_0045`（Hwang 等 (2017b) p.4 · Methods）：指出斑点滤波导致细节丢失，与去噪保留边界主题相关 ｜ 引文：`“losing details” in the water-ice segmented image through the application of speckle filters`
  - `[G1|✓]` `doc_89fc474c3fe9_p002_0025`（Yang 等 (2026) p.2 · Introduction）：[降级G1:引言段防二手转引] 直接说明多尺度去噪模块结合斑点滤波与超像素抑制后向散射异质性 ｜ 引文：`wefirst design a multi-scale image denoising module that integrates speckle filtering and superpixel segmentation`
  - `[G1|✓]` `doc_89fc474c3fe9_p003_0032`（Yang 等 (2026) p.3 · Methods）：给出FloeD2-Net整体流程含多尺度去噪模块，属方法背景 ｜ 引文：`multi-scale image denoising module, groundtruth (GT) annotation`
  - `[G1|✓]` `doc_89fc474c3fe9_p006_0067`（Yang 等 (2026) p.6 · Methods）：提及边缘权重图用于训练改进UNet，与边界保留相关 ｜ 引文：`Once the edge weight map is prepared, it is used to train the modified UNet model`

### T15（特定文献精准核查）· Rothrock 和 Thorndike 1984 中如何推导平均卡尺直径与浮冰数量密度、面积分数的分布关系？
- **核验后覆盖文献**：Rothrock和Thorndike (1984)
  - `[G2|✓]` `doc_31758b4b68c2_p008_0058`（Rothrock和Thorndike (1984) p.8 · Body）：明确将指示函数与平均卡尺直径及窄直径区间关联，是推导基础 ｜ 引文：`here we associate P withmean caliper diameter and F with any narrow range of diameters`
  - `[G2|✓]` `doc_31758b4b68c2_p010_0075`（Rothrock和Thorndike (1984) p.10 · Methods）：给出面积分数估计及方差与采样策略关系，属推导核心步骤 ｜ 引文：`we estimate the fractional area covered byice floes of a certain range of sizes using equation (5)`
  - `[G1|✓]` `doc_88fa700615e5_p002_0018`（Horvat 等 (2019) p.2 · Introduction）：概述其用直线测量重建FSD的方法，属辅助背景 ｜ 引文：`originally described a method for reconstructing the sea ice floe size distribution in a region using straight-line measurements`
  - `[G1|✓]` `doc_0a4fb7d98e54_p002_0018`（Horvat和Tziperman (2015) p.2 · Introduction）：给出FSD定义即面积分数，属定义性背景 ｜ 引文：`defining the floe size distribution (FSD) n(r) dr as the fractional area of thesea surface covered by floes`
  - `[G1|✓]` `doc_415414e5a3ff_p010_0068`（Hutter和Bitz (2026) p.10 · Methods）：[降级G1:非点名原文献转述] 明确Rothrock和Thorndike用Abel积分变换推导弦长与FSD关系 ｜ 引文：`Rothrock and Thorndike (1984) presented an analytical description of this relationship and more importantly also derived its inverse`
  - `[G1|✓]` `doc_f1810b1fa038_p001_0008`（Inoue 等 (2004) p.1 · Introduction）：转述其累计数量分布N(d)表达，属背景 ｜ 引文：`showedthe floe size distributions which can be expressed by acumulative number distribution N(d)`
  - `[G1|✓]` `doc_48aa17c85992_p003_0023`（Roach 等 (2018) p.3 · Methods）：引用其面积与尺寸关系式，属辅助参数化背景 ｜ 引文：`xðrÞ54ar[2] for a50:66 < p=4 (Rothrock & Thorndike, 1984)`
  - `[G1|✓]` `doc_48c0cc8caf1d_p007_0068`（Stern 等 (2018a) p.7 · Conclusion）：总结其引入FSD数学描述及直径与面积周长关系，属背景 ｜ 引文：`introduced mathematical descriptions of the FSD, the rela­ tionship of floe diameter to area and perimeter`

### T25（特定文献精准核查）· Bateson 等 2022 关于海冰浮冰尺寸分布对泛北极海冰质量、局部冰量及所需模式复杂度的主要结论是什么？
- **核验后覆盖文献**：Bateson 等 (2022)
  - `[G2|✓]` `doc_fd0eae8a006d_p023_0231`（Bateson 等 (2022) p.23 · Methods）：直接给出FSD对气候模式结构不确定性影响及区域建模重要性的核心结论 ｜ 引文：`the FSD may not be a significant source ofstructural uncertainty in climate models`
  - `[G1|✓]` `doc_fd0eae8a006d_p003_0037`（Bateson 等 (2022) p.3 · Methods）：提供海洋混合层影响侧向与底部融化率的背景方法 ｜ 引文：`Ocean mixed-layer properties are important in determining lateral and basal melt rates`
