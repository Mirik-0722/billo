{
    "name": "Billo Dashboard",
    "summary": "Sales, refunds, receipts and low stock for the Billo home screen",
    "description": """
Server-side aggregation of Point of Sale data for the Billo dashboard:
paid sales, refunds, net sales, number of receipts, average receipt, new
customers, low stock, sales by branch, payment methods, latest sales and
CSV export. Periods are computed in the Asia/Tashkent time zone. Access
rules of the current user are applied before any filter.
""",
    "version": "19.0.1.1.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_web", "billo_branch", "point_of_sale"],
    "data": [
        "security/billo_dashboard_security.xml",
        "security/ir.model.access.csv",
        "views/billo_dashboard_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "billo_dashboard/static/src/**/*",
        ],
    },
    "installable": True,
    "license": "LGPL-3",
}
