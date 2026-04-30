---
title: "SMTP"
date: 2026-04-30
tags: ["应用层", "电子邮件", "TCP", "协议"]
sources: ["document.md"]
---

# SMTP

## 摘要
SMTP（Simple Mail Transfer Protocol，简单邮件传输协议）是一种基于TCP的应用层协议，用于电子邮件的传输。

## 详细说明
SMTP是电子邮件系统的核心协议之一，主要负责邮件的发送和中继。它基于文本协议，默认使用端口25进行通信。SMTP通常与[[POP3]]或[[IMAP]]配合使用，其中SMTP负责发送邮件，而POP3/IMAP负责接收和存储邮件。

## 相关概念
- [[POP3]] — 用于接收邮件的协议，与SMTP配合使用
- [[IMAP]] — 用于接收和管理邮件的协议，与SMTP配合使用
- [[TCP]] — SMTP依赖的传输层协议
- [[应用层]] — SMTP所属的网络协议层级

## 待探索
- [ ] SMTP与其他邮件协议（如ESMTP）的演进关系
- [ ] SMTP在安全传输（如SMTPS）方面的扩展

## 来源
- [document.md]: 该来源提供了SMTP的基本定义、别名、分类、摘要、关键细节和标签信息。
