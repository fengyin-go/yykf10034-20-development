"""器材报损交接 × 开闭幕式验收 领域测试。

覆盖业务要求：
  - 已领用器材确认归还后进入待验收，库房可完好入库 / 仪式接收 / 标记待查损；
  - 待查损、已报损器材不能作为可用器材释放，仪式不能用损坏件补足清单；
  - 同一件报损重复送达只累计送达次数，可用库存只扣减一件；
  - 库房页面可查哪只已签收入库、哪只仍在等待验收、哪个库房办理未结束；
  - 开闭幕式验收页面关联并读取报损交接回条，两件有效设备齐备才能交班。
"""
from __future__ import annotations

import pytest

from app.services import service_for
from app.services.data_flow import flow_rehearsal_handover
from app.store import store


@pytest.fixture()
def handover_kit():
    """在同一领用单上准备两只测试用扩音器，测试结束后清理回条与器材。"""
    equipment = service_for("equipment")
    rows = store.rows("equipment")
    start_id = max((int(r.get("id", 0)) for r in rows), default=0) + 1
    order_no = "LY-TEST-HANDOVER"
    kit = []
    for name in ("测试扩音器A", "测试扩音器B"):
        entry, missing = equipment.create_entry({
            "器材名称": name,
            "规格型号": "AMP-TEST",
            "持用数量": 1,
            "出借数量": 0,
            "归还状态": "在库",
            "损坏情况": "",
            "上次盘点": "2026-11-29",
            "领用单号": "",
            "备注说明": "交接测试",
        })
        assert entry is not None and not missing
        entry["领用单号"] = order_no
        kit.append(entry)

    yield {
        "equipment": equipment,
        "order_no": order_no,
        "a": kit[0],
        "b": kit[1],
        "ids": [int(k["id"]) for k in kit],
    }

    receipt_rows = store.rows("damage_receipt")
    receipt_rows[:] = [r for r in receipt_rows if int(r.get("器材编号", 0)) not in
                       [int(k["id"]) for k in kit]]
    rows[:] = [r for r in rows if int(r.get("id", 0)) not in [int(k["id"]) for k in kit]]


def _act(service, entry_id: int, action: str, remark: str | None = None):
    return service.run_action(entry_id, action, remark)


class TestReturnAcceptanceFlow:
    """归还不再直接办结：待验收后由库房选择办理方式。"""

    def test_return_moves_to_waiting_acceptance(self, handover_kit):
        equipment = handover_kit["equipment"]
        a = handover_kit["a"]
        _act(equipment, int(a["id"]), "领用器材", handover_kit["order_no"])
        assert store.find("equipment", int(a["id"]))["status"] == "已领用"

        entry, message = _act(equipment, int(a["id"]), "确认归还", handover_kit["order_no"])
        assert entry is not None
        assert entry["status"] == "待验收"
        assert "等待库房验收" in message

    def test_intact_inbound_signs_off_warehouse(self, handover_kit):
        equipment = handover_kit["equipment"]
        a = handover_kit["a"]
        _act(equipment, int(a["id"]), "领用器材", handover_kit["order_no"])
        _act(equipment, int(a["id"]), "确认归还", handover_kit["order_no"])

        entry, _ = _act(equipment, int(a["id"]), "完好入库")
        assert entry["status"] == "可用"
        assert entry["归还状态"] == "完好入库"
        assert entry["abnormal"] is False

        overview = equipment.handover_overview()
        signed = [i for i in overview["signed_in"] if i["id"] == int(a["id"])]
        assert signed, "库房页面应能查到该器材已签收入库"

    def test_ceremony_receive_hands_over_to_next_rehearsal(self, handover_kit):
        equipment = handover_kit["equipment"]
        a = handover_kit["a"]
        _act(equipment, int(a["id"]), "领用器材", handover_kit["order_no"])
        _act(equipment, int(a["id"]), "确认归还", handover_kit["order_no"])

        entry, _ = _act(equipment, int(a["id"]), "仪式接收", "下一段彩排先领一只")
        assert entry["status"] == "已领用"
        assert entry["归还状态"] == "仪式接收"


