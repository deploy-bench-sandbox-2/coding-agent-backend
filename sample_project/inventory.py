class Inventory:
    def __init__(self):
        self.stock = {}

    def add(self, name, quantity):
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        self.stock[name] = self.stock.get(name, 0) + quantity

    def remove(self, name, quantity):
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        self.stock[name] = self.stock.get(name, 0) - quantity

    def count(self, name):
        return self.stock.get(name, 0)

    def total(self):
        return sum(self.stock.values())

    def low_stock(self, threshold):
        return sorted(name for name, quantity in self.stock.items() if quantity < threshold)
