"""器材管理领域服务。

在通用骨架之上实现「领用 → 归还 → 库房验收 → 再领用/报损」的交接状态机：
  - 归还不再直接办结：已领用器材确认归还后进入「待验收」，库房可选择
    「完好入库」或「仪式接收」，有损件先「标记待查损」，核实后再「报损器材」。
  - 报损会同步生成/更新报损交接回条（damage_receipt），同一件多次送达只累计
    送达次数，可用库存只扣减一件。
  - 已确认有损（待查损/已报损）的器材不能作为可用器材释放，仪式交接不能用
    损坏件补足清单。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 库房办理尚未结束的状态：负责人回到库房页面据此查看哪只仍在等待验收。
OPEN_HANDOVER_STATUSES = ("待验收", "待查损")
# 已确认有损、不得再作为可继续使用器材释放的状态。
DAMAGED_STATUSES = ("待查损", "已报损")


class EquipmentService(BaseModuleService):
    MODULE = "equipment"
    ENTITY = "器材"
    OPERATION_TERM = "领用器材"
    LIST_FIELDS = [
        "器材名称", "规格型号", "持用数量", "出借数量", "归还状态",
        "损坏情况", "上次盘点", "领用单号", "备注说明",
    ]
    REQUIRED_FIELDS = ["器材名称", "规格型号", "持用数量"]
    STATUS_ORDER = ["草稿", "可用", "已领用", "待验收", "待查损", "已归还", "已报损"]
    ACTION_RULES = {
        "领用器材": "已领用",
        "确认归还": "待验收",
        "标记待查损": "待查损",
        "完好入库": "可用",
        "仪式接收": "已领用",
        "报损器材": "已报损",
    }
    NEGATIVE_ACTIONS = ["标记待查损", "报损器材"]

    # ── 动作分派：每个动作一条明确的业务校验，路由层不做业务判断 ──
    def run_action(
        self, entry_id: int, action: str, remark: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        handlers = {
            "领用器材": self._do_checkout,
            "确认归还": self._do_return,
            "标记待查损": self._do_mark_damage,
            "完好入库": self._do_intact_inbound,
            "仪式接收": self._do_ceremony_receive,
            "报损器材": self._do_confirm_loss,
        }
        return handlers[action](entry, (remark or "").strip())

    # ── 领用 ──
    def _do_checkout(
        self, entry: dict[str, Any], remark: str
    ) -> tuple[dict[str, Any] | None, str]:
        status = str(entry.get("status", ""))
        if status in DAMAGED_STATUSES:
            return None, (
                f"器材「{entry.get('器材名称', '')}」已确认有损（{status}），"
                "不能当作可继续使用的器材释放领用"
            )
        if status in OPEN_HANDOVER_STATUSES:
            return None, (
                f"器材「{entry.get('器材名称', '')}」的库房办理尚未结束（{status}），"
                "请先完成验收交接再领用"
            )
        entry["status"] = "已领用"
        entry["pending"] = True
        entry["abnormal"] = False
        entry["归还状态"] = "已领用"
        if remark:
            entry["领用单号"] = remark
        return entry, f"器材「{entry.get('器材名称', '')}」已领用"

    # ── 归还确认：进入待验收，不直接办结 ──
    def _do_return(
        self, entry: dict[str, Any], remark: str
    ) -> tuple[dict[str, Any] | None, str]:
        status = str(entry.get("status", ""))
        if status != "已领用":
            if status in DAMAGED_STATUSES:
                return None, (
                    f"器材「{entry.get('器材名称', '')}」已进入{status}流程，"
                    "归还确认与报损发生冲突，不能再按完好件归还"
                )
            if status == "待验收":
                return None, f"器材「{entry.get('器材名称', '')}」已在等待库房验收，无需重复归还"
            return None, f"器材「{entry.get('器材名称', '')}」当前状态为{status}，不能办理归还"
        entry["status"] = "待验收"
        entry["pending"] = True
        entry["归还状态"] = "待验收"
        if remark:
            entry["领用单号"] = remark
        return entry, (
            f"器材「{entry.get('器材名称', '')}」归还已登记，等待库房验收"
            "（可完好入库、仪式接收或标记待查损）"
        )

    # ── 标记待查损：报损送达，生成/更新交接回条，库存只扣一次 ──
    def _do_mark_damage(
        self, entry: dict[str, Any], remark: str
    ) -> tuple[dict[str, Any] | None, str]:
        status = str(entry.get("status", ""))
        if status == "已报损":
            return None, f"器材「{entry.get('器材名称', '')}」已完成报损，不能重复标记"
        if status not in ("已领用", "待验收", "待查损"):
            return None, (
                f"器材「{entry.get('器材名称', '')}」当前状态为{status}，"
                "只有领用在外或待验收的器材可以标记待查损"
            )
        receipt = self._upsert_receipt(entry, remark or entry.get("损坏情况") or "报损待查")
        repeated = status == "待查损"
        entry["status"] = "待查损"
        entry["pending"] = True
        entry["abnormal"] = True
        entry["归还状态"] = "待查损"
        entry["损坏情况"] = remark or entry.get("损坏情况") or "报损待查"
        if repeated:
            return entry, (
                f"器材「{entry.get('器材名称', '')}」报损再次送达，回条送达次数累计为"
                f" {receipt.get('送达次数')} 次；该件已从可用库存扣减，不重复扣减"
            )
        return entry, (
            f"器材「{entry.get('器材名称', '')}」已标记待查损并生成报损交接回条"
            f"（{receipt.get('回条编号')}），不得作为可用器材释放"
        )

    # ── 完好入库：仅待验收且无损坏记录的器材可签收 ──
    def _do_intact_inbound(
        self, entry: dict[str, Any], remark: str
    ) -> tuple[dict[str, Any] | None, str]:
        status = str(entry.get("status", ""))
        if status in DAMAGED_STATUSES:
            return None, (
                f"器材「{entry.get('器材名称', '')}」为{status}件，不能办理完好入库，"
                "请走报损流程"
            )
        if status != "待验收":
            return None, (
                f"器材「{entry.get('器材名称', '')}」当前状态为{status}，"
                "只有待验收器材可以核对完好后入库"
            )
        entry["status"] = "可用"
        entry["pending"] = True
        entry["abnormal"] = False
        entry["归还状态"] = "完好入库"
        entry["损坏情况"] = ""
        self._sign_receipt(entry, "库房完好入库签收")
        return entry, f"器材「{entry.get('器材名称', '')}」核对完好，已签收入库"

    # ── 仪式接收：待验收的完好件直接转交下一段彩排，相当于再次领用 ──
    def _do_ceremony_receive(
        self, entry: dict[str, Any], remark: str
    ) -> tuple[dict[str, Any] | None, str]:
        status = str(entry.get("status", ""))
        if status in DAMAGED_STATUSES:
            return None, (
                f"器材「{entry.get('器材名称', '')}」为{status}件，仪式交接不能用损坏件"
                "补足清单"
            )
        if status != "待验收":
            return None, (
                f"器材「{entry.get('器材名称', '')}」当前状态为{status}，"
                "只有待验收的完好器材可以由仪式接收"
            )
        entry["status"] = "已领用"
        entry["pending"] = True
        entry["abnormal"] = False
        entry["归还状态"] = "仪式接收"
        self._sign_receipt(entry, remark or "仪式负责人接收转交彩排")
        return entry, (
            f"器材「{entry.get('器材名称', '')}」已由仪式接收，直接转交下一段彩排使用"
        )

    # ── 确认报损：待查损核实后办结，回条同步为已报损 ──
    def _do_confirm_loss(
        self, entry: dict[str, Any], remark: str
    ) -> tuple[dict[str, Any] | None, str]:
        status = str(entry.get("status", ""))
        if status != "待查损":
            return None, (
                f"器材「{entry.get('器材名称', '')}」当前状态为{status}，"
                "须先标记待查损并核实后才能确认报损"
            )
        receipt = self._find_receipt(entry)
        if receipt is None:
            # 兜底：历史数据可能没有回条，补建一张但不重复累计送达次数
            receipt = self._upsert_receipt(entry, remark or entry.get("损坏情况") or "确认报损")
        receipt["status"] = "已报损"
        receipt["pending"] = False
        receipt["签收状态"] = "已报损"
        entry["status"] = "已报损"
        entry["pending"] = False
        entry["abnormal"] = True
        entry["归还状态"] = "已报损"
        if remark:
            entry["损坏情况"] = remark
        return entry, (
            f"器材「{entry.get('器材名称', '')}」已确认报损，回条"
            f"（{receipt.get('回条编号')}）同步办结，可用库存已扣减"
        )

    # ── 报损交接回条台账 ──
    def _find_receipt(self, entry: dict[str, Any]) -> dict[str, Any] | None:
        equipment_id = int(entry.get("id", 0))
        order_no = str(entry.get("领用单号") or "")
        return next(
            (r for r in store.rows("damage_receipt")
             if int(r.get("器材编号", 0)) == equipment_id
             and str(r.get("领用单号", "")) == order_no),
            None,
        )

    def _upsert_receipt(
        self, entry: dict[str, Any], damage_note: str
    ) -> dict[str, Any]:
        """按（领用单号 + 器材）找回条；找不到则新建，重复送达只累计次数。"""
        rows = store.rows("damage_receipt")
        equipment_id = int(entry.get("id", 0))
        order_no = str(entry.get("领用单号") or "")
        receipt = next(
            (r for r in rows
             if int(r.get("器材编号", 0)) == equipment_id
             and str(r.get("领用单号", "")) == order_no),
            None,
        )
        ceremony_id = self._find_ceremony_id(order_no)
        if receipt is None:
            receipt = {
                "id": max((int(r.get("id", 0)) for r in rows), default=0) + 1,
                "status": "待验收",
                "pending": True,
                "abnormal": True,
                "回条编号": f"BS-{equipment_id:04d}",
                "领用单号": order_no,
                "器材编号": equipment_id,
                "器材名称": entry.get("器材名称", ""),
                "损坏情况": damage_note,
                "报损数量": 1,
                "送达次数": 1,
                "关联仪式": ceremony_id,
                "签收状态": "待验收",
                "备注说明": "报损送达，等待库房/仪式验收",
            }
            rows.append(receipt)
        else:
            receipt["送达次数"] = int(receipt.get("送达次数", 1)) + 1
            receipt["损坏情况"] = damage_note
            if ceremony_id and not receipt.get("关联仪式"):
                receipt["关联仪式"] = ceremony_id
        return receipt

    def _sign_receipt(self, entry: dict[str, Any], note: str) -> None:
        rows = store.rows("damage_receipt")
        equipment_id = int(entry.get("id", 0))
        for receipt in rows:
            if int(receipt.get("器材编号", 0)) == equipment_id:
                receipt["status"] = "已签收"
                receipt["pending"] = False
                receipt["签收状态"] = "已签收"
                receipt["备注说明"] = note

    @staticmethod
    def _find_ceremony_id(order_no: str) -> str:
        if not order_no:
            return ""
        for ceremony in store.rows("ceremony"):
            if str(ceremony.get("关联领用单号", "")) == order_no:
                return str(ceremony.get("id", ""))
        return ""

    # ── 库房页面视图：签收情况、等待验收、可用库存、未结订单 ──
    def handover_overview(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        receipts = store.rows("damage_receipt")
        receipt_by_equipment = {
            int(r.get("器材编号", 0)): r for r in receipts
        }
        items: list[dict[str, Any]] = []
        stock = {status: 0 for status in self.STATUS_ORDER}
        stock["持用总量"] = 0
        stock["可用库存"] = 0
        open_orders: dict[str, dict[str, Any]] = {}

        for row in rows:
            status = str(row.get("status", ""))
            if status in stock:
                stock[status] += 1
            try:
                stock["持用总量"] += int(row.get("持用数量", 0) or 0)
            except (TypeError, ValueError):
                pass
            if status == "可用":
                stock["可用库存"] += 1
            receipt = receipt_by_equipment.get(int(row.get("id", 0)))
            item = {
                "id": row.get("id"),
                "器材名称": row.get("器材名称", ""),
                "规格型号": row.get("规格型号", ""),
                "领用单号": row.get("领用单号", ""),
                "status": status,
                "归还状态": row.get("归还状态", ""),
                "损坏情况": row.get("损坏情况", ""),
                "open_handover": status in OPEN_HANDOVER_STATUSES,
                "damaged_blocked": status in DAMAGED_STATUSES,
                "receipt_id": receipt.get("id") if receipt else None,
                "receipt_status": receipt.get("status") if receipt else None,
            }
            items.append(item)
            order_no = str(row.get("领用单号") or "")
            if order_no:
                order = open_orders.setdefault(order_no, {
                    "领用单号": order_no,
                    "items": [],
                    "open_items": [],
                    "finished": True,
                })
                order["items"].append(item)
                if item["open_handover"]:
                    order["finished"] = False
                    order["open_items"].append(item)

        return {
            "module": self.MODULE,
            "items": items,
            "receipts": [dict(r) for r in receipts],
            "stock": stock,
            "open_orders": list(open_orders.values()),
            "signed_in": [i for i in items if i["status"] == "可用" and i["归还状态"] == "完好入库"],
            "waiting_acceptance": [i for i in items if i["open_handover"]],
            "damaged_blocked": [i for i in items if i["damaged_blocked"]],
        }

    def domain_snapshot(self) -> dict[str, Any]:
        snapshot = super().domain_snapshot()
        overview = self.handover_overview()
        snapshot["stock"] = overview["stock"]
        snapshot["open_handover"] = len(overview["waiting_acceptance"])
        snapshot["receipts"] = len(overview["receipts"])
        return snapshot
