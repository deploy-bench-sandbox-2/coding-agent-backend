from inventory import Inventory


def stocked():
    inventory = Inventory()
    inventory.add("bolt", 10)
    inventory.add("nut", 4)
    return inventory


def test_add():
    assert stocked().count("bolt") == 10


def test_add_accumulates():
    inventory = stocked()
    inventory.add("bolt", 5)
    assert inventory.count("bolt") == 15


def test_add_rejects_zero():
    try:
        Inventory().add("bolt", 0)
    except ValueError:
        return
    raise AssertionError("adding zero should raise ValueError")


def test_remove():
    inventory = stocked()
    inventory.remove("bolt", 3)
    assert inventory.count("bolt") == 7


def test_remove_more_than_stock_is_refused():
    inventory = stocked()
    try:
        inventory.remove("nut", 5)
    except ValueError:
        assert inventory.count("nut") == 4
        return
    raise AssertionError("removing more than the stock should raise ValueError")


def test_count_unknown_item():
    assert stocked().count("washer") == 0


def test_total():
    assert stocked().total() == 14


def test_low_stock():
    assert stocked().low_stock(5) == ["nut"]
