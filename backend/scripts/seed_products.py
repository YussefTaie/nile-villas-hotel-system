"""Seed test products using existing categories. Run with python scripts/seed_products.py.

Use --clear to delete every product whose name appears in SEED_PRODUCTS,
including any pre-existing product with the same name.
"""

import argparse
import asyncio
from decimal import Decimal
from pathlib import Path
import selectors
import sys

# Allow direct execution from any working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import delete, select

from app.db.session import async_session_factory, engine
from app.models import Category, Product

# Category name, product name, USD price, available.
SEED_PRODUCTS = [
    ("Food", "Egyptian Ful Breakfast Bowl", "4.50", True),
    ("Food", "Taameya Breakfast Plate", "4.00", True),
    ("Food", "Baladi Bread and White Cheese", "3.50", True),
    ("Food", "Herb Omelette with Toast", "4.75", True),
    ("Food", "Scrambled Eggs with Feta", "4.50", True),
    ("Food", "Honey Yogurt and Date Bowl", "4.25", True),
    ("Food", "Banana Pancakes with Honey", "5.50", True),
    ("Food", "Egyptian Breakfast Platter with Ful, Taameya, Cheese and Fresh Baladi Bread", "8.50", True),
    ("Food", "Lentil Soup", "3.25", True),
    ("Food", "Vegetable Soup", "3.00", True),
    ("Food", "Baladi Salad", "3.50", True),
    ("Food", "Baba Ghanoush with Bread", "4.00", True),
    ("Food", "Hummus with Olive Oil", "4.25", True),
    ("Food", "Tahini and Roasted Vegetable Plate", "4.75", True),
    ("Food", "Stuffed Vine Leaves", "4.50", True),
    ("Food", "Feta and Tomato Salad", "4.50", True),
    ("Food", "Grilled Chicken with Rice", "8.50", True),
    ("Food", "Chicken Kofta Sandwich", "5.50", True),
    ("Food", "Beef Kofta Platter", "10.50", True),
    ("Food", "Grilled Fish with Lemon", "11.50", True),
    ("Food", "Seafood Rice with Herbs", "10.75", False),
    ("Food", "Chicken Shawarma Wrap", "6.25", True),
    ("Food", "Vegetable Koshari", "5.25", True),
    ("Food", "Molokhia with Chicken and Rice", "8.75", True),
    ("Food", "Beef Hawawshi", "6.50", True),
    ("Food", "Roasted Vegetable Pasta", "7.00", True),
    ("Food", "Tomato and Basil Pasta", "6.75", True),
    ("Food", "Grilled Halloumi Sandwich", "6.00", True),
    ("Food", "Chicken Sandwich with Pickles and Garlic Sauce on Toasted Baladi Bread", "7.25", True),
    ("Food", "Seasonal Fruit Plate", "4.25", True),
    ("Food", "Basbousa with Cream", "3.50", True),
    ("Food", "Om Ali with Nuts", "4.75", True),
    ("Food", "Rice Pudding with Cinnamon", "3.25", True),
    ("Food", "Chocolate Date Cake", "4.50", False),
    ("Food", "Pistachio Kunafa Slice", "5.50", False),
    ("Drinks", "Mineral Water", "2.00", True),
    ("Drinks", "Sparkling Water", "2.75", True),
    ("Drinks", "Fresh Lemon Juice", "3.00", True),
    ("Drinks", "Fresh Orange Juice", "3.50", True),
    ("Drinks", "Mango Juice", "4.00", True),
    ("Drinks", "Guava Juice", "3.75", True),
    ("Drinks", "Watermelon Juice", "3.50", True),
    ("Drinks", "Mint Lemonade", "3.50", True),
    ("Drinks", "Hibiscus Cooler", "3.25", True),
    ("Drinks", "Date and Banana Smoothie", "4.50", True),
    ("Drinks", "Strawberry Yogurt Smoothie", "4.75", True),
    ("Drinks", "Egyptian Black Tea", "2.25", True),
    ("Drinks", "Mint Tea", "2.50", True),
    ("Drinks", "Karkadeh Tea", "2.75", True),
    ("Drinks", "Turkish Coffee", "3.00", True),
    ("Drinks", "Espresso", "2.75", True),
    ("Drinks", "Double Espresso", "3.50", True),
    ("Drinks", "Cappuccino", "4.00", True),
    ("Drinks", "Caffe Latte", "4.25", True),
    ("Drinks", "Iced Coffee with Milk", "4.25", True),
    ("Drinks", "Hot Chocolate", "4.00", True),
    ("Drinks", "Lemon and Ginger Tea", "3.00", True),
    ("Drinks", "Cola", "2.50", True),
    ("Drinks", "Ginger Ale", "2.75", True),
    ("Drinks", "Local Lager", "5.50", True),
    ("Drinks", "Egyptian Wheat Beer", "6.50", True),
    ("Drinks", "House Red Wine by the Glass", "7.50", True),
    ("Drinks", "House White Wine by the Glass", "7.50", True),
    ("Drinks", "Rosé Spritzer", "8.00", True),
    ("Drinks", "Gin and Tonic", "8.50", True),
    ("Drinks", "Vodka Lemon Cooler", "8.00", True),
    ("Drinks", "Rum and Cola", "8.00", True),
    ("Drinks", "Classic Mojito", "9.50", True),
    ("Drinks", "Virgin Mojito with Fresh Lime, Mint and Sparkling Water", "5.50", True),
    ("Drinks", "Mango and Hibiscus Mocktail with Crushed Ice and a Citrus Garnish", "6.25", False),
]


async def run(clear: bool) -> None:
    inserted = skipped = deleted = 0
    try:
        async with async_session_factory() as session:
            async with session.begin():
                names = [name for _, name, _, _ in SEED_PRODUCTS]
                if clear:
                    result = await session.execute(delete(Product).where(Product.name.in_(names)))
                    deleted = result.rowcount
                else:
                    categories = {
                        category.name: category.id
                        for category in (await session.scalars(select(Category))).all()
                    }
                    missing = {category for category, _, _, _ in SEED_PRODUCTS} - categories.keys()
                    if missing:
                        raise RuntimeError(f"Missing existing categories: {', '.join(sorted(missing))}")
                    existing = set((await session.scalars(select(Product.name).where(Product.name.in_(names)))).all())
                    for category, name, price, available in SEED_PRODUCTS:
                        if name in existing:
                            skipped += 1
                            continue
                        session.add(Product(
                            category_id=categories[category],
                            name=name,
                            unit_price_usd=Decimal(price),
                            is_available=available,
                            is_active=True,
                        ))
                        existing.add(name)
                        inserted += 1
    finally:
        await engine.dispose()
    print(f"inserted={inserted} skipped={skipped} deleted={deleted}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clear", action="store_true", help="Delete products with names in the seed list")
    args = parser.parse_args()
    if sys.platform == "win32":
        asyncio.run(run(args.clear), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))
    else:
        asyncio.run(run(args.clear))
