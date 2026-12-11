from datetime import date

from app.supply_risk.plans import Plan, PlanReceipt, allocate_plans, latest_start


def test_latest_start_uses_configurable_internal_slas():
    assert latest_start(date(2027, 6, 30), 100) == date(2027, 3, 2)
    assert latest_start(date(2027, 6, 30), 100, approval=0, receipt=0) == date(2027, 3, 22)


def test_active_plans_do_not_share_stock_and_cancellation_frees_it():
    early = Plan("early", 6, date(2027, 3, 10), 30, linked_order_id="order-a")
    late = Plan("late", 6, date(2027, 4, 10), 30)
    first, second = allocate_plans([late, early], 8, [])
    assert (first.stock, second.stock, second.gap) == (6, 2, 4)
    assert second.action == "ORDER"
    cancelled = Plan("early", 6, early.needed_on, 30, cancelled=True, linked_order_id="order-a")
    by_plan = {item.plan_id: item for item in allocate_plans([late, cancelled], 8, [])}
    assert by_plan["late"].stock == 6
    assert by_plan["early"].stock == 0
    assert by_plan["early"].action == "REVIEW_LINKED_ORDER"
    assert by_plan["early"].linked_order_id == "order-a"


def test_receipt_only_covers_eligible_plans_once_and_past_deadline_escalates():
    plans = [
        Plan("earlier", 4, date(2027, 3, 1), 30),
        Plan("later", 4, date(2027, 3, 15), 30),
        Plan("last", 4, date(2027, 3, 20), 30),
    ]
    receipt = PlanReceipt("order-b", 5, date(2027, 3, 10))
    result = allocate_plans(plans, 0, [receipt], as_of=date(2027, 2, 15))
    assert [(item.receipts, item.gap) for item in result] == [(0, 4), (4, 0), (1, 3)]
    assert [item.action for item in result] == ["ESCALATE", None, "ESCALATE"]
