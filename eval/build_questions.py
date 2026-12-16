"""Write eval/questions.jsonl: question, gold SQL, and the knowledge chunks it needs.

Questions are written so that a correct answer depends on the company's own
definitions (fiscal year, net vs gross revenue, sales regions, as-of date,
restocking rule...) - the cases where a model guessing from the schema fails.
Run this script to regenerate the file; it also checks every gold query runs.
"""

import json
import sqlite3
from pathlib import Path

NET = 'SUM(od.UnitPrice * od.Quantity * (1 - od.Discount))'
REGION = """CASE
  WHEN o.ShipCountry IN ('USA','Canada','Mexico') THEN 'North America'
  WHEN o.ShipCountry IN ('Brazil','Venezuela','Argentina') THEN 'South America'
  WHEN o.ShipCountry IN ('Germany','France','UK','Ireland','Belgium','Switzerland','Austria') THEN 'Western Europe'
  WHEN o.ShipCountry IN ('Spain','Italy','Portugal') THEN 'Southern Europe'
  ELSE 'Northern & Eastern Europe' END"""
FY23 = "date(o.OrderDate) BETWEEN '2022-07-01' AND '2023-06-30'"
L12 = "date(o.OrderDate) > '2022-10-28' AND date(o.OrderDate) <= '2023-10-28'"

