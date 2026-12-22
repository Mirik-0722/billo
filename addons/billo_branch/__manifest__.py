{
    "name": "Billo Branches",
    "summary": "Company / warehouse scope for Billo screens",
    "description": """
Links Billo roles to Inventory rights and exposes the warehouses of the
active companies to the Billo UI. Every warehouse id received from the
browser is validated on the server against the active companies and the
user's record rules. Installation never creates companies, warehouses or
cash desks.
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_core", "stock"],
    "data": [
        "security/billo_branch_security.xml",
    ],
    "installable": True,
    "license": "LGPL-3",
}