class TestDamageConflictAndBlocking:
    """报损与归还冲突、损坏件不得释放。"""

    def test_damage_blocks_return_confirmation(self, handover_kit):
        equipment = handover_kit["equipment"]
        b = handover_kit["b"]
        _act(equipment, int(b["id"]), "领用器材", handover_kit["order_no"])

        marked, _ = _act(equipment, int(b["id"]), "标记待查损", "外壳破损")
        assert marked["status"] == "待查损"
        assert marked["abnormal"] is True

        blocked, message = _act(equipment, int(b["id"]), "确认归还", handover_kit["order_no"])
        assert blocked is None
        assert "冲突" in message or "不能" in message

    def test_damaged_equipment_cannot_be_released(self, handover_kit):
        equipment = handover_kit["equipment"]
        b = handover_kit["b"]
        _act(equipment, int(b["id"]), "领用器材", handover_kit["order_no"])
        _act(equipment, int(b["id"]), "标记待查损", "外壳破损")

        blocked, message = _act(equipment, int(b["id"]), "完好入库")
        assert blocked is None and "报损流程" in message
        blocked, message = _act(equipment, int(b["id"]), "仪式接收")
        assert blocked is None and "损坏件" in message

        _act(equipment, int(b["id"]), "报损器材", "核实功放烧毁")
        released, message = _act(equipment, int(b["id"]), "领用器材")
        assert released is None
        assert "不能当作可继续使用的器材释放" in message

    def test_damaged_item_cannot_fill_ceremony_checklist(self, handover_kit):
        equipment = handover_kit["equipment"]
        a, b = handover_kit["a"], handover_kit["b"]
        _act(equipment, int(a["id"]), "领用器材", handover_kit["order_no"])
        _act(equipment, int(b["id"]), "领用器材", handover_kit["order_no"])
        _act(equipment, int(b["id"]), "标记待查损", "外壳破损")
        _act(equipment, int(b["id"]), "报损器材", "核实功放烧毁")
        _act(equipment, int(a["id"]), "确认归还", handover_kit["order_no"])
        _act(equipment, int(a["id"]), "仪式接收", "下一段彩排")

        # 临时移走在库同类备件，确保结论只由 A（有效）与 B（损坏）决定
        rows = store.rows("equipment")
        spares = [
            r for r in rows
            if int(r.get("id", 0)) not in handover_kit["ids"]
            and "扩音器" in str(r.get("器材名称", ""))
            and str(r.get("status", "")) == "可用"
        ]
        for spare in spares:
            rows.remove(spare)
        try:
            ceremony = service_for("ceremony")
            entry, _ = ceremony.create_entry({
                "仪式类型": "开幕式彩排",
                "举办日期": "2026-11-29",
                "举办场地": "主体育馆",
                "物资清单": "扩音器2只",
                "关联领用单号": handover_kit["order_no"],
                "验收器材": "扩音器",
                "验收数量": 2,
            })
            report = ceremony.acceptance_report(int(entry["id"]))
            assert report["valid_count"] == 1
            assert report["handover_ready"] is False
            assert [i["器材名称"] for i in report["damaged_blocked"]] == ["测试扩音器B"]
            assert "不能用损坏件补足清单" in report["verdict"]
            store.rows("ceremony").remove(entry)
        finally:
            rows.extend(spares)


class TestDamageReceiptDedup:
    """同一件报损送达两次：回条只累计次数，库存只扣一件。"""

    def test_repeated_delivery_updates_one_receipt(self, handover_kit):
        equipment = handover_kit["equipment"]
        b = handover_kit["b"]
        _act(equipment, int(b["id"]), "领用器材", handover_kit["order_no"])
        _act(equipment, int(b["id"]), "标记待查损", "第一次送达：无声")
        _act(equipment, int(b["id"]), "标记待查损", "第二次送达：无声")

        receipts = [
            r for r in store.rows("damage_receipt")
            if int(r.get("器材编号", 0)) == int(b["id"])
        ]
        assert len(receipts) == 1, "同一器材重复报损只能生成一张回条"
        receipt = receipts[0]
        assert receipt["送达次数"] == 2
        assert receipt["报损数量"] == 1, "可用库存只能扣减一件"

        overview = equipment.handover_overview()
        blocked = [i for i in overview["damaged_blocked"] if i["id"] == int(b["id"])]
        assert blocked and blocked[0]["receipt_id"] == receipt["id"]

    def test_confirm_loss_closes_receipt_once(self, handover_kit):
        equipment = handover_kit["equipment"]
        b = handover_kit["b"]
        _act(equipment, int(b["id"]), "领用器材", handover_kit["order_no"])
        _act(equipment, int(b["id"]), "标记待查损", "无声")
        _act(equipment, int(b["id"]), "标记待查损", "无声")
        entry, _ = _act(equipment, int(b["id"]), "报损器材", "核实烧毁")

        assert entry["status"] == "已报损"
        receipt = next(
            r for r in store.rows("damage_receipt")
            if int(r.get("器材编号", 0)) == int(b["id"])
        )
        assert receipt["status"] == "已报损"
        assert receipt["报损数量"] == 1

        again, message = _act(equipment, int(b["id"]), "报损器材")
        assert again is None and "待查损" in message


