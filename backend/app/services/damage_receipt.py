"""报损交接回条领域服务。

回条是器材报损与开闭幕式验收之间的交接凭证：
  - 器材「标记待查损」时按（领用单号 + 器材）自动生成或累计送达次数；
  - 库房/仪式核对后可「签收回条」，核实报损成立则「确认报损」；
  - 同一件重复送达只累计送达次数，可用库存由器材服务只扣减一次。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class DamageReceiptService(BaseModuleService):
    MODULE = "damage_receipt"
    ENTITY = "报损交接回条"
    OPERATION_TERM = "登记回条"
    LIST_FIELDS = [
        "回条编号", "领用单号", "器材编号", "器材名称", "损坏情况",
        "报损数量", "送达次数", "关联仪式", "签收状态", "备注说明",
    ]
    REQUIRED_FIELDS = ["回条编号", "领用单号", "器材编号", "器材名称", "损坏情况"]
    STATUS_ORDER = ["草稿", "待验收", "已签收", "已撤销", "已报损"]
    ACTION_RULES = {
        "送达待验": "待验收",
        "签收回条": "已签收",
        "确认报损": "已报损",
        "撤销回条": "已撤销",
    }
    NEGATIVE_ACTIONS = ["送达待验", "确认报损"]

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is None:
            return entry, missing
        entry["status"] = "待验收"
        entry["pending"] = True
        entry["abnormal"] = True
        entry.setdefault("报损数量", 1)
        entry.setdefault("送达次数", 1)
        entry.setdefault("签收状态", "待验收")
        return entry, []

    def run_action(
        self, entry_id: int, action: str, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if action == "签收回条" and entry.get("status") != "待验收":
            return None, f"回条「{entry.get('回条编号', '')}」当前为{entry.get('status')}，不能签收"
        if action == "确认报损" and entry.get("status") not in ("待验收", "已签收"):
            return None, f"回条「{entry.get('回条编号', '')}」当前为{entry.get('status')}，不能确认报损"
        entry["status"] = target
        entry["pending"] = target in ("草稿", "待验收")
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        entry["签收状态"] = {"签收回条": "已签收", "确认报损": "已报损", "撤销回条": "已撤销"}.get(
            action, entry.get("签收状态", "待验收")
        )
        if remark:
            entry["备注说明"] = remark
        return entry, f"{self.ENTITY}（{entry.get('回条编号', '')}）已{action}"
