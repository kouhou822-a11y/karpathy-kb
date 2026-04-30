---
title: "HTTP协议"
date: 2026-04-30
tags: ["应用层", "Web", "超文本"]
sources: ["document.md"]
---

# HTTP协议

## 摘要
HTTP（HyperText Transfer Protocol，超文本传输协议）是应用层协议，用于Web浏览器和服务器之间的通信，基于TCP。

## 详细说明
HTTP是Web通信的基础协议，运行在应用层，默认使用TCP作为传输层协议。其核心特点包括：
- **默认端口**：80
- **无状态性**：HTTP本身是无状态的，每个请求独立处理，不保留之前的交互信息。
- **请求方法**：支持多种方法，包括GET（获取资源）、POST（提交数据）、DELETE（删除资源）等。
- **安全版本**：HTTPS（HTTP Secure）是HTTP的安全版本，默认使用端口443，通过TLS/SSL加密通信内容。

## 相关概念
- [[TCP/IP四层模型]] — HTTP属于应用层协议，运行在该模型之上
- [[HTTPS]] — HTTP的安全变体，使用TLS/SSL加密
- [[TCP协议]] — HTTP基于TCP协议进行可靠传输

## 待探索
- [ ] HTTP/2和HTTP/3相比HTTP/1.1的主要改进是什么？
- [ ] HTTPS的TLS握手过程如何工作？
- [ ] HTTP请求和响应消息的具体结构（如头部字段、状态码等）

## 来源
- [document.md]: 该来源提供了HTTP协议的基本定义、默认端口、请求方法及HTTPS信息。
