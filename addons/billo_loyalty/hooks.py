def post_init_hook(env):
    """Existing cash desks get the bonus payment method of their branch."""
    env["billo.loyalty"]._ensure_bonus_methods(env["pos.config"].sudo().search([]))