Q = [
    # --- revenue definitions
    ("What was total net revenue in calendar year 2022?", ["metric:net_revenue", "table:order_details", "table:dates"],
     f"SELECT ROUND({NET},2) FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID WHERE strftime('%Y',o.OrderDate)='2022'"),
    ("2022 年的總營收是多少？", ["metric:net_revenue", "table:dates"],
     f"SELECT ROUND({NET},2) FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID WHERE strftime('%Y',o.OrderDate)='2022'"),
    ("What was net revenue in fiscal year 2023?", ["metric:net_revenue", "rule:fiscal_year"],
     f"SELECT ROUND({NET},2) FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID WHERE {FY23}"),
    ("FY2022 的淨營收是多少？", ["metric:net_revenue", "rule:fiscal_year"],
     f"SELECT ROUND({NET},2) FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID WHERE date(o.OrderDate) BETWEEN '2021-07-01' AND '2022-06-30'"),
    ("What were gross sales before discount in 2021?", ["metric:gross_sales", "table:dates"],
     "SELECT ROUND(SUM(od.UnitPrice*od.Quantity),2) FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID WHERE strftime('%Y',o.OrderDate)='2021'"),
    ("How much discount was given in total across all orders?", ["metric:discount_amount"],
     "SELECT ROUND(SUM(od.UnitPrice*od.Quantity*od.Discount),2) FROM \"Order Details\" od"),
    ("Net revenue in Q3 of fiscal year 2023?", ["metric:net_revenue", "rule:fiscal_year"],
     f"SELECT ROUND({NET},2) FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID WHERE date(o.OrderDate) BETWEEN '2023-01-01' AND '2023-03-31'"),
    ("FY2023 第一季（會計年度）的營收是多少？", ["metric:net_revenue", "rule:fiscal_year"],
     f"SELECT ROUND({NET},2) FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID WHERE date(o.OrderDate) BETWEEN '2022-07-01' AND '2022-09-30'"),
    ("Which fiscal quarter of FY2022 had the highest net revenue? Return the quarter label Q1-Q4.", ["metric:net_revenue", "rule:fiscal_year"],
     f"""SELECT q FROM (SELECT CASE WHEN CAST(strftime('%m',o.OrderDate) AS INT) BETWEEN 7 AND 9 THEN 'Q1'
     WHEN CAST(strftime('%m',o.OrderDate) AS INT) BETWEEN 10 AND 12 THEN 'Q2' WHEN CAST(strftime('%m',o.OrderDate) AS INT) BETWEEN 1 AND 3 THEN 'Q3' ELSE 'Q4' END q,
     {NET} r FROM Orders o JOIN "Order Details" od ON od.OrderID=o.OrderID WHERE date(o.OrderDate) BETWEEN '2021-07-01' AND '2022-06-30' GROUP BY q) ORDER BY r DESC LIMIT 1"""),
    # --- regions
    ("Which sales region had the highest net revenue in FY2023?", ["rule:sales_regions", "metric:net_revenue", "rule:fiscal_year"],
     f"SELECT region FROM (SELECT {REGION} region, {NET} r FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID WHERE {FY23} GROUP BY region) ORDER BY r DESC LIMIT 1"),
    ("各銷售區域在 2022 年的淨營收分別是多少？", ["rule:sales_regions", "metric:net_revenue"],
     f"SELECT {REGION} region, ROUND({NET},2) FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID WHERE strftime('%Y',o.OrderDate)='2022' GROUP BY region"),
    ("How many orders shipped to Southern Europe in calendar 2020?", ["rule:sales_regions", "metric:order_count"],
     "SELECT COUNT(DISTINCT o.OrderID) FROM Orders o WHERE o.ShipCountry IN ('Spain','Italy','Portugal') AND strftime('%Y',o.OrderDate)='2020'"),
    ("Net revenue from South America in the last 12 months?", ["rule:sales_regions", "rule:as_of_date", "metric:net_revenue"],
     f"SELECT ROUND({NET},2) FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID WHERE o.ShipCountry IN ('Brazil','Venezuela','Argentina') AND {L12}"),
    ("北美區（North America）FY2023 的平均客單價是多少？", ["rule:sales_regions", "metric:average_order_value", "rule:fiscal_year"],
     f"SELECT ROUND({NET}/COUNT(DISTINCT o.OrderID),2) FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID WHERE o.ShipCountry IN ('USA','Canada','Mexico') AND {FY23}"),
    # --- orders / AOV
    ("How many orders were placed in fiscal year 2023?", ["metric:order_count", "rule:fiscal_year"],
     f"SELECT COUNT(DISTINCT o.OrderID) FROM Orders o WHERE {FY23}"),
    ("What was the average order value in 2021?", ["metric:average_order_value", "table:dates"],
     f"SELECT ROUND({NET}/COUNT(DISTINCT o.OrderID),2) FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID WHERE strftime('%Y',o.OrderDate)='2021'"),
    ("過去 12 個月有幾張訂單？", ["metric:order_count", "rule:as_of_date"],
     f"SELECT COUNT(DISTINCT o.OrderID) FROM Orders o WHERE {L12}"),
    ("Net revenue in the last 12 months?", ["metric:net_revenue", "rule:as_of_date"],
     f"SELECT ROUND({NET},2) FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID WHERE {L12}"),
    # --- shipping
    ("What is the overall late shipment rate?", ["metric:late_shipment_rate", "metric:late_shipment"],
     "SELECT ROUND(AVG(date(ShippedDate) > date(RequiredDate)),4) FROM Orders WHERE ShippedDate IS NOT NULL"),
    ("哪一家貨運公司的延遲出貨率最高？", ["metric:late_shipment_rate", "table:employees_shippers"],
     "SELECT s.CompanyName FROM Orders o JOIN Shippers s ON s.ShipperID=o.ShipVia WHERE o.ShippedDate IS NOT NULL GROUP BY s.CompanyName ORDER BY AVG(date(o.ShippedDate) > date(o.RequiredDate)) DESC LIMIT 1"),
    ("How many orders shipped late in FY2023?", ["metric:late_shipment", "rule:fiscal_year"],
     f"SELECT COUNT(*) FROM Orders o WHERE o.ShippedDate IS NOT NULL AND date(o.ShippedDate) > date(o.RequiredDate) AND {FY23}"),
    ("Late shipment rate by sales region in 2022 (fraction).", ["metric:late_shipment_rate", "rule:sales_regions"],
     f"SELECT {REGION} region, ROUND(AVG(date(o.ShippedDate) > date(o.RequiredDate)),4) FROM Orders o WHERE o.ShippedDate IS NOT NULL AND strftime('%Y',o.OrderDate)='2022' GROUP BY region"),
    ("How many orders have not been shipped yet?", ["table:orders", "metric:late_shipment"],
     "SELECT COUNT(*) FROM Orders WHERE ShippedDate IS NULL"),
    ("What is the freight ratio (freight / net revenue) for 2022?", ["metric:freight_ratio", "metric:net_revenue"],
     f"""SELECT ROUND((SELECT SUM(Freight) FROM Orders o WHERE strftime('%Y',o.OrderDate)='2022') /
     (SELECT {NET} FROM Orders o JOIN "Order Details" od ON od.OrderID=o.OrderID WHERE strftime('%Y',o.OrderDate)='2022'),4)"""),
    ("2023 年總運費是多少？", ["metric:freight_ratio", "table:orders"],
     "SELECT ROUND(SUM(Freight),2) FROM Orders o WHERE strftime('%Y',o.OrderDate)='2023'"),
    # --- customers
    ("How many active customers are there?", ["rule:active_customer", "rule:as_of_date"],
     f"SELECT COUNT(DISTINCT o.CustomerID) FROM Orders o WHERE {L12}"),
    ("目前有幾位活躍客戶？", ["rule:active_customer", "rule:as_of_date"],
     f"SELECT COUNT(DISTINCT o.CustomerID) FROM Orders o WHERE {L12}"),
    ("Which customer generated the most net revenue in FY2023? Give the company name.", ["metric:net_revenue", "rule:people_names", "rule:fiscal_year"],
     f"SELECT c.CompanyName FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID JOIN Customers c ON c.CustomerID=o.CustomerID WHERE {FY23} GROUP BY c.CompanyName ORDER BY {NET} DESC LIMIT 1"),
    ("How many customers have never placed an order?", ["table:customers"],
     "SELECT COUNT(*) FROM Customers c WHERE c.CustomerID NOT IN (SELECT CustomerID FROM Orders WHERE CustomerID IS NOT NULL)"),
    # --- products / inventory
    ("Which products need restocking? List product names.", ["rule:restock", "rule:discontinued"],
     "SELECT ProductName FROM Products WHERE UnitsInStock + UnitsOnOrder <= ReorderLevel AND Discontinued = 0"),
    ("目前需要補貨的商品有幾項？", ["rule:restock", "rule:discontinued"],
     "SELECT COUNT(*) FROM Products WHERE UnitsInStock + UnitsOnOrder <= ReorderLevel AND Discontinued = 0"),
    ("What is the current inventory value?", ["rule:stock_value", "rule:discontinued"],
     "SELECT ROUND(SUM(UnitsInStock*UnitPrice),2) FROM Products WHERE Discontinued = 0"),
    ("How many products are in the catalogue?", ["rule:discontinued", "table:products"],
     "SELECT COUNT(*) FROM Products WHERE Discontinued = 0"),
    ("Which category had the highest net revenue in 2022?", ["metric:net_revenue", "table:products"],
     f"SELECT c.CategoryName FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID JOIN Products p ON p.ProductID=od.ProductID JOIN Categories c ON c.CategoryID=p.CategoryID WHERE strftime('%Y',o.OrderDate)='2022' GROUP BY c.CategoryName ORDER BY {NET} DESC LIMIT 1"),
    ("2021 年銷售件數最多的商品是哪一個？", ["metric:units_sold", "table:products"],
     "SELECT p.ProductName FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID JOIN Products p ON p.ProductID=od.ProductID WHERE strftime('%Y',o.OrderDate)='2021' GROUP BY p.ProductName ORDER BY SUM(od.Quantity) DESC LIMIT 1"),
    ("Net revenue in 2022 from products that are now discontinued?", ["rule:discontinued", "metric:net_revenue"],
     f"SELECT ROUND({NET},2) FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID JOIN Products p ON p.ProductID=od.ProductID WHERE p.Discontinued=1 AND strftime('%Y',o.OrderDate)='2022'"),
    # --- employees
    ("Which employee had the highest net revenue in FY2023? Give the full name.", ["rule:people_names", "metric:net_revenue", "rule:fiscal_year"],
     f"SELECT e.FirstName || ' ' || e.LastName FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID JOIN Employees e ON e.EmployeeID=o.EmployeeID WHERE {FY23} GROUP BY e.EmployeeID ORDER BY {NET} DESC LIMIT 1"),
    ("每位業務在 2022 年處理了幾張訂單？請列出全名與訂單數。", ["rule:people_names", "metric:order_count"],
     "SELECT e.FirstName || ' ' || e.LastName, COUNT(DISTINCT o.OrderID) FROM Orders o JOIN Employees e ON e.EmployeeID=o.EmployeeID WHERE strftime('%Y',o.OrderDate)='2022' GROUP BY e.EmployeeID"),
    ("Which supplier's products earned the most net revenue overall?", ["rule:people_names", "metric:net_revenue"],
     f"SELECT s.CompanyName FROM \"Order Details\" od JOIN Products p ON p.ProductID=od.ProductID JOIN Suppliers s ON s.SupplierID=p.SupplierID GROUP BY s.CompanyName ORDER BY {NET} DESC LIMIT 1"),
    ("In which month of 2023 was net revenue highest? Return YYYY-MM.", ["metric:net_revenue", "table:dates"],
     f"SELECT m FROM (SELECT strftime('%Y-%m',o.OrderDate) m, {NET} r FROM Orders o JOIN \"Order Details\" od ON od.OrderID=o.OrderID WHERE strftime('%Y',o.OrderDate)='2023' GROUP BY m) ORDER BY r DESC LIMIT 1"),
]


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    con = sqlite3.connect(f"file:{root / 'data' / 'northwind.db'}?mode=ro", uri=True)
    known = {l.split()[1] for f in (root / "knowledge").glob("*.md") for l in f.read_text().splitlines() if l.startswith("## ")}
    out = []
    for i, (q, ctx, sql) in enumerate(Q, 1):
        assert set(ctx) <= known, (q, set(ctx) - known)
        rows = con.execute(sql).fetchall()
        assert rows and rows[0][0] is not None, q
        out.append({"id": f"q{i:02d}", "question": q, "relevant": ctx, "gold_sql": " ".join(sql.split())})
    (root / "eval" / "questions.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in out) + "\n")
    print(f"{len(out)} questions written, all gold queries return data")


if __name__ == "__main__":
    main()
