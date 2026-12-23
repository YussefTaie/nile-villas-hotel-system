# Creation requests

Send an optional `Idempotency-Key` header of 1–128 characters on
`POST /api/v1/invoices` or `POST /api/v1/tips`. Keys are scoped to each
creation operation and retained with the record. Retry an uncertain request
with the same key. A repeated key returns the original record and its current
representation. Invoice creation has no request payload. For tips, a different
validated payload with the same key returns HTTP 409. Decimal values compare
numerically. A different key creates a new record. Requests without a key
continue to create a new record each time.
