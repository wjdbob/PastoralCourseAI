# -*- coding: utf-8 -*-
"""接入层：技术方案 §4 的 HTTP API 与单页 H5 静态资源。

零第三方依赖，只用 Python 标准库。业务一律调用 prep / answer / assess / app
原有模块，这里只负责「取数据 → 组装 → 脱敏 → 编解码」。
"""
