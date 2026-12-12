import pytest

from fabspares.policies import BaseStock, MinMax, ReorderQty


def test_base_stock_is_one_for_one():
    p = BaseStock(4)
    assert p.initial_stock == 4
    assert p.order_qty(3) == 1 and p.order_qty(4) == 0 and p.order_qty(1) == 3
    assert p.name == "base stock S=4"


def test_min_max_orders_up_to_S():
    p = MinMax(2, 6)
    assert p.order_qty(3) == 0 and p.order_qty(2) == 4 and p.order_qty(-1) == 7


def test_reorder_qty_uses_multiples_of_Q():
    p = ReorderQty(2, 3)
    assert p.initial_stock == 5
    assert p.order_qty(3) == 0 and p.order_qty(2) == 3 and p.order_qty(-2) == 6


@pytest.mark.parametrize("bad", [lambda: MinMax(3, 3), lambda: ReorderQty(1, 0), lambda: BaseStock(-1)])
def test_invalid_parameters_raise(bad):
    with pytest.raises(ValueError):
        bad()
