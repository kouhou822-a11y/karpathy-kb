---
title: "Transformer"
date: 2026-04-08
tags: ["深度学习", "架构", "NLP"]
sources: ["attention-is-all-you-need.pdf"]
---

# Transformer

## 摘要
一种完全基于[[注意力机制]]的神经网络架构，由论文"Attention Is All You Need"（2017）提出，不依赖循环或卷积，奠定了现代大语言模型的基础。

## 详细说明

### 架构组件
1. **输入嵌入（Input Embedding）** — 将token映射到学习到的向量
2. **位置编码（Positional Encoding）** — 注入序列位置信息（正弦或可学习）
3. **多头自注意力（Multi-Head Self-Attention）** — 捕获所有位置之间的关系
4. **前馈网络（Feed-Forward Network）** — 逐位置的两层线性变换+激活
5. **层归一化（Layer Normalization）** — 稳定训练（Pre-LN vs Post-LN）
6. **输出投影（Output Projection）** — 将隐状态映射为词表logits

### 核心创新
- 训练完全可并行化（不同于RNN的顺序处理）
- 良好的扩展性：更大的模型+更多的数据=更好的性能
- 催生了三大范式：GPT（decoder-only）、BERT（encoder-only）、T5（encoder-decoder）
- 残差连接和层归一化确保深层网络的可训练性

### 历史影响
Transformer的出现标志着NLP领域从RNN时代进入注意力时代。几乎所有现代大语言模型（[[GPT]]系列、[[BERT]]、LLaMA、Claude等）都基于Transformer架构或其变体。

## 相关概念
- [[注意力机制]] — Transformer的核心计算单元
- [[自注意力]] — 序列内部的关系建模
- [[多头注意力]] — 多角度特征提取
- [[GPT]] — Decoder-only Transformer
- [[BERT]] — Encoder-only Transformer
- [[位置编码]] — 弥补Transformer缺乏的序列顺序信息

## 待探索
- [ ] Transformer的计算复杂度分析与优化方向
- [ ] 状态空间模型（Mamba、S4）能否替代Transformer？
- [ ] Transformer在视觉、语音、强化学习中的应用差异

## 来源
- [attention-is-all-you-need.pdf]: 定义Transformer架构的原始论文
