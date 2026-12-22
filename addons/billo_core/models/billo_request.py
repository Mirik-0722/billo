import json
from contextlib import contextmanager

from psycopg2 import errors as pg_errors

from odoo import api, fields, models
from odoo.exceptions import AccessError, ConcurrencyError

from ..tools import normalize_request_key


class BilloRequest(models.Model):
    """Idempotency registry for Billo operations.

    Each user action sent from the browser carries a request key. The first
    request registers the key together with the records it produced; a repeat
    of the same request (double click, refresh, automatic retry) returns the
    stored result instead of creating a second document.

    Concurrency: the key has a unique index. When two requests with the same
    key run at the same time, the second one blocks on the index until the
    first commits and then fails with a unique violation. We convert that to
    :class:`~odoo.exceptions.ConcurrencyError`, so Odoo retries the whole
    request in a fresh transaction, where :meth:`_billo_lookup` finds the
    committed result.
    """

    _name = "billo.request"
    _description = "Billo request (idempotency key)"
    _order = "id desc"
    _log_access = True

    key = fields.Char(required=True, readonly=True)
    operation = fields.Char(required=True, readonly=True)
    res_model = fields.Char(readonly=True)
    res_ids = fields.Char(readonly=True, help="JSON list of record ids produced by the request.")
    user_id = fields.Many2one("res.users", required=True, readonly=True, ondelete="cascade")
    company_id = fields.Many2one("res.company", readonly=True, ondelete="set null")

    _key_unique = models.UniqueIndex("(key)", "This request was already processed.")

    @api.model
    def _billo_lookup(self, key, operation):
        """Return the records produced by an earlier request with ``key``.

        :return: recordset (possibly empty) or ``None`` when the key is new.
        """
        key = normalize_request_key(key)
        if not key:
            return None
        request = self.sudo().search([("key", "=", key)], limit=1)
        if not request:
            return None
        if request.user_id != self.env.user or request.operation != operation:
            # Never leak results of somebody else's request.
            raise AccessError(self.env._("This request key was already used."))
        ids = json.loads(request.res_ids or "[]")
        # Re-browse with the current user: record rules still apply.
        return self.env[request.res_model].browse(ids).exists()

    @api.model
    def _billo_begin(self, key, operation, res_model):
        """Reserve ``key`` before doing the work.

        Call :meth:`_billo_lookup` first. Reserving the key first means a
        concurrent duplicate request blocks here (unique index) before it
        creates anything, then is retried and finds the stored result.

        :return: the reservation (sudo record) or an empty recordset when no
                 key was sent.
        """
        key = normalize_request_key(key)
        if not key:
            return self.sudo().browse()
        user = self.env.user
        # Raw INSERT .. ON CONFLICT: a concurrent duplicate either blocks on the
        # unique index and then returns no row, or (key committed after our
        # snapshot) raises a serialization failure. Both lead to a retry of
        # the whole request, without logging a "bad query" error.
        with self.env.cr.savepoint():
            self.env.cr.execute(
                """
                INSERT INTO billo_request
                    (key, operation, res_model, res_ids, user_id, company_id,
                     create_uid, create_date, write_uid, write_date)
                VALUES (%s, %s, %s, '[]', %s, %s, %s, now() at time zone 'UTC', %s, now() at time zone 'UTC')
                ON CONFLICT (key) DO NOTHING
                RETURNING id
                """,
                [key, operation, res_model, user.id, self.env.company.id, user.id, user.id],
                log_exceptions=False,
            )
            row = self.env.cr.fetchone()
        if not row:
            raise ConcurrencyError("Billo request %s is being processed concurrently" % key)
        return self.sudo().browse(row[0])

    def _billo_done(self, records):
        """Store the records produced by the reserved request."""
        if self:
            self.ensure_one()
            self.sudo().write({"res_ids": json.dumps(records.ids)})

    @api.autovacuum
    def _gc_old_requests(self):
        """Keys only protect against short-term repeats: keep them 90 days."""
        limit = fields.Datetime.subtract(fields.Datetime.now(), days=90)
        self.sudo().search([("create_date", "<", limit)], limit=10000).unlink()


def billo_try_lock(env, *names):
    """Take transaction-level advisory locks named ``names`` or retry.

    Used to serialize work on a natural key (e.g. a barcode) across
    concurrent requests: the request that does not get the lock is retried
    by Odoo a moment later, in a fresh transaction that sees the committed
    result of the winner.
    """
    for name in names:
        env.cr.execute("SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))", [name])
        if not env.cr.fetchone()[0]:
            raise ConcurrencyError("Billo lock %s is busy" % name)


@contextmanager
def billo_unique_guard(env):
    """Run a block that creates records protected by unique indexes.

    If another transaction is creating the same unique value at the same time
    (same barcode, same request key), PostgreSQL blocks until it commits and
    then raises a unique violation. Converting it to ``ConcurrencyError``
    makes Odoo retry the whole request with a fresh snapshot, where the
    caller's "does it already exist?" check sees the committed record.
    Callers must check for existing (committed) duplicates *before* the block,
    otherwise a permanent duplicate would be retried until the retry limit.
    """
    try:
        with env.cr.savepoint():
            yield
            env.flush_all()
    except pg_errors.UniqueViolation:
        raise ConcurrencyError("Concurrent Billo request, retrying") from None
