-- Guardrails & policy enforced by PostgreSQL ITSELF (fixed database), independent of the app stack.
-- Load AFTER ddl.sql + seed.sql:  psql -f ddl.sql ; psql -f seed.sql ; psql -f guardrails.sql

-- (1) EVT append-only
CREATE OR REPLACE FUNCTION no_mutate() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'EVT is append-only: UPDATE/DELETE not allowed'; END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_evt_ro ON evt;
CREATE TRIGGER trg_evt_ro BEFORE UPDATE OR DELETE ON evt FOR EACH ROW EXECUTE FUNCTION no_mutate();

-- (2) Block a payment until the grounds are met
CREATE OR REPLACE FUNCTION fn_guard_pay() RETURNS trigger AS $$
DECLARE ds text; n_appr int;
BEGIN
  IF NEW.status = 'Paid' AND COALESCE(OLD.status,'') <> 'Paid' THEN
    SELECT count(*) INTO n_appr FROM apr WHERE case_ref = NEW.pay_id AND status = 'Approved';
    IF n_appr = 0 THEN
      RAISE EXCEPTION 'Database guardrail: % cannot be paid before an Approved APR exists', NEW.pay_id;
    END IF;
    SELECT v.match_result INTO ds FROM vinv v WHERE v.vinv_id = NEW.vinv_id;
    IF ds = 'Needs review' THEN
      RAISE EXCEPTION 'Database guardrail: % cannot be paid while the VINV reconciliation is still Needs review', NEW.pay_id;
    END IF;
  END IF;
  RETURN NEW;
END; $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_guard_pay ON pay;
CREATE TRIGGER trg_guard_pay BEFORE UPDATE ON pay FOR EACH ROW EXECUTE FUNCTION fn_guard_pay();

-- (3) Policy as SQL functions: every app stack calls the SAME rule
CREATE OR REPLACE FUNCTION fn_policy(p_id text) RETURNS numeric AS $$
  SELECT value FROM policy WHERE threshold_id = p_id ORDER BY version DESC LIMIT 1;
$$ LANGUAGE sql STABLE;
CREATE OR REPLACE FUNCTION fn_check_discount(p_rate numeric) RETURNS boolean AS $$
  SELECT p_rate <= COALESCE(fn_policy('THR-DISC-0005'), 0.05);
$$ LANGUAGE sql STABLE;
CREATE OR REPLACE FUNCTION fn_reconcile(p_po text) RETURNS text AS $$
  SELECT CASE WHEN (SELECT qty_ordered FROM po WHERE po_id=p_po)=(SELECT qty_received FROM grn WHERE po=p_po)
              THEN 'Matched' ELSE 'Needs review' END;
$$ LANGUAGE sql STABLE;

-- (4) evt.kind registry: evt accepts only kinds in the list (independent vocabulary; enforced in the database)
CREATE TABLE IF NOT EXISTS evt_kind (kind text PRIMARY KEY);
INSERT INTO evt_kind (kind) VALUES ('DRAFTED'),('FLAGGED'),('APPROVED'),('REJECTED'),('RECEIVED'),('INSPECTED'),('SHIPPED'),('RECONCILED'),('PAID'),('SENT') ON CONFLICT (kind) DO NOTHING;
CREATE OR REPLACE FUNCTION fn_evt_kind() RETURNS trigger AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM evt_kind WHERE kind = NEW.kind) THEN
    RAISE EXCEPTION 'evt.kind % is not in the registry', NEW.kind;
  END IF; RETURN NEW;
END; $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_evt_kind ON evt;
CREATE TRIGGER trg_evt_kind BEFORE INSERT ON evt FOR EACH ROW EXECUTE FUNCTION fn_evt_kind();
