# Metric definitions (semantic layer)

## metric:net_revenue
Net revenue (營收, 淨營收, sales, revenue) is the default meaning of "revenue" or "sales".
Net revenue = SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) over "Order Details" od.
Always use the UnitPrice stored on the order line, never Products.UnitPrice (list price changes over time).
Include every order, shipped or not, unless the question says otherwise.

## metric:gross_sales
Gross sales (總銷售額, sales before discount) = SUM(od.UnitPrice * od.Quantity) over "Order Details".
Only use gross sales when the question explicitly says gross, list, or before discount.

## metric:discount_amount
Discount amount (折扣金額) = gross sales minus net revenue
= SUM(od.UnitPrice * od.Quantity * od.Discount).

## metric:order_count
Order count (訂單數) = COUNT(DISTINCT o.OrderID) on Orders.
Do not count rows of "Order Details"; one order has many lines.

## metric:average_order_value
Average order value (AOV, 平均客單價, 平均訂單金額) = net revenue / COUNT(DISTINCT OrderID).
Compute revenue per order first, then average, or divide the totals; both give the same result.

## metric:late_shipment
A late shipment (延遲出貨) is an order whose date(ShippedDate) is after date(RequiredDate).
Unshipped orders (ShippedDate IS NULL) are neither late nor on time; exclude them.

## metric:late_shipment_rate
Late shipment rate (延遲出貨率) = late shipped orders / all shipped orders (ShippedDate IS NOT NULL).
Express as a fraction between 0 and 1 unless a percentage is requested.

## metric:freight_ratio
Freight ratio (運費佔比) = SUM(o.Freight) / net revenue for the same orders.
Freight is stored once per order on Orders; aggregate freight per order before joining to order lines,
otherwise freight is counted once per line and inflated.

## metric:units_sold
Units sold (銷售量, 銷售件數) = SUM(od.Quantity).
