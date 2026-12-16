"""Make sure model-written SQL is a single read-only query on allowed tables.

Checks (sqlglot parse, SQLite dialect):
* exactly one statement, and it is a SELECT (CTEs allowed)
* no write/DDL/PRAGMA/ATTACH anywhere in the tree
* only tables from the allow-list
* a LIMIT is added if missing, so a bad query cannot dump the whole database
The database is also opened read-only (sqlite URI mode=ro), so this is a second layer.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp

ALLOWED_TABLES = {"orders", "order details", "products", "categories", "customers", "employees",
                  "shippers", "suppliers", "regions", "territories", "employeeterritories"}
FORBIDDEN = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command,
             exp.Pragma, exp.Attach, exp.Detach, exp.TruncateTable)
MAX_ROWS = 200


class UnsafeSQL(ValueError):
    pass


def check(sql: str) -> str:
    try:
        statements = [s for s in sqlglot.parse(sql, read="sqlite") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQL(f"cannot parse SQL: {e}") from e
    if len(statements) != 1:
        raise UnsafeSQL("exactly one SQL statement is allowed")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise UnsafeSQL("only SELECT queries are allowed")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN):
            raise UnsafeSQL(f"{type(node).__name__} is not allowed")
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if name not in ALLOWED_TABLES and name not in ctes:
            raise UnsafeSQL(f"table '{t.name}' is not allowed")
    if isinstance(tree, exp.Select) and not tree.args.get("limit"):
        tree = tree.limit(MAX_ROWS)
    return tree.sql(dialect="sqlite")
