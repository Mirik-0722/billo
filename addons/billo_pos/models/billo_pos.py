from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

MANAGER_ROLES = {"branch_manager", "network_head", "admin"}


class BilloPos(models.AbstractModel):
    """Server API of the Billo "Cash desks" page.

    Branch managers have no Point of Sale administration right: the cash
    desk is created with ``sudo()`` after the checks below (role, branch of
    the manager, warehouse of that branch).
    """

    _name = "billo.pos"
    _description = "Billo cash desks API"

    # ------------------------------------------------------------------
    @api.model
    def _check_manager(self):
        self.env["billo.workspace"]._billo_check_user()
        if self.env["billo.staff"]._role_of(self.env.user) not in MANAGER_ROLES:
            raise AccessError(self.env._("You are not allowed to manage cash desks."))
        return self.env.user.company_ids

    @api.model
    def _configs(self, companies):
        return self.env["pos.config"].sudo().with_context(active_test=False).search(
            [("company_id", "in", companies.ids)], order="company_id, name")

    @api.model
    def _desk_info(self, config, current_device=None):
        config = config.sudo()
        if current_device is None:
            current_device = self.env["billo.workspace"]._billo_current_device()
        devices = self.env["billo.device"].sudo().search([("pos_config_id", "=", config.id)])
        session = config.current_session_id
        cashiers = self.env["res.users"].sudo().search([("billo_pos_config_id", "=", config.id)])
        return {
            "id": config.id,
            "name": config.name,
            "company_id": config.company_id.id,
            "company": config.company_id.name,
            "warehouse_id": config.picking_type_id.warehouse_id.id or False,
            "warehouse": config.picking_type_id.warehouse_id.name or "",
            "payment_methods": config.payment_method_ids.mapped("name"),
            "session": session.name or "",
            "session_user": session.user_id.name or "",
            "open": bool(session),
            "cashiers": cashiers.mapped("name"),
            "active": config.active,
            "max_discount": config.billo_cashier_max_discount,
            "mode": config.billo_mode,
            "devices": len(devices),
            "this_computer": bool(current_device) and current_device.pos_config_id == config,
        }

    @api.model
    def get_cash_desks(self, include_archived=False):
        companies = self._check_manager()
        configs = self._configs(companies)
        if not include_archived:
            configs = configs.filtered("active")
        warehouses = self.env["stock.warehouse"].sudo().search([("company_id", "in", companies.ids)], order="name")
        device = self.env["billo.workspace"]._billo_current_device()
        return {
            "desks": [self._desk_info(c, device) for c in configs],
            "this_computer": device._billo_info() if device else False,
            "companies": [{"id": c.id, "name": c.name} for c in companies.sorted("name")],
            "warehouses": [{"id": w.id, "name": w.name, "company_id": w.company_id.id} for w in warehouses],
        }

    # ------------------------------------------------------------------
    @api.model
    def _ensure_accounting(self, company):
        """Journals are needed for payments: load the chart of accounts once."""
        Journal = self.env["account.journal"].sudo()
        if not Journal.search_count([("company_id", "=", company.id), ("type", "=", "bank")], limit=1):
            code = company.chart_template or self.env["account.chart.template"]._guess_chart_template(company.country_id)
            self.env["account.chart.template"].sudo().try_loading(code, company=company, install_demo=False)
        self._ensure_pos_receivable(company)

    @api.model
    def _ensure_pos_receivable(self, company):
        """Closing a shift needs the POS receivable account of the branch.

        The Uzbek chart of accounts (l10n_uz) does not set it, so closing a
        shift failed with an accounting error: give the branch one.
        """
        company = company.sudo()
        if company.account_default_pos_receivable_account_id or not company.chart_template:
            return
        # Branches (child companies) use the accounts of the root company.
        root = company.root_id
        account = root.account_default_pos_receivable_account_id
        if not account:
            Account = self.env["account.account"].sudo().with_company(root)
            account = Account.search([("code", "=", "4011"), ("company_ids", "in", root.id)], limit=1)
            if not account:
                account = Account.create({
                    "code": "4011",
                    "name": self.env._("Receivables of the cash desks (POS)"),
                    "account_type": "asset_receivable",
                    "reconcile": True,
                    "company_ids": [(6, 0, [root.id])],
                })
        (root | company).filtered(lambda c: not c.account_default_pos_receivable_account_id).write(
            {"account_default_pos_receivable_account_id": account.id})

    @api.model
    def _ensure_pos_receivable_all(self):
        for company in self.env["res.company"].sudo().search([]):
            self._ensure_pos_receivable(company)

    @api.model
    def _prepare_payment_methods(self, config):
        """Each cash desk: its own cash method plus the card method of the branch."""
        company = config.company_id
        Config = config.with_company(company)
        # Only methods of the branch itself: Odoo proposes the methods of the
        # parent company too, which a branch (child company) may not use.
        methods = config.payment_method_ids.filtered(lambda m: m.company_id == company)
        if not methods.filtered("is_cash_count"):
            methods |= Config._create_cash_payment_method()
        if not methods.filtered(self._is_card_method):
            methods |= self._card_method(company)
        # No "customer account" (pay later) at a retail cash desk.
        methods = methods.filtered(lambda m: m.journal_id)
        config.payment_method_ids = [(6, 0, methods.ids)]

    @api.model
    def _is_card_method(self, method):
        bonus = "billo_is_bonus" in method._fields and method.billo_is_bonus
        # Click, Payme and the like (billo_pay) are not the bank terminal
        wallet = "billo_pay_provider" in method._fields and method.billo_pay_provider
        return not method.is_cash_count and method.journal_id.type == "bank" and not bonus and not wallet

    @api.model
    def _special_journal_codes(self):
        """Bank journals that are not the card journal (bonus; billo_pay adds its own)."""
        return ["BNS"]

    @api.model
    def _card_method(self, company):
        """The card (bank terminal) method of a branch, created when missing."""
        Method = self.env["pos.payment.method"].sudo()
        domain = [("company_id", "=", company.id), ("is_cash_count", "=", False), ("journal_id.type", "=", "bank")]
        if "billo_is_bonus" in Method._fields:
            domain.append(("billo_is_bonus", "=", False))
        if "billo_pay_provider" in Method._fields:
            domain.append(("billo_pay_provider", "=", False))
        method = Method.search(domain, limit=1)
        if method:
            return method
        Journal = self.env["account.journal"].sudo()
        journal = Journal.search([("company_id", "=", company.id), ("type", "=", "bank"),
                                  ("code", "not in", self._special_journal_codes())], limit=1)
        if not journal:
            journal = Journal.with_company(company).create({
                "name": self.env._("Card"), "type": "bank", "code": "CARD", "company_id": company.id})
        return Method.with_company(company).create({
            "name": self.env._("Card"), "journal_id": journal.id, "company_id": company.id})

    @api.model
    def save_cash_desk(self, config_id, vals):
        companies = self._check_manager()
        vals = vals or {}
        name = (vals.get("name") or "").strip()
        if not name:
            raise ValidationError(self.env._("Enter the name of the cash desk."))
        if len(name) > 60:
            raise ValidationError(self.env._("The name is too long."))
        try:
            company_id = int(vals.get("company_id") or 0)
            warehouse_id = int(vals.get("warehouse_id") or 0)
        except (TypeError, ValueError):
            raise ValidationError(self.env._("Invalid branch.")) from None
        company = companies.filtered(lambda c: c.id == company_id)
        if not company:
            raise AccessError(self.env._("You cannot add a cash desk to a branch you do not have."))
        Warehouse = self.env["stock.warehouse"].sudo()
        if not warehouse_id and not Warehouse.search_count([("company_id", "=", company.id)], limit=1):
            # A branch without a warehouse gets its first one.
            existing = Warehouse.with_context(active_test=False).search([("company_id", "=", company.id)])
            n = len(existing) + 1
            warehouse = Warehouse.with_company(company).create({
                "name": company.name if n == 1 else f"{company.name} ({n})",
                "code": "WH" if n == 1 else f"WH{n}",
                "company_id": company.id,
            })
        else:
            warehouse = Warehouse.browse(warehouse_id).exists()
        if not warehouse or warehouse.company_id != company:
            raise ValidationError(self.env._("Select a warehouse of this branch."))
        configs = self._configs(companies)
        config = configs.filtered(lambda c: c.id == config_id) if config_id else None
        if config_id and not config:
            raise AccessError(self.env._("This cash desk is not available."))
        same = configs.filtered(lambda c: c.company_id == company and c.name.lower() == name.lower() and c != config)
        if same:
            raise ValidationError(self.env._("The branch already has a cash desk “%s”.", name))
        values = {"name": name, "picking_type_id": warehouse.pos_type_id.id}
        if "max_discount" in vals:
            try:
                max_discount = float(vals.get("max_discount") or 0)
            except (TypeError, ValueError):
                max_discount = -1
            if not 0 <= max_discount <= 100:
                raise ValidationError(self.env._("The maximum discount must be from 0 to 100%."))
            values["billo_cashier_max_discount"] = max_discount
        if "mode" in vals:
            if vals["mode"] not in ("retail", "food"):
                raise ValidationError(self.env._("Unknown kind of cash desk."))
            values["billo_mode"] = vals["mode"]
        if config:
            if config.current_session_id and (config.company_id != company or config.picking_type_id != warehouse.pos_type_id):
                raise ValidationError(self.env._("Close the shift before changing the branch or the warehouse."))
            if config.company_id != company:
                raise ValidationError(self.env._("A cash desk cannot move to another branch."))
            config.write(values)
        else:
            self._ensure_accounting(company)
            Config = self.env["pos.config"].sudo().with_company(company).with_context(allowed_company_ids=[company.id])
            own = self.env["pos.payment.method"].sudo().search(
                [("company_id", "=", company.id), ("journal_id", "!=", False), ("config_ids", "=", False),
                 ("is_cash_count", "=", False)])
            values["payment_method_ids"] = [(6, 0, own.ids)]
            config = Config.create(values)
            self._prepare_payment_methods(config)
        return self._desk_info(config)

    @api.model
    def set_cash_desk_active(self, config_id, active):
        companies = self._check_manager()
        config = self._configs(companies).filtered(lambda c: c.id == config_id)
        if not config:
            raise AccessError(self.env._("This cash desk is not available."))
        if not active and config.current_session_id:
            raise ValidationError(self.env._("Close the shift before archiving the cash desk."))
        config.active = bool(active)
        if not active:
            self.env["res.users"].sudo().search([("billo_pos_config_id", "=", config.id)]).billo_pos_config_id = False
        return self._desk_info(config)

    # ------------------------------------------------------------------
    @api.model
    def connect_device(self, config_id, device=None):
        """Make the current computer the cash desk ``config_id``.

        ``device`` is the device of this browser (from its cookie), if any:
        it is moved to this cash desk; otherwise a new device is registered.
        Returns ``(device, token)``; ``token`` is set only for a new device
        and must be stored in the cookie by the caller (route).
        """
        companies = self._check_manager()
        config = self._configs(companies).filtered(lambda c: c.id == config_id and c.active)
        if not config:
            raise AccessError(self.env._("This cash desk is not available."))
        values = {"name": config.name, "company_id": config.company_id.id, "pos_config_id": config.id}
        if device and device.company_id in companies:
            device.sudo().write(dict(values, failed_attempts=0, locked_until=False))
            return device, None
        Device = self.env["billo.device"].with_context(allowed_company_ids=companies.ids)
        device, token = Device.billo_register(config.name, config.company_id.id)
        device.sudo().pos_config_id = config
        return device, token

    # ------------------------------------------------------------------
    # Cash screen (ePOS)
    # ------------------------------------------------------------------
    @api.model
    def _check_desk(self, config_id):
        """The cash desk ``config_id`` if the user may sell on it."""
        self.env["billo.workspace"]._billo_check_user()
        if not self.env.user.has_group("billo_core.group_billo_cashier"):
            raise AccessError(self.env._("You are not allowed to sell."))
        try:
            config = self.env["pos.config"].sudo().browse(int(config_id)).exists()
        except (TypeError, ValueError):
            config = self.env["pos.config"]
        if not config or config.company_id not in self.env.user.company_ids:
            raise AccessError(self.env._("This cash desk is not available."))
        return config

    @api.model
    def pos_stock(self, config_id):
        """Stock of the cash desk's warehouse by product template:
        ``{template_id: quantity}`` (the "84 dona" on the product cards)."""
        config = self._check_desk(config_id)
        location = config.picking_type_id.default_location_src_id
        if not location:
            return {}
        groups = self.env["stock.quant"].sudo()._read_group(
            [("location_id", "child_of", location.id), ("company_id", "=", config.company_id.id)],
            ["product_id"], ["quantity:sum"])
        stock = {}
        for product, quantity in groups:
            key = product.product_tmpl_id.id
            stock[key] = stock.get(key, 0.0) + quantity
        return stock


