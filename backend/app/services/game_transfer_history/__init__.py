"""FM27 游戏内转会历史直采引擎（V4.5.2）。

本包把“从游戏界面真实读取转会记录”拆成互相独立、可测试的组件：

* :mod:`config` —— 常量与窗口/页面锚点；
* :mod:`models` —— OCR 行、页面元数据、解析行等数据结构；
* :mod:`money` —— 多语言、多币种金额解析（未知必须为 ``None``）；
* :mod:`ocr` —— Windows OCR 与模拟 OCR（测试用）；
* :mod:`capture` —— 窗口发现、只读截图、用户操作检测；
* :mod:`page_detector` —— 页面状态机与页面指纹；
* :mod:`row_parser` —— 转会表格行解析；
* :mod:`validator` —— 证据校验与置信度分级；
* :mod:`safety` —— 只读导航白名单；
* :mod:`checkpoint` —— 断点与幂等页键；
* :mod:`navigation` —— 真实 FM27 导航配方（实验性、需实机验证）；
* :mod:`discovery` —— 页面能力探测报告；
* :mod:`collector` —— 采集编排器；
* :mod:`import_coordinator` —— 证据落库与交易导入；
* :mod:`coverage` —— 覆盖率统计。

设计红线：屏幕/OCR 结果未经校验不得直接写入“已验证交易事实”；未知金额为 NULL，
绝不写成 0；租借不自动计为永久转会；``AGREED`` 与 ``COMPLETED`` 严格分离。
"""

from __future__ import annotations

PARSER_VERSION = "game-transfer-parser/v1"
ENGINE_VERSION = "game-transfer-collector/v1"

__all__ = ["PARSER_VERSION", "ENGINE_VERSION"]
