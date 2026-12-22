{
    "name": "Billo Staff",
    "summary": "Employees, roles, branches, cash desk and PIN inside Billo",
    "description": """
Billo staff (design screens 02 "Employees and rights" and 03 "New employee")
============================================================================
* Employee list with branch and role filters, status (active, invited,
  archived).
* Employee form: name, email, phone, role, allowed branches and main
  branch, cash desk, 6-digit PIN.
* Sign-in rule: only the network head (administrator) and the accountant
  sign in with email and password; branch managers, storekeepers and
  cashiers sign in only with a unique 6-digit PIN on a registered device.
* Rights: a branch manager manages cashiers and storekeepers of his
  branches, a network head also accountants and branch managers, the
  administrator everybody. Nobody grants a branch he does not have.
""",
    "version": "19.0.1.0.0",
    "category": "Billo",
    "author": "Billo",
    "website": "https://billo.uz",
    "depends": ["billo_brand", "billo_branch", "point_of_sale"],
    "data": [
        "views/billo_staff_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "billo_staff/static/src/**/*",
        ],
    },
    "installable": True,
    "license": "LGPL-3",
}