class BilloPosShiftChecks(models.AbstractModel):
    _inherit = "billo.pos"

    @api.model
    def _shift_checks(self, session):
        """Comparisons shown when a shift is closed; modules add theirs.

        Each item: key, ok, label, pos (POS amount), other (amount of the
        other system), note.
        """
        return []

    @api.model
    def shift_checks(self, config_id):
        self.env["billo.workspace"]._billo_check_user()
        if not self.env.user.has_group("billo_core.group_billo_cashier"):
            raise AccessError(self.env._("You are not allowed to close shifts."))
        config = self.env["pos.config"].sudo().browse(int(config_id or 0)).exists()
        if not config or config.company_id not in self.env.user.company_ids:
            raise AccessError(self.env._("This cash desk is not available."))
        session = config.current_session_id
        return self._shift_checks(session) if session else []


class BilloPosDay(models.AbstractModel):
    """The working day of a cash desk: from "Open the day" to "Close the day"
    (one cash desk session). Every cashier of the desk sees its sales."""

    _inherit = "billo.pos"

    DAY_ORDERS_LIMIT = 500

    @api.model
    def day_summary(self, config_id, with_orders=True):
        config = self._check_desk(config_id)
        role = self.env["billo.staff"]._role_of(self.env.user)
        res = {
            "open": False,
            "desk": config.name,
            # branch staff sign in with the PIN: after closing the day the desk is locked
            "pin_user": role in ("branch_manager", "storekeeper", "cashier"),
        }
        session = config.current_session_id
        if not session or session.state == "closed":
            return res
        Order = self.env["pos.order"].sudo()
        domain = [("session_id", "=", session.id), ("state", "in", ("paid", "done"))]
        sales = refunds = 0
        sales_total = refund_total = 0.0
        for is_refund, count, total in Order._read_group(domain, ["is_refund"], ["__count", "amount_total:sum"]):
            if is_refund:
                refunds, refund_total = count, total or 0.0
            else:
                sales, sales_total = count, total or 0.0
        methods = [
            {"id": method.id, "name": method.name, "cash": bool(method.is_cash_count), "amount": amount or 0.0}
            for method, amount in self.env["pos.payment"].sudo()._read_group(
                [("session_id", "=", session.id), ("pos_order_id.state", "in", ("paid", "done"))],
                ["payment_method_id"], ["amount:sum"])
        ]
        # cash first, then the methods in the order they were added (card, bonus, providers)
        methods.sort(key=lambda m: (not m["cash"], m["id"]))
        res.update(
            open=session.state != "opening_control",
            session={
                "id": session.id,
                "name": session.name,
                "opened_at": session.start_at and fields.Datetime.to_string(session.start_at) or False,
                "opened_by": session.user_id.name or "",
                "opening_cash": session.cash_register_balance_start or 0.0,
            },
            totals={
                "sales": sales, "sales_total": sales_total,
                "refunds": refunds, "refund_total": refund_total,
                "net": sales_total + refund_total,
                "methods": methods,
            },
        )
        if with_orders:
            orders = Order.search(domain, order="date_order desc, id desc", limit=self.DAY_ORDERS_LIMIT)
            res["orders"] = [{
                "id": order.id,
                "number": order.tracking_number or "",
                "reference": order.pos_reference or order.name or "",
                "time": fields.Datetime.to_string(order.date_order),
                "cashier": order.user_id.name or "",
                "customer": order.partner_id.name or "",
                "total": order.amount_total,
                "refund": bool(order.is_refund),
                "type": order.billo_order_type if config.billo_mode == "food" else "",
                "payments": [{"name": p.payment_method_id.name, "amount": p.amount} for p in order.payment_ids],
                "lines": [{
                    "name": line.full_product_name or line.product_id.display_name,
                    "qty": line.qty,
                    "total": line.price_subtotal_incl,
                } for line in order.lines],
            } for order in orders]
            res["more"] = max(0, sales + refunds - len(orders))
        return res