class TestWarehouseOverview:
    """库房页面视图：签收 / 待验收 / 未结订单。"""

    def test_overview_tracks_open_and_signed_items(self, handover_kit):
        equipment = handover_kit["equipment"]
        a, b = handover_kit["a"], handover_kit["b"]
        _act(equipment, int(a["id"]), "领用器材", handover_kit["order_no"])
        _act(equipment, int(b["id"]), "领用器材", handover_kit["order_no"])
        _act(equipment, int(a["id"]), "确认归还", handover_kit["order_no"])
        _act(equipment, int(b["id"]), "标记待查损", "无声")

        overview = equipment.handover_overview()
        waiting_ids = {i["id"] for i in overview["waiting_acceptance"]}
        assert {int(a["id"]), int(b["id"])} <= waiting_ids

        order = next(o for o in overview["open_orders"]
                     if o["领用单号"] == handover_kit["order_no"])
        assert order["finished"] is False
        assert {i["id"] for i in order["open_items"]} == waiting_ids

        _act(equipment, int(a["id"]), "完好入库")
        overview = equipment.handover_overview()
        order = next(o for o in overview["open_orders"]
                     if o["领用单号"] == handover_kit["order_no"])
        signed = next(i for i in overview["signed_in"] if i["id"] == int(a["id"]))
        assert signed["status"] == "可用"
        # B 仍待查损，库房办理还没结束
        assert order["finished"] is False
        assert [i["id"] for i in order["open_items"]] == [int(b["id"])]


class TestRehearsalHandoverFlow:
    """端到端数据流：A 先领、B 报损、补 C 后两件有效设备交班。"""

    def test_flow_runs_and_reports_handover_ready(self):
        result = flow_rehearsal_handover()
        assert result["flow"] == "rehearsal_handover"
        assert "error" not in result
        statuses = [step["status"] for step in result["steps"]]
        assert "fail" not in statuses

        summary = result["summary"]
        assert summary["receipt_deliveries"] == 2
        assert summary["unique_loss_count"] == 1
        assert summary["required_equipment"] == 2
        assert summary["valid_equipment"] >= 2
        assert summary["handover_ready"] is True

        # 回条可在验收报告中被开闭幕式读取
        ceremony = service_for("ceremony")
        entry = next(
            c for c in store.rows("ceremony")
            if str(c.get("关联领用单号", "")) == "LY-20261008-01"
        )
        report = ceremony.acceptance_report(int(entry["id"]))
        assert report["receipt_count"] >= 1
        assert any(r["器材名称"] == "扩音器B" for r in report["damage_receipts"])
        blocked_names = [i["器材名称"] for i in report["damaged_blocked"]]
        assert "扩音器B" in blocked_names
        valid_names = [i["器材名称"] for i in report["valid_equipment"]]
        spare_names = [i["器材名称"] for i in report["spare_equipment"]]
        assert "扩音器A" in valid_names
        assert "扩音器C" in spare_names
        assert report["valid_count"] == len(valid_names) + len(spare_names)

    def test_flow_is_idempotent_on_repeat(self):
        first = flow_rehearsal_handover()
        second = flow_rehearsal_handover()
        assert "fail" not in [s["status"] for s in second["steps"]]
        # 重复执行不改变唯一报损件数与回条数量
        assert first["summary"]["unique_loss_count"] == second["summary"]["unique_loss_count"]
        b = next(r for r in store.rows("equipment") if r.get("器材名称") == "扩音器B")
        receipts = [r for r in store.rows("damage_receipt")
                    if int(r.get("器材编号", 0)) == int(b["id"])]
        assert len(receipts) == 1
