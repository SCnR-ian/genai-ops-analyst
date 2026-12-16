# Business rules

## rule:fiscal_year
The fiscal year starts on 1 July. Fiscal year N (FY N, N 會計年度) runs from N-1-07-01 to N-06-30.
Example: FY2023 = 2022-07-01 to 2023-06-30.
Fiscal quarters: Q1 = Jul-Sep, Q2 = Oct-Dec, Q3 = Jan-Mar, Q4 = Apr-Jun.
"Calendar year" or plain "in 2022" means 2022-01-01 to 2022-12-31.

## rule:as_of_date
Reporting date: the data ends on 2023-10-28. "Last 12 months", "recent", "this year" and similar
relative periods are measured back from the as-of date 2023-10-28, never from today's date.
Last 12 months = date(OrderDate) > '2022-10-28' AND date(OrderDate) <= '2023-10-28'.

## rule:sales_regions
Sales regions (銷售區域) group the ship-to country (Orders.ShipCountry):
- North America: USA, Canada, Mexico
- South America: Brazil, Venezuela, Argentina
- Western Europe: Germany, France, UK, Ireland, Belgium, Switzerland, Austria
- Southern Europe: Spain, Italy, Portugal
- Northern & Eastern Europe: Sweden, Finland, Denmark, Norway, Poland
The Regions and Territories tables describe employee sales territories, not customer regions; do not use them for sales regions.

## rule:active_customer
An active customer (活躍客戶) placed at least one order in the last 12 months before the as-of date 2023-10-28.

## rule:restock
A product needs restocking (需補貨) when UnitsInStock + UnitsOnOrder <= ReorderLevel
and the product is not discontinued (Discontinued = 0).

## rule:discontinued
Discontinued products (Products.Discontinued = 1) are excluded from catalogue and inventory questions
(product counts, stock value, restocking) but their past sales still count in revenue.

## rule:stock_value
Inventory value (庫存價值) = SUM(UnitsInStock * Products.UnitPrice) for products that are not discontinued.

## rule:people_names
Employee full name = FirstName || ' ' || LastName. Customers are identified by CompanyName,
suppliers by Suppliers.CompanyName, shippers by Shippers.CompanyName.
