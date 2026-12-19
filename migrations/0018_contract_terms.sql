-- 0018 Channel contract terms: VAT treatment of the fee, and prepaid hire packages (e.g. 10 hires paid up front).
-- Existing contracts are not changed: vat_mode NULL = "not recorded". A prepaid package is fee_basis 'OTHER' + prepaid_hires,
-- fee_value = package amount (currency required), so the original fee_basis CHECK stays as it is.

ALTER TABLE channel_contracts ADD COLUMN vat_mode TEXT CHECK (vat_mode IS NULL OR vat_mode IN ('EXCLUDED','INCLUDED','NOT_APPLICABLE'));
ALTER TABLE channel_contracts ADD COLUMN prepaid_hires INTEGER CHECK (prepaid_hires IS NULL OR prepaid_hires > 0);

CREATE TRIGGER trg_contract_prepaid BEFORE INSERT ON channel_contracts
WHEN NEW.prepaid_hires IS NOT NULL AND (NEW.fee_basis <> 'OTHER' OR NEW.fee_value IS NULL OR NEW.currency IS NULL)
BEGIN SELECT RAISE(ABORT, 'CHECK: prepaid package needs fee_basis OTHER, amount and currency'); END;
