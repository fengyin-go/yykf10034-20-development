"""开闭幕式领域服务。

在通用骨架之上增加彩排物资验收：
  - 仪式单可关联同一份领用单号，验收时读取该单据下的器材交接状态与
    报损交接回条（damage_receipt）。
  - 已确认有损（待查损/已报损）的器材不计入有效设备，不能用损坏件补足清单。
  - 验收只读取交接事实、给出验收结论，不替器材模块改动器材状态。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.equipment import DAMAGED_STATUSES, OPEN_HANDOVER_STATUSES
from app.store import store


class CeremonyService(BaseModuleService):
    MODULE = "ceremony"
    ENTITY = "仪式单"
    OPERATION_TERM = "确认仪式"
    LIST_FIELDS = [
        "仪式类型", "举办日期", "举办场地", "参与人员", "节目流程",
        "物资清单", "彩排时间", "关联领用单号", "验收器材", "验收数量",
        "备注说明",
    ]
    REQUIRED_FIELDS = ["仪式类型", "举办日期", "举办场地"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已完成"]
    ACTION_RULES = {"确认仪式": "已确认", "调整流程": "待确认", "完成仪式": "已完成"}
    NEGATIVE_ACTIONS = []

    def run_action(
        self, entry_id: int, action: str, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        if action == "验收物资":
            entry = self.get_entry(entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            report = self.acceptance_report(entry_id)
            entry["备注说明"] = (
                f"物资验收：{report['verdict']}（有效 {report['valid_count']}/"
                f"需 {report['required_count']}）"
            )
            return entry, f"仪式单 {entry_id} 已完成物资验收读取，结论：{report['verdict']}"
        return super().run_action(entry_id, action, remark)

    def acceptance_report(self, entry_id: int) -> dict[str, Any]:
        """验收页面：关联并读取报损交接回条，核对器材与仪式清单。"""
        entry = self.get_entry(entry_id)
        if entry is None:
            return {"ok": False, "message": f"仪式单 {entry_id} 不存在或已归档"}

        order_no = str(entry.get("关联领用单号", ""))
        required = self._required_count(entry)
        equipment_rows = store.rows("equipment")
        receipt_rows = store.rows("damage_receipt")

        scoped = [
            row for row in equipment_rows
            if not order_no or str(row.get("领用单号", "")) == order_no
        ]
        scoped_ids = {int(r.get("id", 0)) for r in scoped}
        wanted = str(entry.get("验收器材", "")).strip()

        def _is_spare(row: dict[str, Any]) -> bool:
            if int(row.get("id", 0)) in scoped_ids or str(row.get("status", "")) != "可用":
                return False
            if not wanted:
                return True
            return wanted in str(row.get("器材名称", "")) or wanted in str(row.get("规格型号", ""))

        # 在库可用备件：不在本单据上、状态可用的同类器材，可作为补入件交班
        spare_pool = [row for row in equipment_rows if _is_spare(row)]
        receipts = [
            dict(r) for r in receipt_rows
            if not order_no
            or str(r.get("领用单号", "")) == order_no
            or str(r.get("关联仪式", "")) == str(entry_id)
        ]

        valid: list[dict[str, Any]] = []
        spare: list[dict[str, Any]] = []
        waiting: list[dict[str, Any]] = []
        blocked: list[dict[str, Any]] = []
        can_take_now: list[dict[str, Any]] = []
        for row in scoped:
            status = str(row.get("status", ""))
            brief = {
                "id": row.get("id"),
                "器材名称": row.get("器材名称", ""),
                "规格型号": row.get("规格型号", ""),
                "领用单号": row.get("领用单号", ""),
                "status": status,
                "归还状态": row.get("归还状态", ""),
                "损坏情况": row.get("损坏情况", ""),
            }
            if status in DAMAGED_STATUSES:
                blocked.append(brief)
            elif status in OPEN_HANDOVER_STATUSES:
                waiting.append(brief)
            elif status in ("可用", "已领用", "已归还"):
                valid.append(brief)
            if status == "待验收":
                # 待验收且未被确认损坏：可先被仪式接收，用于下一段彩排
                can_take_now.append(brief)

        for row in spare_pool:
            spare.append({
                "id": row.get("id"),
                "器材名称": row.get("器材名称", ""),
                "规格型号": row.get("规格型号", ""),
                "领用单号": row.get("领用单号", ""),
                "status": str(row.get("status", "")),
                "归还状态": row.get("归还状态", ""),
                "损坏情况": row.get("损坏情况", ""),
            })

        # 有效设备 = 单据上的有效件 + 可补入的在库备件
        valid_count = len(valid) + len(spare)
        open_warehouse = [
            {
                "id": item["id"],
                "器材名称": item["器材名称"],
                "status": item["status"],
            }
            for item in waiting
        ]
        handover_ready = valid_count >= required
        shortfall = max(0, required - valid_count)
        if handover_ready:
            verdict = "验收通过：有效设备满足彩排交班数量"
        elif can_take_now and valid_count + len(can_take_now) >= required:
            verdict = "可先领取：待验收完好件经仪式接收后可凑齐，库房仍有办理未结束"
        else:
            verdict = "验收不通过：有效设备不足，且不能用损坏件补足清单"

        # 回条送达次数去重核对：同一器材的多次送达只算一件报损
        unique_loss = {r.get("器材编号") for r in receipts}
        return {
            "ok": True,
            "ceremony_id": entry_id,
            "order_no": order_no,
            "required_count": required,
            "valid_count": valid_count,
            "shortfall": shortfall,
            "handover_ready": handover_ready,
            "verdict": verdict,
            "valid_equipment": valid,
            "spare_equipment": spare,
            "waiting_acceptance": waiting,
            "damaged_blocked": blocked,
            "can_take_now": can_take_now,
            "open_warehouse": open_warehouse,
            "damage_receipts": receipts,
            "receipt_count": len(receipts),
            "unique_loss_count": len(unique_loss),
        }

    @staticmethod
    def _required_count(entry: dict[str, Any]) -> int:
        try:
            value = int(entry.get("验收数量", 0) or 0)
            if value > 0:
                return value
        except (TypeError, ValueError):
            pass
        text = str(entry.get("物资清单", ""))
        import re
        numbers = [int(n) for n in re.findall(r"(\d+)\s*(?:只|台|个|套)", text)]
        return sum(numbers) if numbers else 0
