# Table notes

## table:order_details
The order line table is named "Order Details" with a space; always quote it: "Order Details".
Columns: OrderID, ProductID, UnitPrice (actual price charged), Quantity, Discount (0 to 0.25 fraction).

## table:orders
Orders: OrderID, CustomerID, EmployeeID (sales rep), OrderDate, RequiredDate, ShippedDate (NULL if not shipped),
ShipVia (shipper id, joins Shippers.ShipperID), Freight (shipping cost per order), ShipCountry, ShipCity.

## table:dates
Dates are stored as text and some values include a time, e.g. '2016-07-04' and '2012-07-10 15:40:46'.
Always wrap them in date() before comparing or grouping, e.g. date(o.OrderDate) >= '2022-07-01'.
Use strftime('%Y', o.OrderDate) for the year and strftime('%m', o.OrderDate) for the month.

## table:products
Products: ProductID, ProductName, SupplierID, CategoryID, UnitPrice (current list price), UnitsInStock,
UnitsOnOrder, ReorderLevel, Discontinued (0/1). Products.CategoryID joins Categories.CategoryID (CategoryName).

## table:customers
Customers: CustomerID, CompanyName, ContactName, City, Country. Orders.CustomerID joins Customers.CustomerID.
Use Orders.ShipCountry, not Customers.Country, for where goods were sold.

## table:employees_shippers
Employees: EmployeeID, FirstName, LastName, Title, ReportsTo. Shippers: ShipperID, CompanyName.
Suppliers: SupplierID, CompanyName, Country.
