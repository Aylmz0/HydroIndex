"""Deterministic, read-only verification gates for HydroIndex."""

from hydroindex_verify.a11y import verify_axe_asset
from hydroindex_verify.backup import atomic_backup, verify_backup, verify_restore
from hydroindex_verify.docs_check import check_docs
from hydroindex_verify.licenses import check_licenses, check_vendor_ledger
from hydroindex_verify.transfer import verify_transfer

__all__ = [
    "atomic_backup",
    "check_docs",
    "check_licenses",
    "check_vendor_ledger",
    "verify_axe_asset",
    "verify_backup",
    "verify_restore",
    "verify_transfer",
]
